"""Management conversation browsing and analytics, sourced only from persisted records."""
import json
from datetime import datetime, timedelta, timezone
from flask import Blueprint, jsonify, request, g
from db import _conn
from admin_api import require_admin, body, SCENES
import commerce

bp=Blueprint('admin_conversations',__name__)
NOTE='历史会话仅恢复已保存的消息和成果；失败、取消、执行步骤及耗时从本版本起记录。Token、成本、用户逐轮反馈及导出事件尚未采集，不据此计算转化率。'
CATEGORIES=('内容不准确','未满足需求','材料处理问题','工具执行失败','响应过慢','引导不清晰','其他')
PATH_SOURCES=('agent_recommendation','agent_intent_route','market_search','market_browse','detail_direct','chat_direct','workspace_direct')
PATH_STAGES=('opportunity','recommendation','exposure','click','form_open','route','chat_loaded','run_started','run_succeeded','run_failed','run_cancelled')


def parse(value,default):
    try: return json.loads(value)
    except (TypeError,ValueError): return default


def safe(value):
    if isinstance(value,dict):
        return {k:('[已隐藏]' if any(x in k.lower() for x in ('api_key','password','authorization','secret','access_token')) else safe(v)) for k,v in value.items()}
    if isinstance(value,list): return [safe(v) for v in value]
    return value


def catalog():
    from skill_retrieval import load_skills_from_frontend_data
    import product_catalog
    result={s.id:{'id':s.id,'name':s.name,'scene':s.scene} for s in load_skills_from_frontend_data()}
    for sid,row in product_catalog.skill_rows().items():
        if row['published']:
            config=json.loads(row['published'])
            result[sid]={'id':sid,'name':config['name'],'scene':config['scene'],'skill_code':row['skill_code']}
        elif row['draft']:
            config=json.loads(row['draft'])
            result[sid]={'id':sid,'name':config['name'],'scene':config['scene'],'skill_code':row['skill_code']}
    return result


def enrich_identity(item, cat, sid=None, historical_name=None):
    sid = sid or item.get('skill_id')
    if not sid: return item
    current = cat.get(sid, {})
    item['skill_id'] = sid
    item['skill_code'] = item.get('skill_code') or current.get('skill_code') or ''
    if not item.get('skill_name'):
        item['skill_name'] = historical_name or current.get('name') or sid
        item['skill_name_source'] = 'recorded' if historical_name else 'current' if current else 'unknown'
    else: item.setdefault('skill_name_source', 'recorded')
    return item


