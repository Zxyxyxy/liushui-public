"""User-centric analytics: one account is one person across scenes and paths."""
from datetime import datetime, timedelta, timezone
from flask import jsonify, request
from db import _conn
from admin_api import SCENES
from admin_conversations import JOIN, catalog, turn_dict

USAGE_TIMEZONE = timezone(timedelta(hours=8))


def usage_time(stamp):
    """Stored timestamps without an offset are UTC; usage days follow Shanghai."""
    parsed = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(USAGE_TIMEZONE)


def build_user_analytics():
    days = request.args.get('days', '30')
    scene = request.args.get('scene', '')
    uid = request.args.get('user_id', '')
    record_kind = request.args.get('record_kind', '')
    if days not in ('7', '30', '90', 'all') or scene not in ('', 'none', *SCENES):
        return jsonify(success=False, error='时间或场景无效'), 400
    kinds = ('', 'chat', 'effective', 'recommendation', 'skill', 'failed', 'material', 'entry', 'login')
    if record_kind not in kinds:
        return jsonify(success=False, error='交互类型无效'), 400
    try:
        page = max(1, int(request.args.get('page', '1')))
    except ValueError:
        return jsonify(success=False, error='页码无效'), 400
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat() if days != 'all' else None
    since = '' if cutoff is None else ' AND {column}>=?'
    user_clause = ' AND user_id=?' if uid else ''
    args = ((cutoff, uid) if uid else (cutoff,)) if cutoff is not None else ((uid,) if uid else ())
    with _conn() as c:
        users = [dict(r) for r in c.execute('''SELECT u.id,u.nickname,u.email,u.created_at,
            COALESCE(NULLIF(i.note,''),'未标记渠道') AS channel FROM users u
            LEFT JOIN invite_codes i ON i.code=u.invite_code''' + (' WHERE u.id=?' if uid else ''), (uid,) if uid else ())]
        if uid and not users:
            return jsonify(success=False, error='用户不存在'), 404
        raw_turns = c.execute('SELECT t.*,h.title' + JOIN + 'WHERE 1=1' + since.format(column='t.started_at') + (' AND t.user_id=?' if uid else ''), args).fetchall()
        entries = [dict(r) for r in c.execute('SELECT * FROM skill_entry_events WHERE 1=1' + since.format(column='created_at') + user_clause, args)]
        logins = [dict(r) for r in c.execute('SELECT id,user_id,created_at FROM login_events WHERE 1=1' + since.format(column='created_at') + user_clause, args)]
        attempts = [dict(r) for r in c.execute('''SELECT a.id,a.user_id,a.turn_id,a.thread_id,a.scene,a.created_at,a.source,a.intent_route,
            (SELECT COUNT(*) FROM skill_recommendation_candidates k WHERE k.attempt_id=a.id AND k.is_primary=1) AS cards
            FROM skill_recommendation_attempts a WHERE a.delivered=1''' + since.format(column='a.created_at') + (' AND a.user_id=?' if uid else ''), args)]
        events = [dict(r) for r in c.execute('''SELECT e.id,e.attempt_id,e.event_type,e.skill_id,e.inferred,e.created_at,
            a.user_id,a.turn_id,a.thread_id,a.scene,a.source
            FROM skill_recommendation_events e
            JOIN skill_recommendation_attempts a ON a.id=e.attempt_id
            WHERE a.delivered=1''' + since.format(column='e.created_at') + (' AND a.user_id=?' if uid else ''), args)]
        candidate_rows = [dict(r) for r in c.execute('''SELECT a.id AS attempt_id,k.skill_id,k.recommendation_rank,k.match_method
            FROM skill_recommendation_attempts a JOIN skill_recommendation_candidates k ON k.attempt_id=a.id AND k.is_primary=1
            WHERE a.delivered=1''' + since.format(column='a.created_at') + (' AND a.user_id=?' if uid else ''), args)]
        reviews = {r['turn_id'] for r in c.execute("SELECT turn_id FROM conversation_reviews WHERE status!='resolved'")}
    # All interaction rows above are already constrained by the requested
    # period. The page does not need to scan prior account history.
    cat = catalog()
    byuser = {}
    for user in users:
        byuser[user['id']] = {**user, 'conversations': set(), 'scenes': set(), 'active_days': set(),
            'turns': 0, 'messages': 0, 'skill_runs': 0, 'skills': set(), 'tools': 0,
            'successes': 0, 'failures': 0, 'materials': 0, 'recommendations': 0, 'clicks': 0,
            'entries': 0, 'logins': 0, 'pending': 0, 'last_active': '', 'last_login': None,
            'active_current': False, '_usage_dates': set(), '_scene_turns': {}, '_skill_runs': {},
            'effective_turns': 0, 'last_effective_at': None}
    records = []
    def touch(user, stamp, scene_id=None):
        user['last_active'] = max(user['last_active'], stamp)
        if scene_id is not None:
            user['active_days'].add(stamp[:10])
            user['scenes'].add(scene_id or 'none')
    for raw in raw_turns:
        if raw['user_id'] not in byuser:
            continue
        turn = turn_dict(raw, cat)
        user = byuser[turn['user_id']]
        touch(user, turn['started_at'], turn['scene'])
        user['conversations'].add(turn['thread_id'])
        user['turns'] += 1
        user['messages'] += len(turn['messages'])
        user['tools'] += len(turn['tools'])
        # Execution, recommendation and entry tables are separate observations of
        # the same action. Count executions from the canonical turn only.
        user['skill_runs'] += len(turn['skills'])
        user['skills'].update(turn['skills'])
        # A submitted question or actual execution is effective use. Empty
        # placeholders, logins, entry opens and recommendation events are not.
        effective = bool((turn.get('question') or '').strip() or turn['skills'] or any(
            m.get('role') == 'user' and (m.get('content') or m.get('attachments'))
            for m in turn['messages']))
        if effective:
            user['effective_turns'] += 1
            stamp = usage_time(turn['started_at'])
            user['_usage_dates'].add(stamp.date())
            utc_stamp = stamp.astimezone(timezone.utc).isoformat()
            user['last_effective_at'] = max(user['last_effective_at'] or '', utc_stamp)
            scene_id = turn['scene'] or 'none'
            user['_scene_turns'][scene_id] = user['_scene_turns'].get(scene_id, 0) + 1
        for sid in turn['skills']:
            user['_skill_runs'][sid] = user['_skill_runs'].get(sid, 0) + 1
        materials = sum(len(m.get('attachments') or []) for m in turn['messages'])
        user['materials'] += materials
        failed = turn['status'] == 'failed' or any(e.get('type') == 'tool_done' and e.get('success') is False for e in turn['events'])
        successful = sum(any(a.get('skill_id') == sid for a in turn['artifacts']) or
                         any(e.get('type') == 'tool_done' and e.get('skill_id') == sid and e.get('success') is True for e in turn['events']) or
                         (sid == turn['skill_id'] and turn['status'] == 'success' and turn['coverage'] != 'legacy')
                         for sid in turn['skills'])
        user['successes'] += successful
        user['failures'] += int(failed)
        user['pending'] += int(turn['id'] in reviews)
        if uid:
            records.append({'id': turn['id'], 'kind': 'chat', 'time': turn['started_at'], 'scene': turn['scene'] or 'none',
                'title': turn['title'], 'question': turn['question'][:160], 'thread_id': turn['thread_id'],
                'turn_id': turn['id'], 'skills': [cat.get(sid, {}).get('name', sid) for sid in turn['skills']],
                'status': turn['status'], 'materials': materials, 'tools': len(turn['tools']), 'failed': failed,
                'pending': turn['id'] in reviews, 'effective': effective,
                'messages': len(turn['messages']), 'recommendations': 0})
    recommended_turns = set()
    candidate_names = {}
    for row in candidate_rows:
        candidate_names.setdefault(row['attempt_id'], []).append(cat.get(row['skill_id'], {}).get('name', row['skill_id']))
    for attempt in attempts:
        if attempt['user_id'] in byuser and attempt['cards']:
            byuser[attempt['user_id']]['recommendations'] += attempt['cards']
            recommended_turns.add(attempt['turn_id'])
            if uid:
                records.append({'id': attempt['id'], 'kind': 'recommendation', 'time': attempt['created_at'],
                    'scene': attempt['scene'] or 'none', 'source': attempt['source'], 'event_type': 'recommended',
                    'title': f"Agent 推荐 {attempt['cards']} 个 Skill", 'skills': candidate_names.get(attempt['id'], []),
                    'thread_id': attempt['thread_id'], 'turn_id': attempt['turn_id'], 'recommendations': attempt['cards']})
    clicked_pairs = {}
    for event in events:
        if event['user_id'] not in byuser:
            continue
        # Count only an explicit card click as recommendation adoption.
        # System intent routing and inferred events are not user actions.
        if event['event_type'] == 'click' and not event['inferred']:
            clicked_pairs.setdefault(event['user_id'], set()).add((event['attempt_id'], event['skill_id']))
        if uid:
            records.append({'id': event['id'],
                'kind': 'recommendation', 'time': event['created_at'], 'scene': event['scene'] or 'none',
                'source': event['source'], 'event_type': event['event_type'],
                'title': cat.get(event['skill_id'], {}).get('name', event['skill_id']),
                'thread_id': event['thread_id'], 'turn_id': event['turn_id']})
    for user_id, clicks in clicked_pairs.items():
        byuser[user_id]['clicks'] = len(clicks)
    for record in records:
        record['recommendations'] = int(record['turn_id'] in recommended_turns)
    for event in entries:
        if event['user_id'] not in byuser:
            continue
        user = byuser[event['user_id']]
        touch(user, event['created_at'], event['scene'])
        if event['event_type'] == 'entry_open':
            user['entries'] += 1
        if uid:
            records.append({'id': event['id'], 'kind': 'entry', 'time': event['created_at'],
                'scene': event['scene'] or 'none', 'source': event['source'], 'event_type': event['event_type'],
                'title': cat.get(event['skill_id'], {}).get('name', event['skill_id']),
                'thread_id': event['thread_id'], 'turn_id': event['turn_id']})
    for login in logins:
        if login['user_id'] not in byuser:
            continue
        user = byuser[login['user_id']]
        user['logins'] += 1
        user['last_login'] = max(user['last_login'] or '', login['created_at'])
        touch(user, login['created_at'])
        user['active_days'].add(login['created_at'][:10])
        if uid:
            records.append({'id': login['id'], 'kind': 'login', 'time': login['created_at'], 'title': '登录产品'})
    # Scene selects a cohort, never truncates an individual's cross-scene history.
    # A user with login-only activity has no scene; include them in the explicit
    # "unassigned" cohort rather than making that filter permanently empty.
    selected = [u for u in byuser.values() if not scene or
                (scene == 'none' and not u['scenes']) or scene in u['scenes']]
    for user in selected:
        user['active_current'] = bool(user['active_days'] or user['logins'])
        user['has_conversation'] = bool(user['turns'])
        user['has_recommendation'] = bool(user['recommendations'])
        user['has_click'] = bool(user['clicks'])
        user['has_material'] = bool(user['materials'])
        user['has_skill'] = bool(user['skill_runs'])
        user['has_success'] = bool(user['successes'])
        user['has_failure'] = bool(user['failures'])
        user['recommendation_gap'] = user['has_recommendation'] and not user['has_skill']
        user['conversation_only'] = user['has_conversation'] and not user['has_skill']
        user['material_gap'] = user['has_skill'] and not user['has_material']

    active_users = sum(u['active_current'] for u in selected)
    conversation_users = sum(u['has_conversation'] for u in selected)
    skill_users = sum(u['has_skill'] for u in selected)
    success_users = sum(u['has_success'] for u in selected)
    funnel_values = [
        ('active', '本期活跃', active_users, 'active_current'),
        ('conversation', '发起对话', conversation_users, 'has_conversation'),
        ('skill', '使用 Skill', skill_users, 'has_skill'),
        ('success', '成功产出', success_users, 'has_success'),
    ]
    behavior_funnel = []
    previous_users = active_users
    for key, label, value, filter_key in funnel_values:
        behavior_funnel.append({'id': key, 'label': label, 'users': value, 'filter': filter_key,
                                'step_rate': round(value * 100 / previous_users, 1) if previous_users else 0})
        previous_users = value
    scenes = [{'scene': s, 'name': name, 'users': sum(s in u['scenes'] for u in selected)} for s, name in {**SCENES, 'none': '未归场景'}.items()]
    for user in selected:
        usage_dates = sorted(user.pop('_usage_dates'))
        user['effective_days'] = len(usage_dates)
        user['effective_weeks'] = len({day.isocalendar()[:2] for day in usage_dates})
        user['return_days'] = max(0, len(usage_dates) - 1)
        user['returned_in_period'] = len(usage_dates) > 1
        user['scene_preferences'] = [
            {'scene': sid, 'name': SCENES.get(sid, '未归场景'), 'turns': count}
            for sid, count in sorted(user.pop('_scene_turns').items(), key=lambda item: (-item[1], item[0]))]
        user['skill_preferences'] = [
            {'skill_id': sid, 'name': cat.get(sid, {}).get('name', sid), 'runs': count}
            for sid, count in sorted(user.pop('_skill_runs').items(), key=lambda item: (-item[1], item[0]))]
        user['conversations'] = len(user['conversations'])
        user['active_days'] = len(user['active_days'])
        user['scenes'] = sorted(user['scenes'])
        user['skills'] = sorted(user['skills'])
        # Sets are internal aggregation helpers; the booleans above are the
        # only values needed by dashboard filters.
    selected.sort(key=lambda u: (u['last_active'], u['created_at']), reverse=True)
    def matches(record):
        if record_kind == 'effective': return record['kind'] == 'chat' and bool(record.get('effective'))
        if record_kind == 'recommendation': return record['kind'] == 'recommendation' or bool(record.get('recommendations'))
        if record_kind == 'skill': return record['kind'] == 'chat' and bool(record.get('skills'))
        if record_kind == 'failed': return bool(record.get('failed') or record.get('pending'))
        if record_kind == 'material': return bool(record.get('materials'))
        if record_kind == 'entry': return record['kind'] in ('entry', 'login')
        return not record_kind or record['kind'] == record_kind
    records = sorted(filter(matches, records), key=lambda r: (r['time'], r['id']), reverse=True)
    total_records = len(records)
    page = min(page, max(1, (total_records + 19) // 20))
    return jsonify(success=True, items=selected, scenes=scenes,
        behavior_funnel=behavior_funnel,
        records=records[(page-1)*20:page*20], record_total=total_records, page=page, page_size=20,
        note='自然用户按唯一账号 ID 去重；本期活跃包含该时间范围内的登录、会话或 Skill 入口行为。场景筛选仅选人，保留该用户在所选时间内的全部场景交互。漏斗从本期活跃开始，逐级统计发起对话、使用 Skill 和成功产出。')
