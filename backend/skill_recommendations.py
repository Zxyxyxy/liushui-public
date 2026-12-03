"""First-party analytics for in-chat Skill recommendations.

The event store keeps routing metadata and Skill IDs only. Conversation text and
uploaded file contents remain in the permission-controlled conversation store.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from db import _conn

CLIENT_EVENTS = {"exposure", "click", "form_open"}
SERVER_EVENTS = {"route_selected", "route_form_shown", "route_choice_shown",
                 "run_started", "run_succeeded", "run_failed", "run_cancelled"}
ALL_EVENTS = CLIENT_EVENTS | SERVER_EVENTS
ENTRY_SOURCES = {"market_search", "market_browse", "detail_direct", "chat_direct", "workspace_direct"}


def now():
    return datetime.now(timezone.utc).isoformat()


def init_tables():
    with _conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS skill_recommendation_attempts (
          id TEXT PRIMARY KEY,
          user_id TEXT NOT NULL,
          thread_id TEXT NOT NULL,
          turn_id TEXT NOT NULL UNIQUE REFERENCES conversation_turns(id) ON DELETE CASCADE,
          scene TEXT NOT NULL DEFAULT '',
          intent_route TEXT NOT NULL DEFAULT 'unknown',
          intent_skill_id TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL,
          eligible INTEGER NOT NULL DEFAULT 1,
          delivered INTEGER NOT NULL DEFAULT 0,
          attachment_count INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS skill_recommendation_attempts_date
          ON skill_recommendation_attempts(created_at,scene,intent_route);
        CREATE TABLE IF NOT EXISTS skill_recommendation_candidates (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          attempt_id TEXT NOT NULL REFERENCES skill_recommendation_attempts(id) ON DELETE CASCADE,
          skill_id TEXT NOT NULL,
          rank INTEGER NOT NULL,
          recommendation_rank INTEGER,
          base_skill_id TEXT NOT NULL,
          is_primary INTEGER NOT NULL DEFAULT 0,
          match_method TEXT NOT NULL DEFAULT '',
          retrieval_score REAL,
          UNIQUE(attempt_id,skill_id)
        );
        CREATE INDEX IF NOT EXISTS skill_recommendation_candidates_skill
          ON skill_recommendation_candidates(skill_id,attempt_id);
        CREATE TABLE IF NOT EXISTS skill_recommendation_events (
          id TEXT PRIMARY KEY,
          attempt_id TEXT NOT NULL REFERENCES skill_recommendation_attempts(id) ON DELETE CASCADE,
          event_type TEXT NOT NULL,
          skill_id TEXT NOT NULL,
          turn_id TEXT NOT NULL DEFAULT '',
          inferred INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          UNIQUE(attempt_id,event_type,skill_id,id)
        );
        CREATE INDEX IF NOT EXISTS skill_recommendation_events_funnel
          ON skill_recommendation_events(attempt_id,event_type,skill_id);
        CREATE TABLE IF NOT EXISTS skill_entry_events (
          id TEXT PRIMARY KEY,
          attribution_id TEXT NOT NULL,
          user_id TEXT NOT NULL,
          skill_id TEXT NOT NULL,
          scene TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL,
          event_type TEXT NOT NULL,
          thread_id TEXT NOT NULL DEFAULT '',
          turn_id TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          UNIQUE(attribution_id,event_type,turn_id)
        );
        CREATE INDEX IF NOT EXISTS skill_entry_events_analysis
          ON skill_entry_events(created_at,scene,skill_id,source,event_type);
        ''')
        cols={r['name'] for r in c.execute('PRAGMA table_info(skill_recommendation_attempts)')}
        if 'delivered' not in cols:
            c.execute('ALTER TABLE skill_recommendation_attempts ADD COLUMN delivered INTEGER NOT NULL DEFAULT 1')
        candidate_cols={r['name'] for r in c.execute('PRAGMA table_info(skill_recommendation_candidates)')}
        if 'recommendation_rank' not in candidate_cols:
            c.execute('ALTER TABLE skill_recommendation_candidates ADD COLUMN recommendation_rank INTEGER')
        event_cols={r['name'] for r in c.execute('PRAGMA table_info(skill_recommendation_events)')}
        if 'inferred' not in event_cols:
            c.execute('ALTER TABLE skill_recommendation_events ADD COLUMN inferred INTEGER NOT NULL DEFAULT 0')
        c.execute('''DELETE FROM skill_recommendation_events WHERE event_type='exposure' AND rowid NOT IN
          (SELECT MIN(rowid) FROM skill_recommendation_events WHERE event_type='exposure' GROUP BY attempt_id,skill_id)''')
        c.execute('''DELETE FROM skill_recommendation_events WHERE event_type IN ('click','form_open') AND rowid NOT IN
          (SELECT MIN(rowid) FROM skill_recommendation_events WHERE event_type IN ('click','form_open')
           GROUP BY attempt_id,event_type,skill_id)''')
        c.execute('''DELETE FROM skill_recommendation_events WHERE event_type LIKE 'run_%' AND turn_id!='' AND rowid NOT IN
          (SELECT MIN(rowid) FROM skill_recommendation_events WHERE event_type LIKE 'run_%' AND turn_id!=''
           GROUP BY attempt_id,event_type,skill_id,turn_id)''')
        c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS skill_recommendation_event_once_exposure
          ON skill_recommendation_events(attempt_id,skill_id) WHERE event_type='exposure' ''')
        c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS skill_recommendation_event_once_card_action
          ON skill_recommendation_events(attempt_id,event_type,skill_id)
          WHERE event_type IN ('click','form_open')''')
        c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS skill_recommendation_event_once_run
          ON skill_recommendation_events(attempt_id,event_type,skill_id,turn_id)
          WHERE event_type LIKE 'run_%' AND turn_id!='' ''')


def create_attempt(*, user_id, thread_id, turn_id, scene, decision,
                   intent_route='unknown', intent_skill_id='', attachment_count=0):
    """Persist one completed message turn, including zero-card opportunities."""
    decision = decision if isinstance(decision, dict) else {}
    candidates = decision.get('candidates') if isinstance(decision.get('candidates'), list) else []
    attempt_id = uuid.uuid4().hex
    stamp = now()
    with _conn() as c:
        existing = c.execute('SELECT id FROM skill_recommendation_attempts WHERE turn_id=?', (turn_id,)).fetchone()
        if existing:
            return existing['id']
        c.execute('''INSERT INTO skill_recommendation_attempts
          (id,user_id,thread_id,turn_id,scene,intent_route,intent_skill_id,source,eligible,attachment_count,created_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (
            attempt_id, user_id, thread_id, turn_id, scene or '', intent_route or 'unknown',
            intent_skill_id or '', decision.get('source') or 'no_match',
            1 if decision.get('eligible', True) else 0,
            max(0, min(int(attachment_count or 0), 10)), stamp))
        displayed = decision.get('displayed') if isinstance(decision.get('displayed'), list) else []
        merged = {}
        for rank, item in enumerate(displayed, 1):
            if isinstance(item, dict) and item.get('skill_id'):
                merged[str(item['skill_id'])] = {**item, 'rank': rank, 'recommendation_rank': None}
        for rank, item in enumerate(candidates, 1):
            if isinstance(item, dict) and item.get('skill_id'):
                sid = str(item['skill_id'])
                shown = merged.get(sid, {})
                merged[sid] = {**item, **shown, 'skill_id': sid,
                               'rank': shown.get('rank', rank), 'recommendation_rank': rank, 'is_primary': True,
                               'base_skill_id': sid}
        rows = []
        for item in merged.values():
            if not isinstance(item, dict) or not item.get('skill_id'):
                continue
            score = item.get('retrieval_score')
            try:
                score = float(score) if score is not None else None
            except (TypeError, ValueError):
                score = None
            rows.append((attempt_id, str(item['skill_id']), int(item.get('rank', 999)),
                         item.get('recommendation_rank'),
                         str(item.get('base_skill_id') or item['skill_id']),
                         1 if item.get('is_primary', False) else 0,
                         str(item.get('match_method') or '')[:40], score))
        c.executemany('''INSERT OR IGNORE INTO skill_recommendation_candidates
          (attempt_id,skill_id,rank,recommendation_rank,base_skill_id,is_primary,match_method,retrieval_score)
          VALUES (?,?,?,?,?,?,?,?)''', rows)
        if intent_route == 'skill' and intent_skill_id:
            route_events = [(intent_skill_id, 'route_selected')]
            if decision.get('source') == 'automatic_skill_route' and decision.get('route_ui') in ('form', 'choice'):
                visible_type = 'route_' + decision['route_ui'] + '_shown'
                visible_ids = [str(x.get('skill_id')) for x in displayed
                               if isinstance(x, dict) and x.get('skill_id')]
                route_events.extend((sid, visible_type) for sid in visible_ids)
            for sid, event_type in route_events:
                c.execute('''INSERT OR IGNORE INTO skill_recommendation_events
                  (id,attempt_id,event_type,skill_id,turn_id,created_at) VALUES (?,?,?,?,?,?)''',
                  (uuid.uuid4().hex, attempt_id, event_type, sid, turn_id, stamp))
    return attempt_id


def mark_delivered(attempt_id, turn_id):
    with _conn() as c:
        c.execute('UPDATE skill_recommendation_attempts SET delivered=1 WHERE id=? AND turn_id=?',
                  (attempt_id, turn_id))


def _is_owned_candidate(c, attempt_id, user_id, skill_id, allow_routed=False):
    found = c.execute('''SELECT 1 FROM skill_recommendation_candidates x
      JOIN skill_recommendation_attempts a ON a.id=x.attempt_id
      WHERE x.attempt_id=? AND a.user_id=? AND x.skill_id=?''',
      (attempt_id, user_id, skill_id)).fetchone()
    if found or not allow_routed:
        return found is not None
    return c.execute('''SELECT 1 FROM skill_recommendation_attempts
      WHERE id=? AND user_id=? AND intent_route='skill' AND intent_skill_id=?''',
      (attempt_id, user_id, skill_id)).fetchone() is not None


def _insert_event(c, attempt_id, event_type, skill_id, *, turn_id='', inferred=False):
    c.execute('''INSERT OR IGNORE INTO skill_recommendation_events
      (id,attempt_id,event_type,skill_id,turn_id,inferred,created_at) VALUES (?,?,?,?,?,?,?)''',
      (uuid.uuid4().hex, attempt_id, event_type, skill_id, turn_id or '', int(inferred), now()))


def record_client_event(*, attempt_id, user_id, event_type, skill_id, event_id=''):
    if event_type not in CLIENT_EVENTS:
        raise ValueError('不支持的推荐事件')
    if not skill_id or len(str(skill_id)) > 120:
        raise ValueError('Skill 编号无效')
    with _conn() as c:
        if not _is_owned_candidate(c, attempt_id, user_id, skill_id, allow_routed=event_type == 'form_open'):
            return False
        implied = ['exposure'] if event_type == 'click' else ['exposure','click'] if event_type == 'form_open' else []
        for earlier in implied:
            if not c.execute('SELECT 1 FROM skill_recommendation_events WHERE attempt_id=? AND skill_id=? AND event_type=?',
                             (attempt_id, skill_id, earlier)).fetchone():
                _insert_event(c, attempt_id, earlier, skill_id, inferred=True)
        _insert_event(c, attempt_id, event_type, skill_id)
    return True


def is_user_candidate(attempt_id, user_id, skill_id):
    with _conn() as c:
        return _is_owned_candidate(c, attempt_id, user_id, skill_id, allow_routed=True)


def record_server_event(*, attempt_id, user_id, event_type, skill_id, turn_id):
    if not attempt_id or event_type not in SERVER_EVENTS:
        return False
    with _conn() as c:
        if not _is_owned_candidate(c, attempt_id, user_id, skill_id, allow_routed=True):
            return False
        attempt=c.execute('SELECT eligible FROM skill_recommendation_attempts WHERE id=?',(attempt_id,)).fetchone()
        if event_type == 'run_started' and attempt and attempt['eligible']:
            for earlier in ('exposure','click','form_open'):
                if not c.execute('SELECT 1 FROM skill_recommendation_events WHERE attempt_id=? AND skill_id=? AND event_type=?',
                                 (attempt_id, skill_id, earlier)).fetchone():
                    _insert_event(c, attempt_id, earlier, skill_id, inferred=True)
        _insert_event(c, attempt_id, event_type, skill_id, turn_id=turn_id)
    return True


def record_entry_event(*, attribution_id, user_id, skill_id, scene, source, event_type, thread_id='', turn_id=''):
    """Record a Skill entry/open-to-chat step without capturing search or chat text."""
    if event_type not in ('entry_open', 'chat_loaded'):
        raise ValueError('不支持的 Skill 入口事件')
    attribution_id = str(attribution_id or '').strip()
    skill_id = str(skill_id or '').strip()
    scene = str(scene or '').strip()
    source = str(source or '').strip()
    if not attribution_id or len(attribution_id) > 120 or not skill_id or len(skill_id) > 120:
        raise ValueError('入口编号或 Skill 编号无效')
    if source not in ENTRY_SOURCES or len(scene) > 40:
        raise ValueError('Skill 入口来源无效')
    stamp = now()
    with _conn() as c:
        thread_id = str(thread_id or '').strip()[:120]
        turn_id = str(turn_id or '').strip()[:120]
        if thread_id and not c.execute('SELECT 1 FROM chat_threads WHERE id=? AND user_id=?', (thread_id,user_id)).fetchone():
            return False
        if turn_id and not c.execute('''SELECT 1 FROM conversation_turns
          WHERE id=? AND user_id=? AND (?='' OR thread_id=?)''',(turn_id,user_id,thread_id,thread_id)).fetchone():
            return False
        if event_type == 'entry_open':
            c.execute('''INSERT OR IGNORE INTO skill_entry_events
              (id,attribution_id,user_id,skill_id,scene,source,event_type,thread_id,turn_id,created_at)
              VALUES (?,?,?,?,?,?,?,?,?,?)''',
              (uuid.uuid4().hex, attribution_id, user_id, skill_id, scene, source, event_type,thread_id,turn_id,stamp))
        else:
            parent = c.execute('''SELECT user_id,skill_id,scene,source FROM skill_entry_events
              WHERE attribution_id=? AND event_type='entry_open' ORDER BY created_at LIMIT 1''',
              (attribution_id,)).fetchone()
            if not parent or parent['user_id'] != user_id or parent['skill_id'] != skill_id:
                return False
            c.execute('''INSERT OR IGNORE INTO skill_entry_events
              (id,attribution_id,user_id,skill_id,scene,source,event_type,thread_id,turn_id,created_at)
              VALUES (?,?,?,?,?,?,?,?,?,?)''',
              (uuid.uuid4().hex, attribution_id, user_id, skill_id, parent['scene'], parent['source'],
               event_type,thread_id,turn_id,stamp))
    return True


def has_user_entry(attribution_id, user_id, skill_id):
    if not attribution_id:
        return False
    with _conn() as c:
        return c.execute('''SELECT 1 FROM skill_entry_events WHERE attribution_id=? AND user_id=?
          AND skill_id=? AND event_type='entry_open' LIMIT 1''',
          (attribution_id, user_id, skill_id)).fetchone() is not None


def record_attributed_run(*, attribution_id, user_id, skill_id, event_type, thread_id, turn_id):
    """Join a Skill run to its originating entry when the attribution is valid."""
    if event_type not in ('run_started', 'run_succeeded', 'run_failed', 'run_cancelled') or not turn_id:
        return False
    with _conn() as c:
        parent = c.execute('''SELECT scene,source FROM skill_entry_events WHERE attribution_id=?
          AND user_id=? AND skill_id=? AND event_type='entry_open' LIMIT 1''',
          (attribution_id, user_id, skill_id)).fetchone()
        if not parent:
            return False
        c.execute('''INSERT OR IGNORE INTO skill_entry_events
          (id,attribution_id,user_id,skill_id,scene,source,event_type,thread_id,turn_id,created_at)
          VALUES (?,?,?,?,?,?,?,?,?,?)''',
          (uuid.uuid4().hex, attribution_id, user_id, skill_id, parent['scene'], parent['source'],
           event_type, thread_id or '', turn_id, now()))
    return True


def entry_path_analytics(days=30, scene='', skill=''):
    # Treat an entry as the cohort anchor. All later steps remain attached to
    # the entry even if they happen after the selected date window; filtering
    # every event independently would otherwise show runs without their opens.
    clauses, args = ["event_type='entry_open'"], []
    if days != 'all':
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat()
        clauses.append('created_at>=?'); args.append(cutoff)
    if scene:
        clauses.append('scene=?'); args.append(scene)
    if skill:
        clauses.append('skill_id=?'); args.append(skill)
    cohort_where = ' WHERE ' + ' AND '.join(clauses)
    with _conn() as c:
        rows = [dict(r) for r in c.execute(f'''WITH entry_cohort AS (
            SELECT attribution_id,user_id,skill_id,scene,source FROM skill_entry_events{cohort_where}
          ) SELECT e.attribution_id,e.user_id,e.skill_id,e.scene,e.source,e.event_type,e.turn_id
            FROM skill_entry_events e JOIN entry_cohort b
              ON e.attribution_id=b.attribution_id AND e.user_id=b.user_id AND e.skill_id=b.skill_id''', args)]
    groups = {}
    for row in rows:
        g = groups.setdefault((row['skill_id'], row['scene'], row['source']), {
            'skill_id': row['skill_id'], 'scene': row['scene'], 'source': row['source'],
            'entries': set(), 'users': set(), 'detail_opens': 0, 'chat_loads': 0,
            'runs': set(), 'successes': set(), 'failed': set(), 'cancelled': set(),
        })
        g['entries'].add(row['attribution_id'])
        g['users'].add(row['user_id'])
        if row['event_type'] == 'entry_open': g['detail_opens'] += 1
        elif row['event_type'] == 'chat_loaded': g['chat_loads'] += 1
        elif row['event_type'] == 'run_started': g['runs'].add(row['turn_id'])
        elif row['event_type'] == 'run_succeeded': g['successes'].add(row['turn_id'])
        elif row['event_type'] == 'run_failed': g['failed'].add(row['turn_id'])
        elif row['event_type'] == 'run_cancelled': g['cancelled'].add(row['turn_id'])
    out = []
    for g in groups.values():
        g['entries'] = len(g['entries']); g['users'] = len(g['users'])
        for key in ('runs', 'successes', 'failed', 'cancelled'):
            g[key] = len(g[key])
        g['entry_to_chat_rate'] = round(g['chat_loads'] * 100 / g['detail_opens'], 1) if g['detail_opens'] else 0
        g['chat_to_run_rate'] = round(g['runs'] * 100 / g['chat_loads'], 1) if g['chat_loads'] else 0
        g['run_success_rate'] = round(g['successes'] * 100 / g['runs'], 1) if g['runs'] else 0
        out.append(g)
    return sorted(out, key=lambda x: (x['skill_id'], x['source']))


def skill_path_analytics(days=30, scene='', skill=''):
    """Cross-tab entry paths around each stable Skill ID for scene-level attribution."""
    clauses, args = ['a.delivered=1'], []
    if days != 'all':
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat()
        clauses.append('a.created_at>=?'); args.append(cutoff)
    if scene:
        clauses.append('a.scene=?'); args.append(scene)
    where = ' WHERE ' + ' AND '.join(clauses)
    with _conn() as c:
        attempts = [dict(r) for r in c.execute('SELECT a.* FROM skill_recommendation_attempts a' + where, args)]
        candidate_rows = [dict(r) for r in c.execute(f'''SELECT x.*,a.scene,a.source,a.user_id,a.intent_route,a.intent_skill_id,a.eligible,a.id AS attempt_id
          FROM skill_recommendation_candidates x JOIN skill_recommendation_attempts a ON a.id=x.attempt_id{where}''', args)]
        events = [dict(r) for r in c.execute(f'''SELECT e.* FROM skill_recommendation_events e
          JOIN skill_recommendation_attempts a ON a.id=e.attempt_id{where}''', args)]
        usage_clauses, usage_args = [], []
        if days != 'all':
            usage_clauses.append('started_at>=?')
            usage_args.append((datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat())
        if scene:
            usage_clauses.append('scene=?')
            usage_args.append(scene)
        usage_where = ' WHERE ' + ' AND '.join(usage_clauses) if usage_clauses else ''
        usage_rows = [dict(r) for r in c.execute(
            'SELECT id,user_id,skill_id,messages,events FROM conversation_turns' + usage_where,
            usage_args)]

    # Count actual Skill runs independently of recommendation exposure. A user
    # is one unit per Skill within the selected scene and period, even if they
    # ran it multiple times or through multiple entry paths.
    usage_by_skill = {}
    for turn in usage_rows:
        used = {turn.get('skill_id')} if turn.get('skill_id') else set()
        try:
            turn_events = json.loads(turn.get('events') or '[]')
        except (TypeError, ValueError):
            turn_events = []
        for event in turn_events:
            if isinstance(event, dict) and event.get('type') in ('tool_start', 'tool_done') and event.get('skill_id'):
                used.add(event['skill_id'])
        try:
            messages = json.loads(turn.get('messages') or '[]')
        except (TypeError, ValueError):
            messages = []
        for message in messages:
            if not isinstance(message, dict):
                continue
            for artifact in message.get('_artifacts') or []:
                if isinstance(artifact, dict) and artifact.get('skill_id'):
                    used.add(artifact['skill_id'])
        for sid in used:
            bucket = usage_by_skill.setdefault(sid, {'users': set(), 'turns': set()})
            bucket['users'].add(turn['user_id'])
            bucket['turns'].add(turn['id'])
    entry_rows = entry_path_analytics(days, scene, skill)
    entry_source_totals = {}
    for event in entry_rows:
        g = entry_source_totals.setdefault(event['source'], {
            'source': event['source'], 'entries': 0, 'users': 0, 'chat_loads': 0,
            'runs': 0, 'successes': 0, 'failed': 0, 'cancelled': 0,
        })
        for key in ('entries','users','chat_loads','runs','successes','failed','cancelled'):
            g[key] += event.get(key, 0)

    # The denominator is all eligible conversation turns in the selected scene and
    # period. It must not shrink to only turns where this Skill was already a
    # recommendation candidate; otherwise a per-Skill recommendation rate is biased.
    eligible_ids = {a['id'] for a in attempts if a['eligible']}
    event_map = {}
    attempt_event_map = {}
    for event in events:
        event_map.setdefault((event['attempt_id'], event['skill_id']), []).append(event)
        attempt_event_map.setdefault(event['attempt_id'], []).append(event)
    recommended = {}
    route_attempts = {}
    method_counts = {}
    skill_scenes = {}
    attempt_scenes = {a['id']: (a['scene'] or '未归类') for a in attempts}
    for row in candidate_rows:
        if skill and row['skill_id'] != skill:
            continue
        sid = row['skill_id']
        skill_scenes.setdefault(sid, set()).add(row['scene'] or '未归类')
        if row['is_primary'] and row['eligible']:
            r = recommended.setdefault(sid, {'attempts': set(), 'users': set()})
            r['attempts'].add(row['attempt_id']); r['users'].add(row['user_id'])
            # Attribute the recommendation to the matcher that actually put
            # the candidate on the card.  The attempt source describes the
            # whole turn and can be a different mechanism (for example an
            # intent route with a name-matched fallback), so using it here
            # made two distinct mechanisms render with the same label.
            method = row.get('match_method') or row.get('source') or 'unknown'
            method_counts.setdefault(sid, {}).setdefault(method, 0)
            method_counts[sid][method] += 1
        if row['intent_route'] == 'skill' and row['intent_skill_id'] == sid:
            route_attempts.setdefault(sid, set()).add(row['attempt_id'])

    for event in events:
        if skill and event['skill_id'] != skill:
            continue
        if event['event_type'] in ('route_selected', 'route_form_shown', 'route_choice_shown'):
            skill_scenes.setdefault(event['skill_id'], set()).add(attempt_scenes.get(event['attempt_id'], '未归类'))
        if event['event_type'] in ('route_selected', 'route_form_shown', 'route_choice_shown'):
            route_attempts.setdefault(event['skill_id'], set()).add(event['attempt_id'])

    market_groups = {}
    for row in entry_rows:
        market_groups.setdefault(row['skill_id'], {}).setdefault(row['source'], row)
        skill_scenes.setdefault(row['skill_id'], set()).add(row['scene'] or '未归类')

    skill_ids = set(recommended) | set(route_attempts) | set(market_groups) | set(usage_by_skill)
    if skill:
        skill_ids.add(skill)
    summaries = []
    for sid in skill_ids:
        rec = recommended.get(sid, {'attempts': set(), 'users': set()})
        entry = market_groups.get(sid, {})
        search = entry.get('market_search', {})
        browse = entry.get('market_browse', {})
        routes = route_attempts.get(sid, set())
        summaries.append({
            'skill_id': sid, 'recommendations': len(rec['attempts']), 'recommended_users': len(rec['users']),
            'usage_users': len(usage_by_skill.get(sid, {}).get('users', set())),
            'usage_runs': len(usage_by_skill.get(sid, {}).get('turns', set())),
            'scenes': sorted(skill_scenes.get(sid, set())),
            'recommendation_rate': round(100 * len(rec['attempts']) / len(eligible_ids), 1) if eligible_ids else 0,
            'intent_routes': len(routes),
            'market_search_opens': search.get('detail_opens', 0), 'market_search_loads': search.get('chat_loads', 0),
            'market_search_runs': search.get('runs', 0), 'market_browse_opens': browse.get('detail_opens', 0),
            'market_browse_loads': browse.get('chat_loads', 0), 'market_browse_runs': browse.get('runs', 0),
        })
    summaries.sort(key=lambda x: (-x['recommendations'] - x['intent_routes'] - x['market_search_opens'] - x['market_browse_opens'], x['skill_id']))

    selected = skill
    if not selected and summaries:
        selected = summaries[0]['skill_id']
    rec = recommended.get(selected, {'attempts': set(), 'users': set()})
    rec_events = [e for e in events if e['skill_id'] == selected and e['attempt_id'] in rec['attempts']]
    def event_attempts(rows, *event_types):
        """Count one stage once per recommendation attempt and Skill.

        A single turn may emit both a route event and a client event.  The
        dashboard is a path view, so duplicate events must not inflate a
        stage or make a later stage larger than its cohort.
        """
        return {e['attempt_id'] for e in rows if e['event_type'] in event_types}
    rec_attempts = rec['attempts']
    rec_sources = method_counts.get(selected, {})
    recommendation_path = {
        'source': 'agent_recommendation', 'label': 'Agent 推荐卡', 'opportunities': len(eligible_ids),
        'entries': len(rec_attempts), 'users': len(rec['users']),
        'exposures': len(event_attempts([e for e in rec_events if not e['inferred']], 'exposure')),
        'inferred_exposures': len(event_attempts([e for e in rec_events if e['inferred']], 'exposure')),
        'exposure_count': len(event_attempts(rec_events, 'exposure')),
        'clicks': len(event_attempts(rec_events, 'click')),
        'forms': len(event_attempts(rec_events, 'form_open')),
        'runs': len(event_attempts(rec_events, 'run_started')),
        'successes': len(event_attempts(rec_events, 'run_succeeded')),
        'failed': len(event_attempts(rec_events, 'run_failed')),
        'cancelled': len(event_attempts(rec_events, 'run_cancelled')),
        'methods': rec_sources,
    }
    recommendation_path['recommendation_rate'] = round(100 * recommendation_path['entries'] / recommendation_path['opportunities'], 1) if recommendation_path['opportunities'] else 0
    recommendation_path['exposure_rate'] = round(100 * recommendation_path['exposure_count'] / recommendation_path['entries'], 1) if recommendation_path['entries'] else 0
    recommendation_path['click_rate'] = round(100 * recommendation_path['clicks'] / recommendation_path['exposure_count'], 1) if recommendation_path['exposure_count'] else 0
    recommendation_path['click_to_run_rate'] = round(100 * recommendation_path['runs'] / recommendation_path['clicks'], 1) if recommendation_path['clicks'] else 0
    recommendation_path['run_success_rate'] = round(100 * recommendation_path['successes'] / recommendation_path['runs'], 1) if recommendation_path['runs'] else 0
    route_ids = route_attempts.get(selected, set())
    route_events = [e for e in events if e['skill_id'] == selected and e['attempt_id'] in route_ids]
    intent_path = {
        'source': 'agent_intent_route', 'label': 'Agent 意图识别', 'opportunities': len(route_ids),
        'entries': len(route_ids), 'users': len({a['user_id'] for a in attempts if a['id'] in route_ids}),
        'exposures': len(event_attempts(route_events, 'route_form_shown', 'route_choice_shown')),
        'inferred_exposures': 0,
        'clicks': len(event_attempts(route_events, 'route_selected')),
        'forms': len(event_attempts(route_events, 'route_form_shown')),
        'runs': len(event_attempts(route_events, 'run_started')),
        'successes': len(event_attempts(route_events, 'run_succeeded')),
        'methods': {},
    }
    intent_path['route_to_run_rate'] = round(100 * intent_path['runs'] / intent_path['entries'], 1) if intent_path['entries'] else 0
    intent_path['route_to_open_rate'] = round(100 * intent_path['exposures'] / intent_path['entries'], 1) if intent_path['entries'] else 0
    # The numerator is runs after an operation entry was shown, so use shown
    # operation entries as the denominator (not every routed intent).
    shown = event_attempts(route_events, 'route_form_shown', 'route_choice_shown')
    runs_after_shown = event_attempts(route_events, 'run_started') & shown
    intent_path['open_to_run_rate'] = round(100 * len(runs_after_shown) / len(shown), 1) if shown else 0
    intent_path['run_success_rate'] = round(100 * intent_path['successes'] / intent_path['runs'], 1) if intent_path['runs'] else 0
    entry_by_source = {row['source']: row for row in entry_rows if row['skill_id'] == selected}
    paths = [recommendation_path, intent_path]
    for source, label in (('market_search', '市场搜索'), ('market_browse', '市场浏览'),
                          ('detail_direct', '直接进入 Skill'), ('chat_direct', '对话中直接调用'),
                          ('workspace_direct', '工作台调用')):
        entry = entry_by_source.get(source, {})
        paths.append({
            'source': source, 'label': label, 'opportunities': entry.get('detail_opens', 0),
            'entries': entry.get('detail_opens', 0), 'users': entry.get('users', 0),
            'exposures': entry.get('detail_opens', 0), 'inferred_exposures': 0,
            'clicks': entry.get('chat_loads', 0), 'forms': entry.get('chat_loads', 0),
            'runs': entry.get('runs', 0), 'successes': entry.get('successes', 0),
            'failed': entry.get('failed', 0), 'cancelled': entry.get('cancelled', 0),
            'entry_to_chat_rate': entry.get('entry_to_chat_rate', 0),
            'chat_to_run_rate': entry.get('chat_to_run_rate', 0),
            'run_success_rate': entry.get('run_success_rate', 0), 'methods': {},
        })
    return {
        'eligible_turns': len(eligible_ids), 'selected_skill_id': selected,
        'usage_users': len(usage_by_skill.get(selected, {}).get('users', set())),
        'usage_runs': len(usage_by_skill.get(selected, {}).get('turns', set())),
        'skills': summaries, 'paths': paths, 'entry_source_totals': list(entry_source_totals.values()),
        'entry_paths_available': bool(entry_rows),
        'note': '推荐卡与意图识别统计来自对话埋点；市场入口按所选周期内的入口打开作为 cohort，计算后续载入、运行和成功。推荐率分母为所选场景的全部可推荐轮次，不因 Skill 筛选而缩小。历史运行若没有入口编号，不会猜测归因。只保存 Skill、场景、入口和事件，不采集搜索词或聊天正文。',
    }


def analytics(days=30, scene='', route='', skill=''):
    """Return empirical frequency and funnel metrics. No message or file text is read."""
    clauses, args = ['a.delivered=1'], []
    if days != 'all':
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat()
        clauses.append('a.created_at>=?'); args.append(cutoff)
    if scene:
        clauses.append('a.scene=?'); args.append(scene)
    if route:
        clauses.append('a.intent_route=?'); args.append(route)
    if skill:
        clauses.append('EXISTS (SELECT 1 FROM skill_recommendation_candidates sx WHERE sx.attempt_id=a.id AND sx.skill_id=?)')
        args.append(skill)
    where = ' WHERE ' + ' AND '.join(clauses)
    with _conn() as c:
        attempts = [dict(r) for r in c.execute('SELECT a.* FROM skill_recommendation_attempts a' + where, args)]
        if not attempts:
            return {
                'totals': {'轮次': 0, '可推荐轮次': 0, '有推荐轮次': 0, '推荐率 %': 0,
                           '视口曝光卡': 0, '补记曝光卡': 0, '卡片点击': 0, '打开表单': 0,
                           '开始运行': 0, '成功运行': 0},
                'by_scene': [], 'by_route': [], 'by_source': [], 'by_skill': [],
                'by_route_skill': [], 'by_input': [],
                'note': '推荐分析从新埋点启用后开始；历史对话没有候选与曝光记录，无法准确回算。概率为观测频率，不是模型置信度。',
            }
        candidate_rows = [dict(r) for r in c.execute(
            f'''SELECT x.*,a.scene,a.intent_route,a.source,a.eligible,a.user_id,a.thread_id,a.turn_id,a.created_at
                FROM skill_recommendation_candidates x JOIN skill_recommendation_attempts a ON a.id=x.attempt_id
                {where}''', args)]
        events = [dict(r) for r in c.execute(
            f'''SELECT e.* FROM skill_recommendation_events e
                JOIN skill_recommendation_attempts a ON a.id=e.attempt_id {where}''', args)]

    event_map = {}
    attempt_events = {}
    for e in events:
        event_map.setdefault((e['attempt_id'], e['skill_id']), []).append(e)
        attempt_events.setdefault(e['attempt_id'], []).append(e)
    rec_attempt_ids = {r['attempt_id'] for r in candidate_rows if r['is_primary'] and r['eligible']}
    eligible = [a for a in attempts if a['eligible']]
    eligible_ids = {a['id'] for a in eligible}

    def pct(n, d):
        return round(n / d * 100, 1) if d else 0

    card_events = [e for e in events if e['attempt_id'] in eligible_ids]
    funnel = {name: sum(e['event_type'] == typ and not e['inferred'] for e in card_events)
              for name, typ in [('exposure', 'exposure'), ('click', 'click'), ('form', 'form_open'),
                                ('start', 'run_started'), ('success', 'run_succeeded')]}
    inferred_funnel = {name: sum(e['event_type'] == typ and bool(e['inferred']) for e in card_events)
                       for name, typ in [('exposure', 'exposure'), ('click', 'click'), ('form', 'form_open')]}
    totals = {
        '轮次': len(attempts), '可推荐轮次': len(eligible), '有推荐轮次': len(rec_attempt_ids),
        '推荐率 %': pct(len(rec_attempt_ids), len(eligible)),
        '视口曝光卡': funnel['exposure'], '补记曝光卡': inferred_funnel['exposure'],
        '卡片点击': funnel['click'] + inferred_funnel['click'],
        '打开表单': funnel['form'] + inferred_funnel['form'],
        '开始运行': funnel['start'], '成功运行': funnel['success'],
    }

    def grouped(field, name_fn=None):
        groups = {}
        for a in attempts:
            key = a.get(field) or ('未识别' if field == 'intent_route' else '未归类')
            groups.setdefault(key, []).append(a)
        out = []
        for key, group in groups.items():
            group_ids = {a['id'] for a in group}
            elig = sum(bool(a['eligible']) for a in group)
            recommended = len(group_ids & rec_attempt_ids)
            out.append({field: key, 'name': name_fn(key) if name_fn else key,
                        'attempts': len(group), 'eligible': elig, 'recommended': recommended,
                        'recommendation_rate': pct(recommended, elig),
                        'auto_skill_routes': sum(a['intent_route'] == 'skill' and bool(a['intent_skill_id']) for a in group)})
        return sorted(out, key=lambda x: (-x['attempts'], str(x[field])))

    by_skill = {}
    for r in candidate_rows:
        if not r['eligible']:
            continue
        b = by_skill.setdefault(r['skill_id'], {
            'skill_id': r['skill_id'], 'recommendations': 0, 'exposures': 0, 'inferred_exposures': 0,
            'clicks': 0, 'forms': 0, 'runs': 0, 'successes': 0,
            'sample_thread_id': r['thread_id'], 'scenes': set(), 'routes': set(),
            'sample_turn_id': r['turn_id'],
            'recommended_users': set(),
            'retrieval_scores': [],
        })
        b['recommendations'] += 1 if r['is_primary'] else 0
        if r['is_primary']:
            b['recommended_users'].add(r['user_id'])
        b['scenes'].add(r['scene'] or '未归类')
        b['routes'].add(r['intent_route'] or 'unknown')
        evs = event_map.get((r['attempt_id'], r['skill_id']), [])
        kinds = {e['event_type'] for e in evs}
        b['exposures'] += any(e['event_type'] == 'exposure' and not e['inferred'] for e in evs)
        b['inferred_exposures'] += any(e['event_type'] == 'exposure' and e['inferred'] for e in evs)
        b['clicks'] += 'click' in kinds
        b['forms'] += 'form_open' in kinds
        b['runs'] += any(e['event_type'] == 'run_started' for e in evs)
        b['successes'] += any(e['event_type'] == 'run_succeeded' for e in evs)
        if r['is_primary'] and r['retrieval_score'] is not None:
            b['retrieval_scores'].append(r['retrieval_score'])
    skill_list = []
    for b in by_skill.values():
        recs, exposures = b['recommendations'], b['exposures']
        b['recommendation_rate'] = pct(recs, len(eligible))
        b['click_rate'] = pct(b['clicks'], exposures + b['inferred_exposures'])
        b['run_rate'] = pct(b['runs'], b['clicks'])
        b['success_rate'] = pct(b['successes'], b['runs'])
        b['scenes'] = sorted(b['scenes']); b['routes'] = sorted(b['routes'])
        scores = b.pop('retrieval_scores')
        b['avg_retrieval_score'] = round(sum(scores) / len(scores), 3) if scores else None
        b['users'] = len(b.pop('recommended_users'))
        skill_list.append(b)
    skill_list.sort(key=lambda x: (-x['recommendations'], x['skill_id']))
    input_groups = {}
    for a in attempts:
        label = '含上传材料' if a['attachment_count'] else '纯文本'
        input_groups.setdefault(label, []).append(a)
    by_input = []
    for label, group in input_groups.items():
        group_ids = {a['id'] for a in group}
        eligible_count = sum(bool(a['eligible']) for a in group)
        recommended_count = len(group_ids & rec_attempt_ids)
        by_input.append({'input': label, 'attempts': len(group), 'eligible': eligible_count,
                         'recommended': recommended_count,
                         'recommendation_rate': pct(recommended_count, eligible_count)})
    by_input.sort(key=lambda x: x['input'])
    source_groups = {}
    for a in attempts:
        source_groups.setdefault(a['source'], []).append(a)
    by_source = []
    for source, group in source_groups.items():
        ids_in_group = {a['id'] for a in group}
        eligible_count = sum(bool(a['eligible']) for a in group)
        recommended_count = len(ids_in_group & rec_attempt_ids)
        by_source.append({'source': source, 'attempts': len(group), 'eligible': eligible_count,
                          'recommended': recommended_count,
                          'recommendation_rate': pct(recommended_count, eligible_count)})
    by_source.sort(key=lambda x: (-x['attempts'], x['source']))
    routed = {}
    for a in attempts:
        if a['intent_route'] != 'skill':
            continue
        for event in attempt_events.get(a['id'], []):
            if event['event_type'] not in ('route_selected','route_form_shown','route_choice_shown'):
                continue
            sid = event['skill_id']
            b = routed.setdefault(sid, {'skill_id': sid, 'routes': 0, 'forms_shown': 0,
                                        'choices_shown': 0, 'runs': 0, 'successes': 0,
                                        '_attempts': set()})
            b['_attempts'].add(a['id'])
            if event['event_type'] == 'route_form_shown': b['forms_shown'] += 1
            elif event['event_type'] == 'route_choice_shown': b['choices_shown'] += 1
        for event in attempt_events.get(a['id'], []):
            b = routed.get(event['skill_id'])
            if not b: continue
            if event['event_type'] == 'run_started': b['runs'] += 1
            elif event['event_type'] == 'run_succeeded': b['successes'] += 1
    route_skills = list(routed.values())
    for b in route_skills:
        b['routes'] = len(b.pop('_attempts'))
        b['run_rate'] = pct(b['runs'], b['routes'])
        b['success_rate'] = pct(b['successes'], b['runs'])
    route_skills.sort(key=lambda x: (-x['routes'], x['skill_id']))
    return {
        'totals': totals,
        'by_scene': grouped('scene'),
        'by_route': grouped('intent_route'),
        'by_source': by_source,
        'by_input': by_input,
        'by_skill': [row for row in skill_list if not skill or row['skill_id'] == skill],
        'by_route_skill': [row for row in route_skills if not skill or row['skill_id'] == skill],
        'note': '整体推荐率 = 有首选推荐卡的可统计轮次 ÷ 可推荐轮次；单个 Skill 占比 = 该 Skill 作为首选的轮次 ÷ 全部可推荐轮次。不同 Skill 可在同一轮同时出现，占比不可相加。点击率以视口曝光或后续操作补记的曝光为分母；成功运行率以已提交运行次数为分母。检索分数仅是关键词排序相关度，不是推荐概率；名称匹配没有置信分数。历史数据自新埋点启用后开始。',
    }