def turn_dict(row, cat=None):
    cat = catalog() if cat is None else cat
    t=dict(row); t['messages']=parse(t['messages'],[]); t['events']=parse(t['events'],[])
    t['skill_snapshot']=parse(t.get('skill_snapshot'),{})
    t['artifacts']=[]; t['tools']=[]; seen=set()
    for m in t['messages']:
        if not isinstance(m,dict): continue
        for art in m.get('_artifacts') or []:
            if not isinstance(art,dict): continue
            key=art.get('output_id') or (art.get('skill_id',''),json.dumps(art.get('output',''),ensure_ascii=False,sort_keys=True,default=str))
            if key not in seen: t['artifacts'].append(art); seen.add(key)
        for call in m.get('tool_calls') or []:
            f=call.get('function') or {}; args=f.get('arguments','')
            result=next((x.get('content','') for x in t['messages'] if x.get('role')=='tool' and x.get('tool_call_id')==call.get('id')),None)
            event=next((e for e in t['events'] if e.get('tool_call_id')==call.get('id') and e.get('skill_id')), {})
            sid=event.get('skill_id') or next((sid for sid in cat if f.get('name')=='run_'+sid.replace('-','_')), '')
            identity={k:v for k,v in event.items() if k.startswith('skill_')}
            t['tools'].append({'id':call.get('id'), 'name':f.get('name'), 'skill_id':sid, **identity, 'input':safe(parse(args,args)), 'output':result})
    t['skills']=list(dict.fromkeys(([t['skill_id']] if t['skill_id'] else [])+[a['skill_id'] for a in t['artifacts'] if a.get('skill_id')]+[e['skill_id'] for e in t['events'] if e.get('skill_id') and e.get('type') in ('tool_start','tool_done')]))
    fields=next((m.get('_submitted_fields') for m in t['messages'] if m.get('_submitted_fields')),None)
    # Only user-visible messages; model prompts and raw tool contexts stay out of the transcript.
    t['messages']=[{'role':m['role'],'content':m.get('_text',m.get('content','')),
                    'attachments':m.get('_attachments',[]),'form':m.get('_form'),'choice':m.get('_choice'),
                    'recommended':m.get('_recommended',[])} for m in t['messages']
                   if m.get('role') in ('user','assistant')]
    if not t['tools']:
        for index,event in enumerate(e for e in t['events'] if e.get('type')=='tool_done'):
            sid=event.get('skill_id') or ''
            art=next((a for a in t['artifacts'] if a.get('skill_id')==sid),None)
            t['tools'].append({'id':f"{t['id']}-{index}",'name':event.get('name') or sid, **{k:v for k,v in event.items() if k.startswith('skill_')},
                               'input':fields if sid==t['skill_id'] else None,
                               'output':art.get('output') if art else t['error'] or None})
    if not t['tools'] and t['skill_id']:
        t['tools']=[{'id':t['id'],'name':t['skill_id'],'skill_id':t['skill_id'],**t['skill_snapshot'],'input':fields or t['question'],
                     'output':t['artifacts'][0].get('output') if t['artifacts'] else t['error'] or None}]
    for event in t['events']:
        if event.get('type') in ('tool_start','tool_done'):
            enrich_identity(event,cat,historical_name=event.get('name'))
    for art in t['artifacts']:
        enrich_identity(art,cat,historical_name=art.get('name'))
    for tool in t['tools']:
        sid=tool.get('skill_id')
        # Prefer an observed execution snapshot, then an artifact from that same skill.
        evidence=next((e for e in t['events'] if e.get('tool_call_id')==tool.get('id') and e.get('skill_id')), None)
        if evidence is None and sid:
            candidates=[e for e in t['events'] if e.get('skill_id')==sid and e.get('type')=='tool_start']
            if len(candidates)==1: evidence=candidates[0]
        if evidence is None and sid:
            evidence=next((a for a in t['artifacts'] if a.get('skill_id')==sid), {})
        for key in ('skill_id','skill_code','skill_name','skill_name_source','skill_version'):
            if not tool.get(key) and (evidence or {}).get(key): tool[key]=evidence[key]
        enrich_identity(tool,cat)
    return t


def filters():
    a=request.args; days=a.get('days','30')
    if days not in ('7','30','90','all'): raise ValueError('时间范围无效')
    scene=a.get('scene','')
    if scene and scene not in (*SCENES,'none'): raise ValueError('场景无效')
    status=a.get('status','')
    if status not in ('','success','failed','cancelled','interrupted','running','legacy','needs_review','needs_input','review'): raise ValueError('记录状态无效')
    conditions=[]; args=[]
    if days!='all':
        conditions.append('t.started_at>=?'); args.append((datetime.now(timezone.utc)-timedelta(days=int(days))).isoformat())
    if scene: conditions.append('t.scene=?'); args.append('' if scene=='none' else scene)
    if a.get('user_id'): conditions.append('t.user_id=?'); args.append(a['user_id'])
    if status=='review': conditions.append("EXISTS (SELECT 1 FROM conversation_reviews v WHERE v.turn_id=t.id AND v.status!='resolved')")
    elif status: conditions.append('t.status=?'); args.append(status)
    skill=a.get('skill','')
    if len(skill)>100: raise ValueError('Skill 无效')
    skill_scope=a.get('skill_scope','')
    if skill_scope not in ('','executed'): raise ValueError('Skill 记录范围无效')
    if skill and skill_scope=='executed':
        conditions.append("""(t.skill_id=? OR EXISTS(SELECT 1 FROM json_each(t.messages) m,
          json_each(m.value,'$._artifacts') art WHERE json_extract(art.value,'$.skill_id')=?)
          OR EXISTS(SELECT 1 FROM json_each(t.events) e WHERE json_extract(e.value,'$.skill_id')=?
            AND json_extract(e.value,'$.type') IN ('tool_start','tool_done')))""")
        args.extend([skill,skill,skill])
    elif skill and not a.get('path_source'):
        conditions.append("""(t.skill_id=? OR EXISTS(SELECT 1 FROM json_each(t.messages) m,
          json_each(m.value,'$._artifacts') a WHERE json_extract(a.value,'$.skill_id')=?)
          OR EXISTS(SELECT 1 FROM json_each(t.events) e WHERE json_extract(e.value,'$.skill_id')=?
            AND json_extract(e.value,'$.type') IN ('tool_start','tool_done'))
          OR EXISTS(SELECT 1 FROM skill_recommendation_attempts pa JOIN skill_recommendation_candidates pc ON pc.attempt_id=pa.id
            WHERE pa.turn_id=t.id AND pc.skill_id=?)
          OR EXISTS(SELECT 1 FROM skill_recommendation_attempts pa
            WHERE pa.turn_id=t.id AND pa.intent_route='skill' AND pa.intent_skill_id=?)
          OR EXISTS(SELECT 1 FROM skill_entry_events ee
            WHERE ee.skill_id=? AND (ee.turn_id=t.id OR ee.thread_id=t.thread_id)))""")
        args.extend([skill,skill,skill,skill,skill,skill])
    path_source=a.get('path_source','')
    path_stage=a.get('path_stage','')
    if path_source not in ('',*PATH_SOURCES): raise ValueError('入口来源无效')
    if path_stage not in ('',*PATH_STAGES): raise ValueError('路径阶段无效')
    if path_stage and not path_source: raise ValueError('缺少入口来源')
    if path_source or path_stage:
        # Recommendation and intent-route events are anchored to the originating
        # conversation turn. Entry events are anchored to the same thread/turn
        # once the user loads or runs the Skill; detail-page-only opens have no
        # conversation to show and therefore stay in the path aggregate only.
        stage=path_stage
        if path_source == 'agent_recommendation':
            if stage == 'opportunity':
                conditions.append("EXISTS (SELECT 1 FROM skill_recommendation_attempts pa WHERE pa.turn_id=t.id AND pa.delivered=1 AND pa.eligible=1)")
            elif stage == 'recommendation':
                conditions.append('''EXISTS (SELECT 1 FROM skill_recommendation_attempts pa
                  JOIN skill_recommendation_candidates pc ON pc.attempt_id=pa.id
                  WHERE pa.turn_id=t.id AND pa.delivered=1 AND pa.eligible=1
                    AND pc.is_primary=1 AND (?='' OR pc.skill_id=?))''')
                args.extend([skill,skill])
            else:
                event_type=stage
                turn_match='pe.turn_id=t.id' if stage.startswith('run_') else 'pa.turn_id=t.id'
                conditions.append('''EXISTS (SELECT 1 FROM skill_recommendation_attempts pa
                  JOIN skill_recommendation_events pe ON pe.attempt_id=pa.id
                  WHERE '''+turn_match+''' AND pa.delivered=1 AND pa.eligible=1
                    AND (?='' OR pe.skill_id=?) AND pe.event_type=?
                    AND EXISTS (SELECT 1 FROM skill_recommendation_candidates pc
                      WHERE pc.attempt_id=pa.id AND pc.skill_id=pe.skill_id AND pc.is_primary=1))''')
                args.extend([skill,skill,event_type])
        elif path_source == 'agent_intent_route':
            if stage == 'route':
                conditions.append("""EXISTS (SELECT 1 FROM skill_recommendation_attempts pa
                  WHERE pa.turn_id=t.id AND pa.delivered=1 AND
                  ((pa.intent_route='skill' AND (?='' OR pa.intent_skill_id=?)) OR
                   EXISTS (SELECT 1 FROM skill_recommendation_events pe WHERE pe.attempt_id=pa.id
                     AND (?='' OR pe.skill_id=?) AND pe.event_type IN ('route_selected','route_form_shown','route_choice_shown'))))""")
                args.extend([skill,skill])
                args.extend([skill,skill])
            else:
                if stage.startswith('run_'):
                    event_type=stage
                    turn_match='pe.turn_id=t.id'
                    event_filter="pa.intent_route='skill'"
                else:
                    event_type=stage if stage not in ('exposure','click','form_open') else {'exposure':'route_form_shown','click':'route_selected','form_open':'route_form_shown'}[stage]
                    turn_match='pa.turn_id=t.id'
                    event_filter="pa.intent_route='skill'"
                if stage == 'exposure':
                    route_events="pe.event_type IN ('route_form_shown','route_choice_shown')"
                elif stage == 'click':
                    route_events="pe.event_type IN ('route_selected','click')"
                else:
                    route_events='pe.event_type=?'
                conditions.append('''EXISTS (SELECT 1 FROM skill_recommendation_attempts pa
                  JOIN skill_recommendation_events pe ON pe.attempt_id=pa.id
                  WHERE '''+turn_match+''' AND pa.delivered=1 AND '''+event_filter+''' AND (?='' OR pe.skill_id=?) AND '''+route_events+''')''')
                args.extend([skill,skill])
                if stage not in ('exposure','click'): args.append(event_type)
        elif path_source:
            event_type='entry_open' if stage in ('recommendation','exposure') else stage
            if event_type == 'entry_open':
                conditions.append('''EXISTS (SELECT 1 FROM skill_entry_events ee
                  WHERE (?='' OR ee.skill_id=?) AND ee.source=? AND ee.event_type='entry_open'
                    AND EXISTS (SELECT 1 FROM skill_entry_events linked
                      WHERE linked.attribution_id=ee.attribution_id AND linked.user_id=ee.user_id
                        AND linked.skill_id=ee.skill_id AND (linked.thread_id=t.thread_id OR linked.turn_id=t.id)))''')
                args.extend([skill,skill,path_source])
            else:
                conditions.append('''EXISTS (SELECT 1 FROM skill_entry_events ee
                  WHERE (?='' OR ee.skill_id=?) AND ee.source=? AND ee.event_type=?
                    AND (ee.thread_id=t.thread_id OR ee.turn_id=t.id))''')
                args.extend([skill,skill,path_source,event_type])
    q=a.get('q','').strip()[:200]
    if q:
        conditions.append('(t.question LIKE ? OR t.messages LIKE ? OR h.title LIKE ? OR u.email LIKE ? OR u.nickname LIKE ? OR h.id=?)')
        args.extend(['%'+q+'%']*5+[q])
    return ' AND '.join(conditions) or '1=1',args


JOIN=' FROM conversation_turns t JOIN chat_threads h ON h.id=t.thread_id AND h.user_id=t.user_id JOIN users u ON u.id=t.user_id '


@bp.get('/api/admin/conversations')
@require_admin
def conversations():
    condition,args=filters(); page=max(1,int(request.args.get('page','1'))); size=20
    with _conn() as c:
        total=c.execute('SELECT COUNT(DISTINCT t.thread_id)'+JOIN+'WHERE '+condition,args).fetchone()[0]
        page=min(page,max(1,(total+size-1)//size))
        ids=[r[0] for r in c.execute('SELECT t.thread_id'+JOIN+'WHERE '+condition+' GROUP BY t.thread_id ORDER BY MAX(t.started_at) DESC,t.thread_id LIMIT ? OFFSET ?',(*args,size,(page-1)*size))]
        items=[]
        for tid in ids:
            h=dict(c.execute('''SELECT h.*,u.nickname,u.email FROM chat_threads h JOIN users u ON u.id=h.user_id WHERE h.id=?''',(tid,)).fetchone())
            turns=c.execute('SELECT id,status,kind,skill_id,started_at,coverage FROM conversation_turns WHERE thread_id=? ORDER BY started_at,id',(tid,)).fetchall()
            h['turns']=len(turns); h['failed']=sum(t['status']=='failed' for t in turns); h['cancelled']=sum(t['status']=='cancelled' for t in turns)
            h['running']=sum(t['status']=='running' for t in turns); h['updated_at']=max(t['started_at'] for t in turns)
            h['status']='running' if h['running'] else 'failed' if h['failed'] else 'cancelled' if h['cancelled'] else 'interrupted' if any(t['status']=='interrupted' for t in turns) else 'legacy' if all(t['coverage']=='legacy' for t in turns) else 'success'
            h['matched_turn_id']=c.execute('SELECT t.id'+JOIN+'WHERE t.thread_id=? AND '+condition+' ORDER BY t.started_at DESC,t.id LIMIT 1',(tid,*args)).fetchone()[0]
            h['pending']=c.execute("SELECT COUNT(*) FROM conversation_reviews v JOIN conversation_turns t ON t.id=v.turn_id WHERE t.thread_id=? AND v.status!='resolved'",(tid,)).fetchone()[0]
            items.append(h)
        totals=dict(c.execute('SELECT COUNT(DISTINCT t.thread_id) AS conversations,COUNT(DISTINCT t.user_id) AS users,COUNT(*) AS turns,SUM(t.status=\'failed\') AS failed'+JOIN+'WHERE '+condition,args).fetchone())
    return jsonify(success=True,items=items,total=total,page=page,page_size=size,totals=totals,skills=list(catalog().values()),note=NOTE)


@bp.get('/api/admin/conversations/<tid>')
@require_admin
def conversation(tid):
    cat=catalog()
    with _conn() as c:
        h=c.execute('''SELECT h.*,u.nickname,u.email,COALESCE(i.note,'') AS channel FROM chat_threads h
                     JOIN users u ON u.id=h.user_id LEFT JOIN invite_codes i ON i.code=u.invite_code WHERE h.id=?''',(tid,)).fetchone()
        if not h: return jsonify(success=False,error='会话不存在或已删除'),404
        turns=[turn_dict(r,cat) for r in c.execute('SELECT * FROM conversation_turns WHERE thread_id=? ORDER BY started_at,id',(tid,))]
        for t in turns:
            t['path_attributions']=[]
            t['path_attributions'].extend([dict(r) for r in c.execute('''SELECT a.source,e.event_type,e.skill_id,e.created_at,
                a.intent_route,a.intent_skill_id,a.scene FROM skill_recommendation_events e
                JOIN skill_recommendation_attempts a ON a.id=e.attempt_id
                WHERE e.turn_id=? AND a.user_id=? ORDER BY e.created_at,e.id''',(t['id'],h['user_id']))])
            t['path_attributions'].extend([dict(r) for r in c.execute('''SELECT source,event_type,skill_id,created_at,scene
                FROM skill_entry_events WHERE user_id=? AND skill_id IN (SELECT DISTINCT skill_id FROM skill_entry_events
                  WHERE user_id=? AND thread_id=?) AND (turn_id=? OR (thread_id=? AND event_type='chat_loaded'))
                ORDER BY created_at,id''',(h['user_id'],h['user_id'],t['thread_id'],t['id'],t['thread_id']))])
            attempt=c.execute('''SELECT id,source,eligible,scene,intent_route,intent_skill_id,attachment_count,created_at
              FROM skill_recommendation_attempts WHERE turn_id=? AND delivered=1''',(t['id'],)).fetchone()
            if attempt:
                candidates=[dict(r) for r in c.execute('''SELECT skill_id,rank,recommendation_rank,base_skill_id,is_primary,match_method,retrieval_score
                  FROM skill_recommendation_candidates WHERE attempt_id=? ORDER BY rank,skill_id''',(attempt['id'],))]
                for candidate in candidates:
                    candidate['name']=cat.get(candidate['skill_id'],{}).get('name',candidate['skill_id'])
                t['recommendation']={**dict(attempt),'candidates':candidates,
                  'events':[dict(r) for r in c.execute('''SELECT event_type,skill_id,inferred,created_at FROM skill_recommendation_events
                  WHERE attempt_id=? ORDER BY created_at,id''',(attempt['id'],))]}
            r=c.execute('SELECT * FROM conversation_reviews WHERE turn_id=?',(t['id'],)).fetchone()
            t['review']=dict(r) if r else None
            t['review_history']=[dict(r,payload=parse(r['payload'],{})) for r in c.execute('SELECT * FROM conversation_review_history WHERE turn_id=? ORDER BY id DESC',(t['id'],))]
            t['runs']=[dict(r) for r in c.execute('SELECT id,skill_id,credits,status,output_id,scene,skill_version FROM runs WHERE turn_id=? AND user_id=?',(t['id'],h['user_id']))]
        outputs=[dict(r) for r in c.execute('SELECT id,skill_id,skill_name,credits,output,created_at FROM ws_outputs WHERE thread_id=? AND user_id=? ORDER BY created_at',(tid,h['user_id']))]
        commerce.audit(c,g.admin['id'],'查看用户会话',tid,'读取消息、执行过程与成果')
    for output in outputs: enrich_identity(output,cat,historical_name=output.get('skill_name'))
    return jsonify(success=True,conversation=dict(h),turns=safe(turns),outputs=safe(outputs),skills=list(catalog().values()),note=NOTE)


@bp.put('/api/admin/conversation-turns/<turn_id>/review')
@require_admin
def review(turn_id):
    d=body(); rating=d.get('rating'); category=d.get('category',''); status=d.get('status'); note=d.get('note','')
    if rating not in ('good','needs') or status not in ('pending','following','resolved'): raise ValueError('评价或状态无效')
    if not isinstance(note,str) or len(note)>2000: raise ValueError('说明最多 2000 字')
    if category not in ('',*CATEGORIES) or (rating=='needs' and (not category or not note.strip())): raise ValueError('请填写问题类型和说明')
    with _conn() as c:
        if not c.execute('SELECT 1 FROM conversation_turns t JOIN chat_threads h ON h.id=t.thread_id WHERE t.id=?',(turn_id,)).fetchone(): return jsonify(success=False,error='轮次不存在'),404
        stamp=commerce.now()
        c.execute('INSERT OR REPLACE INTO conversation_reviews VALUES (?,?,?,?,?,?,?)',(turn_id,rating,category,status,note.strip(),g.admin['id'],stamp))
        snapshot={'rating':rating,'category':category,'status':status,'note':note.strip()}
        c.execute('INSERT INTO conversation_review_history(turn_id,actor,payload,created_at) VALUES (?,?,?,?)',(turn_id,g.admin['id'],json.dumps(snapshot,ensure_ascii=False),stamp))
        commerce.audit(c,g.admin['id'],'标注会话问题',turn_id,status+' · '+category)
    return jsonify(success=True)


@bp.get('/api/admin/users/<uid>/conversations')
@require_admin
def user_conversations(uid):
    with _conn() as c:
        u=c.execute('''SELECT u.id,u.email,u.nickname,u.created_at,COALESCE(i.note,'') AS channel,
          (SELECT MAX(created_at) FROM login_events WHERE user_id=u.id) AS last_login
          FROM users u LEFT JOIN invite_codes i ON i.code=u.invite_code WHERE u.id=?''',(uid,)).fetchone()
        if not u: return jsonify(success=False,error='用户不存在'),404
        counts=[dict(r) for r in c.execute('''SELECT h.scene,COUNT(DISTINCT h.id) AS conversations
          FROM chat_threads h JOIN conversation_turns t ON t.thread_id=h.id AND t.user_id=h.user_id
          WHERE h.user_id=? GROUP BY h.scene''',(uid,))]
        total=sum(r['conversations'] for r in counts)
    return jsonify(success=True,user=dict(u),scenes=counts,total=total)


@bp.get('/api/admin/conversation-analytics')
@require_admin
def analytics():
    condition,args=filters(); cat=catalog()
    with _conn() as c:
        turns=[turn_dict(r,cat) for r in c.execute('SELECT t.*'+JOIN+'WHERE '+condition,args)]
        pending=[dict(r) for r in c.execute('''SELECT v.turn_id,v.category,v.status,v.note,t.thread_id,h.title,u.nickname
          FROM conversation_reviews v JOIN conversation_turns t ON t.id=v.turn_id
          JOIN chat_threads h ON h.id=t.thread_id JOIN users u ON u.id=t.user_id
          WHERE v.status!='resolved' AND '''+condition+' ORDER BY v.updated_at DESC LIMIT 30',args)]
        channels={r['id']:r['channel'] for r in c.execute("SELECT u.id,COALESCE(i.note,'未标记渠道') AS channel FROM users u LEFT JOIN invite_codes i ON i.code=u.invite_code")}
    buckets={}; byday={}; byuser={}; byscene={k:set() for k in SCENES}; scene_counts={k:0 for k in SCENES}
    for t in turns:
        byday.setdefault(t['started_at'][:10],set()).add(t['thread_id'])
        byuser.setdefault(t['user_id'],set()).add(t['started_at'][:10])
        if t['skills'] and t['scene'] in byscene:
            byscene[t['scene']].add(t['user_id']); scene_counts[t['scene']]+=1
        for sid in t['skills']:
            b=buckets.setdefault(sid,{'skill_id':sid,'name':cat.get(sid,{}).get('name',sid),'users':set(),'turns':0,'success':0,'failed':0,'needs_review':0,'needs_input':0,'cancelled':0,'running':0,'interrupted':0,'legacy':0})
            state=t['status']
            if t['coverage']!='legacy' and state not in ('needs_review','needs_input'):
                outcomes=[e.get('success') for e in t['events'] if e.get('type')=='tool_done' and e.get('skill_id')==sid]
                if False in outcomes: state='failed'
                elif any(a.get('skill_id')==sid for a in t['artifacts']) or True in outcomes: state='success'
            b['users'].add(t['user_id']); b['turns']+=1; b[state if state in b else 'legacy']+=1
    items=[]
    for b in buckets.values():
        b['users']=len(b['users']); completed=b['success']+b['failed']; b['success_rate']=round(b['success']/completed*100,1) if completed else None; items.append(b)
    source=[]
    for channel in sorted({channels.get(uid,'未标记渠道') for uid in byuser}):
        tt=[t for t in turns if channels.get(t['user_id'],'未标记渠道')==channel]
        source.append({'channel':channel,'users':len({t['user_id'] for t in tt}),'skill_users':len({t['user_id'] for t in tt if t['skills']}),'conversations':len({t['thread_id'] for t in tt})})
    totals={'会话用户':len(byuser),'会话数':len({t['thread_id'] for t in turns}),'使用 Skill 用户':len({t['user_id'] for t in turns if t['skills']}),'跨日回访用户':sum(len(days)>1 for days in byuser.values())}
    funnel=[{'name':'有对话记录','value':len({t['thread_id'] for t in turns}),'filter':''},
            {'name':'本版执行失败','value':len({t['thread_id'] for t in turns if t['status']=='failed'}),'filter':'failed'},
            {'name':'本版用户取消','value':len({t['thread_id'] for t in turns if t['status']=='cancelled'}),'filter':'cancelled'}]
    return jsonify(success=True,items=items,totals=totals,scenes=[{'scene':s,'name':SCENES[s],'users':len(byscene[s]),'turns':scene_counts[s]} for s in SCENES],
                   daily=[{'day':d,'conversations':len(v)} for d,v in sorted(byday.items())],channels=source,pending=pending,funnel=funnel,note=NOTE)


@bp.get('/api/admin/user-interaction-analytics')
@require_admin
def user_interaction_analytics():
    from user_analytics import build_user_analytics
    return build_user_analytics()


@bp.get('/api/admin/user-directory')
@require_admin
def user_directory():
    query=request.args.get('q','').strip()[:120]
    try: limit=max(1,min(int(request.args.get('limit','50')),100))
    except ValueError: return jsonify(success=False,error='结果数量无效'),400
    with _conn() as c:
        if query:
            escaped=query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
            rows=c.execute('''SELECT id,email,nickname,created_at FROM users
              WHERE id LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR nickname LIKE ? ESCAPE '\\'
              ORDER BY CASE WHEN id=? OR email=? THEN 0 ELSE 1 END,created_at DESC,id LIMIT ?''',
              (f'%{escaped}%',f'%{escaped}%',f'%{escaped}%',query,query,limit)).fetchall()
        else:
            rows=c.execute('SELECT id,email,nickname,created_at FROM users ORDER BY created_at DESC,id LIMIT ?',(limit,)).fetchall()
    return jsonify(success=True,items=[dict(row) for row in rows],limit=limit)
