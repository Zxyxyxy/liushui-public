"""Authenticated management API. Uses the product database; never substitutes mock data."""
import json
import os
import uuid
from functools import wraps
from flask import Blueprint, jsonify, request, g, current_app
from db import _conn, create_invite_codes, invite_stats, list_ledger
from auth import hash_password, current_user, auth_required_response
import commerce

bp = Blueprint('management', __name__)
SCENES = {'job':'求职','abroad':'留学','exam':'期末考试','study':'学习提效'}


def init_tables():
    with _conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS administrators (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
          token_version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS user_controls (user_id TEXT PRIMARY KEY REFERENCES users(id),
          status TEXT NOT NULL, reason TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS login_events (id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
          created_at TEXT NOT NULL, user_agent TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS skill_controls (skill_id TEXT PRIMARY KEY, status TEXT NOT NULL,
          credits INTEGER NOT NULL, reason TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS scene_controls (scene TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS content_moderation (kind TEXT NOT NULL, content_id TEXT NOT NULL,
          status TEXT NOT NULL, reason TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(kind,content_id));
        CREATE TABLE IF NOT EXISTS support_tickets (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
          subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, reply TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        ''')
        if 'user_id' not in {r['name'] for r in c.execute('PRAGMA table_info(administrators)')}:
            c.execute('ALTER TABLE administrators ADD COLUMN user_id TEXT REFERENCES users(id)')
        c.execute('CREATE UNIQUE INDEX IF NOT EXISTS administrator_user ON administrators(user_id)')
        for scene in SCENES: c.execute('INSERT OR IGNORE INTO scene_controls VALUES (?,1)',(scene,))


def admin_for_user(uid):
    """Privileges are explicit user-ID grants, read fresh for every request."""
    with _conn() as c:
        row = c.execute('''SELECT a.id,a.user_id,u.email,a.role FROM administrators a
          JOIN users u ON u.id=a.user_id WHERE a.user_id=? AND a.active=1
          AND a.role IN ('owner','operator','viewer')''', (uid,)).fetchone()
    return dict(row) if row else None


def require_admin(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user: return auth_required_response()
        admin = admin_for_user(user['id'])
        if not admin: return jsonify(success=False,code='admin_required',error='当前账号没有管理员权限'),403
        g.admin = admin
        if request.method not in ('GET','HEAD','OPTIONS') and admin['role']=='viewer':
            return jsonify(success=False,error='只读管理员不能修改数据'),403
        try:
            import product_catalog
            if (request.path.startswith(('/api/admin/catalog/','/api/admin/skills')) or request.path=='/api/admin/scenes') and not request.path.endswith('/test'):
                with product_catalog.catalog_lock:
                    return fn(*args, **kwargs)
            return fn(*args, **kwargs)
        except (ValueError, TypeError) as e: return jsonify(success=False,error=str(e)),400
    return wrapped


def body():
    d=request.get_json(silent=True)
    if not isinstance(d,dict): raise ValueError('请求内容必须为对象')
    return d


def reason(d):
    r=str(d.get('reason','')).strip()
    if not r or len(r)>500: raise ValueError('请填写处理原因（1–500 字）')
    return r


def rows(c,sql,args=()): return [dict(r) for r in c.execute(sql,args)]


def controls():
    with _conn() as c:
        return {r['skill_id']:dict(r) for r in c.execute('SELECT * FROM skill_controls')}, {r['scene']:bool(r['enabled']) for r in c.execute('SELECT * FROM scene_controls')}


def skill_available(sid,scene):
    import product_catalog
    linked=product_catalog.skill_scenes(sid,scene)
    sc, scenes=controls()
    return scene in linked and scenes.get(scene,True) and sc.get(sid,{}).get('status','active')=='active'


def user_allowed(uid):
    with _conn() as c:
        row=c.execute('SELECT status FROM user_controls WHERE user_id=?',(uid,)).fetchone()
        return not row or row[0]=='active'


def record_login(uid):
    with _conn() as c:
        c.execute('INSERT INTO login_events VALUES (?,?,?,?)',(str(uuid.uuid4()),uid,commerce.now(),request.headers.get('User-Agent','')[:250]))


def bootstrap(email,password,user_id=None):
    if not user_id and (len(password)<12 or len(password)>128 or '@' not in email):
        raise ValueError('管理员邮箱无效，或密码不足 12 位')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM administrators').fetchone(): raise ValueError('已有管理员，请使用管理端创建其他账号')
        if user_id:
            u=c.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
            if not u: raise ValueError('指定的用户不存在')
            email=u['email']
        else:
            email=email.strip().lower()
            if c.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone():
                raise ValueError('邮箱已有用户；请显式使用 --user-id 授予该账号权限，不会自动合并身份')
            user_id=str(uuid.uuid4())
            c.execute('INSERT INTO users VALUES (?,?,?,?,?,?)',
                      (user_id,email,hash_password(password),'本机管理员','',commerce.now()))
        aid=str(uuid.uuid4())
        c.execute('INSERT INTO administrators (id,email,password_hash,role,active,token_version,created_at,user_id) VALUES (?,?,?, ?,1,1,?,?)',
                  (aid,email,'','owner',commerce.now(),user_id))
        commerce.audit(c,aid,'初始化管理员',aid,'本机初始化')


def migrate_legacy_admins():
    """Explicit, atomic migration; matching emails never silently gain privileges."""
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        pending=rows(c,'SELECT * FROM administrators WHERE user_id IS NULL')
        for a in pending:
            if c.execute('SELECT 1 FROM users WHERE email=?',(a['email'],)).fetchone():
                raise ValueError('旧管理员邮箱与用户账号冲突，请核对身份后显式绑定用户 ID；本次迁移已回滚')
            uid=str(uuid.uuid4())
            c.execute('INSERT INTO users VALUES (?,?,?,?,?,?)',
                      (uid,a['email'],a['password_hash'],'管理员','',a['created_at']))
            c.execute('UPDATE administrators SET user_id=?,password_hash=?,token_version=token_version+1 WHERE id=?',
                      (uid,'',a['id']))
            commerce.audit(c,a['id'],'迁移统一账号',uid,'保留旧账号凭据；未按邮箱合并用户')
    return len(pending)


def link_legacy_admin(aid, uid):
    """Local recovery only: bind two explicitly identified records, keep user's password."""
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        a=c.execute('SELECT * FROM administrators WHERE id=? AND user_id IS NULL',(aid,)).fetchone()
        u=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not a or not u: raise ValueError('未迁移的管理员或用户不存在')
        if c.execute('SELECT 1 FROM administrators WHERE user_id=?',(uid,)).fetchone():
            raise ValueError('该用户已有管理权限记录')
        c.execute('UPDATE administrators SET user_id=?,password_hash=?,token_version=token_version+1 WHERE id=?',(uid,'',aid))
        commerce.audit(c,aid,'绑定统一账号',uid,'本机显式指定两个 ID；保留用户原密码')


@bp.route('/api/admin/login',methods=['POST'])
def login():
    return jsonify(success=False,code='unified_login',error='请在用户端使用统一账号登录，再进入管理中心'),410


@bp.route('/api/admin/me')
@require_admin
def me(): return jsonify(success=True,admin={k:g.admin[k] for k in ('id','email','role')})


@bp.route('/api/admin/users')
@require_admin
def users():
    with _conn() as c:
        result=rows(c,"SELECT u.id,u.email,u.nickname,u.created_at,u.invite_code,COALESCE(i.note,'') AS channel,COALESCE(x.status,'active') AS status,(SELECT MAX(created_at) FROM login_events WHERE user_id=u.id) AS last_login,(SELECT COUNT(*) FROM runs WHERE user_id=u.id) AS runs FROM users u LEFT JOIN invite_codes i ON i.code=u.invite_code LEFT JOIN user_controls x ON x.user_id=u.id ORDER BY u.created_at DESC")
        activity=rows(c,"SELECT DISTINCT r.user_id,COALESCE(NULLIF(r.scene,''),NULLIF(t.scene,''),'') AS scene FROM runs r LEFT JOIN chat_threads t ON t.id=r.thread_id")
        conversations=rows(c,'SELECT user_id,scene,COUNT(*) AS total FROM chat_threads GROUP BY user_id,scene')
    for u in result:
        u['scenes']=sorted({r['scene'] for r in activity if r['user_id']==u['id'] and r['scene']}
                          | {r['scene'] for r in conversations if r['user_id']==u['id'] and r['scene']})
        u['conversations']=sum(r['total'] for r in conversations if r['user_id']==u['id'])
        u['balance']=commerce.balance(u['id'])
    return jsonify(success=True,items=result)


@bp.route('/api/admin/users/<uid>',methods=['GET','PATCH'])
@require_admin
def user_detail(uid):
    with _conn() as c:
        if not c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone(): return jsonify(success=False,error='用户不存在'),404
        if request.method=='PATCH':
            d=body(); why=reason(d); status=d.get('status')
            if status not in ('active','restricted'): raise ValueError('状态无效')
            if status=='restricted' and c.execute("SELECT 1 FROM administrators WHERE user_id=? AND role='owner'",(uid,)).fetchone():
                raise ValueError('不能限制所有者账号')
            c.execute('INSERT OR REPLACE INTO user_controls VALUES (?,?,?,?)',(uid,status,why,commerce.now()))
            commerce.audit(c,g.admin['id'],'修改用户状态',uid,status+'：'+why)
        activity=rows(c,'SELECT id,skill_id,credits,status,created_at FROM runs WHERE user_id=? ORDER BY created_at DESC LIMIT 100',(uid,))
        logins=rows(c,'SELECT * FROM login_events WHERE user_id=? ORDER BY created_at DESC LIMIT 50',(uid,))
    return jsonify(success=True,runs=activity,logins=logins,ledger=list_ledger(uid,100),wallet=commerce.wallet(uid))


@bp.route('/api/admin/invites',methods=['GET','POST'])
@require_admin
def invites():
    if request.method=='POST':
        d=body(); count=d.get('count'); uses=d.get('max_uses')
        if type(count) is not int or not 1<=count<=100 or type(uses) is not int or not 1<=uses<=10000: raise ValueError('数量 1–100，每码使用次数 1–10000')
        note=reason(d); codes=create_invite_codes(count,uses,note)
        with _conn() as c: commerce.audit(c,g.admin['id'],'创建邀请码',','.join(codes),note)
    return jsonify(success=True,items=invite_stats())


@bp.route('/api/feedback',methods=['GET','POST'])
def feedback():
    user=current_user()
    if not user: return auth_required_response()
    with _conn() as c:
        if request.method=='POST':
            d=request.get_json(silent=True) or {}; subject=str(d.get('subject','')).strip(); content=str(d.get('body','')).strip()
            if not 1<=len(subject)<=100 or not 1<=len(content)<=2000: return jsonify(success=False,error='请填写标题（最多100字）及反馈（最多2000字）'),400
            t=commerce.now(); c.execute('INSERT INTO support_tickets VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),user['id'],subject,content,'open','',t,t))
        result=rows(c,'SELECT * FROM support_tickets WHERE user_id=? ORDER BY created_at DESC',(user['id'],))
    return jsonify(success=True,items=result)


@bp.route('/api/admin/tickets',methods=['GET'])
@require_admin
def tickets():
    with _conn() as c: result=rows(c,'SELECT t.*,u.email FROM support_tickets t JOIN users u ON u.id=t.user_id ORDER BY t.created_at DESC')
    return jsonify(success=True,items=result)


@bp.route('/api/admin/tickets/<tid>',methods=['PATCH'])
@require_admin
def reply_ticket(tid):
    d=body(); reply=str(d.get('reply','')).strip(); status=d.get('status')
    if not 1<=len(reply)<=2000 or status not in ('open','closed'): raise ValueError('请填写回复和有效状态')
    with _conn() as c:
        cur=c.execute('UPDATE support_tickets SET reply=?,status=?,updated_at=? WHERE id=?',(reply,status,commerce.now(),tid))
        if not cur.rowcount: return jsonify(success=False,error='工单不存在'),404
        commerce.audit(c,g.admin['id'],'回复工单',tid,status)
    return jsonify(success=True)


@bp.route('/api/admin/skills',methods=['GET'])
@require_admin
def skills():
    import product_catalog
    sc,scene_controls=controls()
    items=[]
    for sid,row in product_catalog.skill_rows().items():
        if not row['published']: continue
        s=json.loads(row['published']); x=sc.get(sid,{})
        items.append({'id':sid,'name':s['name'],'scene':s['scene'],'scenes':s['scenes'],
                      'promise':s['promise'],'credits':s['credits'],'status':row['status'],
                      'scene_enabled':any(scene_controls.get(scene,True) for scene in s['scenes']),
                      'reason':x.get('reason','')})
    return jsonify(success=True,items=items)


@bp.route('/api/admin/skills/<sid>',methods=['PATCH'])
@require_admin
def edit_skill(sid):
    import product_catalog
    if sid not in product_catalog.skill_rows(): return jsonify(success=False,error='Skill 不存在'),404
    d=body(); why=reason(d); status=d.get('status'); credits=d.get('credits')
    if status not in ('active','pending','inactive','rejected') or type(credits) is not int or not 0<=credits<=10000: raise ValueError('状态或积分价格无效')
    product_catalog.update_legacy_control(sid,status,credits,g.admin['id'],why)
    current_app.extensions['product_runtime'].refresh_product_catalog()
    return jsonify(success=True)


@bp.route('/api/admin/scenes',methods=['GET','PATCH'])
@require_admin
def scenes():
    with _conn() as c:
        if request.method=='PATCH':
            d=body(); why=reason(d)
            if d.get('scene') not in SCENES or type(d.get('enabled')) is not bool: raise ValueError('场景配置无效')
            c.execute('UPDATE scene_controls SET enabled=? WHERE scene=?',(int(d['enabled']),d['scene']))
            commerce.audit(c,g.admin['id'],'配置场景',d['scene'],why)
        result=rows(c,'SELECT * FROM scene_controls')
    return jsonify(success=True,items=[dict(r,name=SCENES[r['scene']]) for r in result])


@bp.route('/api/admin/catalog/scenes',methods=['GET'])
@require_admin
def catalog_scenes():
    import product_catalog
    srv=current_app.extensions['product_runtime']
    items=product_catalog.scenes(False)
    for item in items:
        order=product_catalog.scene_skill_order(item['id'])
        item['skills']=sorted([{'id':s.id,'name':s.name,'status':'active'} for s in srv.skills_dict.values()
                        if item['id'] in product_catalog.skill_scenes(s.id,s.scene)],
                        key=lambda x:order.index(x['id']) if x['id'] in order else 1000+getattr(srv.skills_dict[x['id']],'sort',50))
    return jsonify(success=True,items=items)


@bp.route('/api/admin/catalog/scenes/<sid>/draft',methods=['PUT'])
@require_admin
def catalog_scene_draft(sid):
    import product_catalog
    out=product_catalog.save_scene(sid,body(),g.admin['id'])
    return jsonify(success=True,item=out)


@bp.route('/api/admin/catalog/scenes/<sid>/publish',methods=['POST'])
@require_admin
def catalog_scene_publish(sid):
    import product_catalog
    d=body()
    version=product_catalog.publish_scene(sid,g.admin['id'],str(d.get('reason') or '发布场景展示配置')[:500],d.get('revision'))
    return jsonify(success=True,version=version)


@bp.route('/api/admin/catalog/scenes/<sid>/skills',methods=['PUT'])
@require_admin
def catalog_scene_skills(sid):
    import product_catalog
    srv=current_app.extensions['product_runtime']
    d=body()
    revision=product_catalog.set_scene_links(sid,d.get('skill_ids'),
                                    {key:srv.catalog_skill(key) for key in srv._catalog_base_skills},g.admin['id'],d.get('revision'))
    srv.refresh_product_catalog()
    return jsonify(success=True,revision=revision)


@bp.route('/api/admin/catalog/skills',methods=['GET'])
@require_admin
def catalog_skills():
    import product_catalog
    srv=current_app.extensions['product_runtime']
    rows=product_catalog.skill_rows()
    result=[]
    for sid in dict.fromkeys([*srv._catalog_base_skills,*rows]):
        row=rows.get(sid)
        base=srv.catalog_skill(sid)
        published=json.loads(row['published']) if row and row['published'] else base
        draft=json.loads(row['draft']) if row and row['draft'] else None
        status=row['status'] if row else controls()[0].get(sid,{}).get('status','active')
        result.append({'id':sid,'code_managed':sid in product_catalog.CODE_MANAGED_SKILLS,'skill_code':row['skill_code'] if row else '', 'published':published,'draft':draft,'status':status,
                       'version':row['version'] if row else 0,'revision':row['revision'] if row else 0,
                       'review':row['review'] if row else 'published','tested':bool(row and row['tested_hash']),
                       'updated_at':row['updated_at'] if row else ''})
    return jsonify(success=True,items=result)


@bp.route('/api/admin/catalog/skills/draft',methods=['POST'])
@require_admin
def catalog_skill_draft():
    import product_catalog
    srv=current_app.extensions['product_runtime']
    d=body()
    out=product_catalog.save_skill(d,g.admin['id'],srv.catalog_skill(d.get('id')))
    return jsonify(success=True,item=out)


@bp.route('/api/admin/catalog/skills/preview',methods=['POST'])
@require_admin
def catalog_skill_preview():
    from skill_documents import parse_document
    import product_catalog
    d=body()
    parsed,warnings,format_name=parse_document(d)
    row=product_catalog.skill_rows().get(parsed['id'])
    parsed.update(revision=row['revision'] if row else 0, version=row['version'] if row else 0,
                  skill_code=row['skill_code'] if row else '')
    return jsonify(success=True,item=parsed,warnings=warnings,format=format_name,existing=bool(row))


@bp.route('/api/admin/catalog/skills/import',methods=['POST'])
@require_admin
def catalog_skill_import():
    import product_catalog
    from skill_documents import parse_document
    d=body()
    parsed,warnings,format_name=parse_document(d)
    parsed.update({k:d[k] for k in ('revision','version') if d.get(k) is not None})
    srv=current_app.extensions['product_runtime']
    out=product_catalog.save_skill(parsed,g.admin['id'],srv.catalog_skill(parsed.get('id')))
    return jsonify(success=True,item=out,warnings=warnings,format=format_name)


@bp.route('/api/admin/catalog/skills/<sid>/test',methods=['POST'])
@require_admin
def catalog_skill_test(sid):
    import product_catalog
    srv=current_app.extensions['product_runtime']
    row=product_catalog.skill_rows().get(sid)
    if not row or not row['draft']: raise ValueError('请先保存草稿')
    if not srv.skill_executor: return jsonify(success=False,error='模型尚未配置，无法试运行'),503
    d=product_catalog.validate_skill(json.loads(row['draft']))
    values=body().get('input')
    if not isinstance(values,dict): raise ValueError('请提供试运行输入')
    missing=[f['key'] for f in d['fields'] if f.get('required') and not str(values.get(f['key']) or '').strip()]
    if missing: raise ValueError('缺少试运行字段：'+','.join(missing))
    if any(k not in {f['key'] for f in d['fields']} for k in values): raise ValueError('包含未定义输入字段')
    # Execute the draft template in isolation; published runtime remains untouched.
    import copy
    preview=copy.copy(srv.skill_executor)
    preview.skill_prompts={**srv.skill_executor.skill_prompts,sid:d['prompt']}
    import hashlib, time
    started=time.monotonic()
    test_values={k:str(values.get(k) or '') for k in (f['key'] for f in d['fields'])}
    if sid in ('resume-fix','jd-match','jd-decode'):
        from graph import agent as agent_graph
        with product_catalog.catalog_lock:
            state=agent_graph.snapshot()
            state['_skills'][sid]=copy.deepcopy(srv.skills_dict.get(sid) or srv._catalog_base_skills[sid])
            state['_executor']=preview
        with agent_graph.use_snapshot(state):
            result=agent_graph.run_skill(sid,test_values)
    else:
        preview._catalog_validated=True
        result=preview.execute(sid,test_values)
    if (getattr(result, 'extra', None) or {}).get('status') in ('needs_review', 'needs_input'):
        result.success = False
        result.error = 'Skill 仍需补充输入或复核，未通过试运行发布门禁'
    product_catalog.mark_tested(sid,g.admin['id'],hashlib.sha256(row['draft'].encode()).hexdigest(),result,int((time.monotonic()-started)*1000))
    if not result.success: return jsonify(success=False,error=result.error or '试运行失败'),422
    if result.truncated: return jsonify(success=False,error='试运行结果被模型截断，请调整提示词后重试'),422
    return jsonify(success=True,output=result.output[:30000],truncated=result.truncated)


@bp.route('/api/admin/catalog/skills/<sid>/publish',methods=['POST'])
@require_admin
def catalog_skill_publish(sid):
    import product_catalog
    srv=current_app.extensions['product_runtime']
    d=body()
    version=product_catalog.publish_skill(sid,g.admin['id'],str(d.get('reason') or '发布 Skill')[:500],d.get('revision'))
    srv.refresh_product_catalog()
    return jsonify(success=True,version=version)


@bp.route('/api/admin/catalog/skills/<sid>/submit',methods=['POST'])
@require_admin
def catalog_skill_submit(sid):
    import product_catalog
    revision=product_catalog.submit_skill(sid,g.admin['id'],body().get('revision'))
    return jsonify(success=True,revision=revision)


@bp.route('/api/admin/catalog/skills/<sid>/reject',methods=['POST'])
@require_admin
def catalog_skill_reject(sid):
    import product_catalog
    d=body(); revision=product_catalog.reject_skill(sid,g.admin['id'],str(d.get('reason') or ''),d.get('revision'))
    return jsonify(success=True,revision=revision)


@bp.route('/api/admin/catalog/<kind>/<sid>/history',methods=['GET'])
@require_admin
def catalog_history(kind,sid):
    import product_catalog
    return jsonify(success=True,items=product_catalog.history('scene' if kind=='scenes' else 'skill' if kind=='skills' else kind,sid))


@bp.route('/api/admin/catalog/<kind>/<sid>/rollback',methods=['POST'])
@require_admin
def catalog_rollback(kind,sid):
    import product_catalog
    d=body(); mapped='scene' if kind=='scenes' else 'skill' if kind=='skills' else kind
    version=product_catalog.rollback(mapped,sid,d.get('version'),g.admin['id'],str(d.get('reason') or '恢复历史版本')[:500])
    if mapped=='skill': current_app.extensions['product_runtime'].refresh_product_catalog()
    return jsonify(success=True,version=version)


@bp.route('/api/admin/catalog/skills/<sid>/status',methods=['PATCH'])
@require_admin
def catalog_skill_status(sid):
    import product_catalog
    srv=current_app.extensions['product_runtime']
    d=body()
    product_catalog.change_status(sid,d.get('status'),g.admin['id'],str(d.get('reason') or '')[:500])
    srv.refresh_product_catalog()
    return jsonify(success=True)


@bp.route('/api/admin/content',methods=['GET'])
@require_admin
def content():
    with _conn() as c:
        result=rows(c,"SELECT 'post' AS kind,id,title,body AS text,author AS nickname,is_seed,created_at FROM posts UNION ALL SELECT 'comment',m.id,'社区评论',m.text,m.author,p.is_seed,m.created_at FROM post_comments m JOIN posts p ON p.id=m.post_id UNION ALL SELECT 'review',id,'Skill 评价',text,nickname,0,created_at FROM reviews ORDER BY created_at DESC")
        states={(r['kind'],r['content_id']):dict(r) for r in c.execute('SELECT * FROM content_moderation')}
    for r in result:
        r.update({k:v for k,v in states.get((r['kind'],r['id']),{'status':'visible','reason':''}).items() if k in ('status','reason')})
    return jsonify(success=True,items=result)


@bp.route('/api/admin/content/<kind>/<cid>',methods=['PATCH'])
@require_admin
def moderate(kind,cid):
    table={'post':'posts','comment':'post_comments','review':'reviews'}.get(kind)
    if not table: raise ValueError('内容类型无效')
    d=body(); why=reason(d); status=d.get('status')
    if status not in ('visible','hidden'): raise ValueError('内容状态无效')
    with _conn() as c:
        if not c.execute(f'SELECT 1 FROM {table} WHERE id=?',(cid,)).fetchone(): return jsonify(success=False,error='内容不存在'),404
        c.execute('INSERT OR REPLACE INTO content_moderation VALUES (?,?,?,?,?)',(kind,cid,status,why,commerce.now()))
        commerce.audit(c,g.admin['id'],'内容审核',kind+':'+cid,status+'：'+why)
    return jsonify(success=True)


@bp.route('/api/admin/packages',methods=['GET','POST'])
@require_admin
def packages():
    if request.method=='POST': return jsonify(success=True,item=commerce.save_package(body(),g.admin['id']))
    with _conn() as c: result=[commerce.package_dict(r) for r in c.execute('SELECT * FROM packages ORDER BY updated_at DESC')]
    return jsonify(success=True,items=result,payment_enabled=False)


@bp.route('/api/admin/packages/<pid>',methods=['PATCH'])
@require_admin
def package(pid): return jsonify(success=True,item=commerce.save_package(body(),g.admin['id'],pid))


@bp.route('/api/admin/credits',methods=['GET','POST'])
@require_admin
def credits():
    if request.method=='POST': return jsonify(success=True,items=commerce.issue_batch(body(),g.admin['id']))
    with _conn() as c:
        result=rows(c,'SELECT l.*,u.email FROM ledger l JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 500')
        batches=rows(c,'SELECT * FROM credit_batches ORDER BY created_at DESC LIMIT 50')
    return jsonify(success=True,items=result,batches=batches,rules=commerce.rules())


@bp.route('/api/admin/credit-rules',methods=['PATCH'])
@require_admin
def credit_rules():
    d=body()
    if any(type(d.get(k)) is not int or not 0<=d[k]<=100000 for k in ('signup','post')): raise ValueError('奖励为 0–100000 整数积分')
    value={'signup':d['signup'],'post':d['post'],'dailyCap':d['post']}
    with _conn() as c:
        c.execute("UPDATE business_settings SET value=? WHERE key='credit_rules'",(json.dumps(value),))
        commerce.audit(c,g.admin['id'],'修改积分规则','credit_rules',json.dumps(value))
    return jsonify(success=True,rules=value)


@bp.route('/api/admin/orders')
@require_admin
def orders():
    with _conn() as c: result=rows(c,'SELECT o.*,u.email FROM commerce_orders o JOIN users u ON u.id=o.user_id ORDER BY o.created_at DESC')
    for r in result: r['snapshot']=json.loads(r['snapshot'])
    return jsonify(success=True,items=result,payment_enabled=False)


@bp.route('/api/admin/audit')
@require_admin
def audit():
    with _conn() as c: result=rows(c,'SELECT a.*,COALESCE(m.email,a.actor) AS actor_name FROM admin_audit a LEFT JOIN administrators m ON m.id=a.actor ORDER BY a.created_at DESC LIMIT 500')
    return jsonify(success=True,items=result)


@bp.route('/api/admin/administrators',methods=['GET','POST'])
@require_admin
def administrators():
    if g.admin['role']!='owner': return jsonify(success=False,error='仅所有者可管理管理员'),403
    with _conn() as c:
        if request.method=='POST':
            d=body(); uid=d.get('user_id'); role=d.get('role')
            if not isinstance(uid,str) or role not in ('operator','viewer'): raise ValueError('请选择已注册用户及有效角色')
            c.execute('BEGIN IMMEDIATE')
            u=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
            if not u: raise ValueError('用户不存在，请先通过用户端注册')
            if c.execute('SELECT 1 FROM administrators WHERE user_id=? OR email=?',(uid,u['email'])).fetchone(): raise ValueError('该用户已存在授权记录，请编辑原记录')
            aid=str(uuid.uuid4())
            c.execute('INSERT INTO administrators (id,email,password_hash,role,active,token_version,created_at,user_id) VALUES (?,?,?, ?,1,1,?,?)',
                      (aid,u['email'],'',role,commerce.now(),uid))
            commerce.audit(c,g.admin['id'],'授予管理员权限',uid,role)
        result=rows(c,'SELECT a.id,a.user_id,COALESCE(u.email,a.email) AS email,a.role,a.active,a.created_at FROM administrators a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.created_at')
    return jsonify(success=True,items=result)


@bp.route('/api/admin/administrators/<aid>',methods=['PATCH'])
@require_admin
def administrator(aid):
    if g.admin['role']!='owner': return jsonify(success=False,error='仅所有者可管理管理员'),403
    d=body()
    if aid==g.admin['id'] or type(d.get('active')) is not bool: raise ValueError('不能修改当前所有者；请提供有效状态')
    with _conn() as c:
        a=c.execute('SELECT * FROM administrators WHERE id=?',(aid,)).fetchone()
        if not a or a['role']=='owner' or not a['user_id']: raise ValueError('管理员不存在、未迁移或为所有者')
        role=d.get('role',a['role'])
        if role not in ('operator','viewer'): raise ValueError('角色无效')
        c.execute('UPDATE administrators SET active=?,role=?,token_version=token_version+1 WHERE id=?',(int(d['active']),role,aid))
        commerce.audit(c,g.admin['id'],'调整管理员权限',aid,role+' · '+str(d['active']))
    return jsonify(success=True)


@bp.route('/api/admin/model-status')
@require_admin
def model_status():
    # Only configuration presence is returned. Secrets never leave the server.
    items=[{'provider':name,'configured':bool(os.getenv(key)),'model':os.getenv(model,'使用执行器默认值')} for name,key,model in [('百炼','DASHSCOPE_API_KEY','BAILIAN_MODEL'),('DeepSeek','DEEPSEEK_API_KEY','DEEPSEEK_MODEL'),('OpenAI 兼容 / Kimi','OPENAI_API_KEY','OPENAI_MODEL')]]
    import model_settings
    pending=model_settings.read()
    return jsonify(success=True,items=items,cost_available=False,pending={k:pending[k] for k in ('provider','model','base_url') if k in pending},note='显示当前进程使用的配置。新配置保存到本机私有文件，重启后端后生效；当前没有模型成本埋点。')


@bp.route('/api/admin/analytics/<kind>')
@require_admin
def analytics(kind):
    from skill_retrieval import load_skills_from_frontend_data
    catalog=current_app.extensions['product_runtime'].skills_dict
    with _conn() as c:
        if kind=='users':
            result=rows(c,"SELECT substr(created_at,1,10) AS day,COUNT(*) AS registrations FROM users GROUP BY day ORDER BY day DESC")
            totals={'自然用户':c.execute('SELECT COUNT(*) FROM users').fetchone()[0], '成功使用过 Skill 的用户':c.execute("SELECT COUNT(DISTINCT user_id) FROM runs WHERE status='success' AND user_id IN (SELECT id FROM users)").fetchone()[0], '登录用户':c.execute('SELECT COUNT(DISTINCT user_id) FROM login_events').fetchone()[0]}
        elif kind=='skills':
            result=rows(c,"SELECT skill_id,COUNT(*) AS runs,COUNT(DISTINCT user_id) AS users FROM runs WHERE status='success' AND user_id IN (SELECT id FROM users) GROUP BY skill_id")
            scene_users={s:set() for s in SCENES}; scene_runs={s:0 for s in SCENES}
            actual_scenes={}
            for r in c.execute("SELECT r.skill_id,r.user_id,COALESCE(NULLIF(r.scene,''),NULLIF(t.scene,''),'') AS scene FROM runs r LEFT JOIN chat_threads t ON t.id=r.thread_id WHERE r.status='success' AND r.user_id IN (SELECT id FROM users)"):
                actual_scenes.setdefault(r['skill_id'],set()).add(r['scene'] or '未归类')
                if r['scene'] in SCENES:
                    scene=r['scene']; scene_users[scene].add(r['user_id']); scene_runs[scene]+=1
            for r in result:
                s=catalog.get(r['skill_id']); r['name']=s.name if s else r['skill_id']; r['scene']=sorted(actual_scenes.get(r['skill_id'],set()))
            return jsonify(success=True,items=result,scenes=[{'scene':s,'name':SCENES[s],'users':len(scene_users[s]),'runs':scene_runs[s]} for s in SCENES],note='场景按实际使用记录归属，同一用户在各场景分别去重；无法确认的历史场景保留未归类。下方会话分析展示本版起的失败、取消和待跟进问题。')
        elif kind=='community':
            result=rows(c,"SELECT scene,COUNT(*) AS posts,COUNT(DISTINCT user_id) AS authors,SUM(views) AS views FROM posts WHERE is_seed=0 AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden') GROUP BY scene")
            totals={'真实用户帖子':c.execute("SELECT COUNT(*) FROM posts WHERE is_seed=0 AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')").fetchone()[0],'发帖自然用户':c.execute("SELECT COUNT(DISTINCT user_id) FROM posts WHERE is_seed=0 AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')").fetchone()[0],'真实评论':c.execute("SELECT COUNT(*) FROM post_comments WHERE user_id IS NOT NULL AND post_id IN (SELECT id FROM posts WHERE is_seed=0 AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')) AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='comment' AND status='hidden')").fetchone()[0]}
        elif kind=='creators': return jsonify(success=True,items=[],totals={},note='创作者入驻、投稿、结算尚未开发；暂不计算指标。',available=False)
        else: return jsonify(success=False,error='分析类型不存在'),404
    return jsonify(success=True,items=result,totals=totals,note='真实数据库统计；登录事件自本版本起记录，社区排除官方示例。')


@bp.get('/api/admin/skill-recommendation-analytics')
@require_admin
def skill_recommendation_analytics():
    days=request.args.get('days','30')
    if days not in ('7','30','90','all'):
        return jsonify(success=False,error='时间范围无效'),400
    scene=request.args.get('scene','')
    if scene and scene not in SCENES:
        return jsonify(success=False,error='场景无效'),400
    route=request.args.get('route','')
    if route and route not in ('skill','search','chat','unknown'):
        return jsonify(success=False,error='意图路由无效'),400
    skill_filter=request.args.get('skill','')
    catalog=current_app.extensions['product_runtime'].skills_dict
    if skill_filter and skill_filter not in catalog:
        return jsonify(success=False,error='Skill 无效'),400
    import skill_recommendations
    data=skill_recommendations.analytics(days,scene,route,skill_filter)
    for section in ('by_skill','by_route_skill'):
        for row in data.get(section,[]):
            skill_item=catalog.get(row['skill_id'])
            row['name']=skill_item.name if skill_item else row['skill_id']
    for row in data.get('by_scene',[]):
        row['name']=SCENES.get(row['scene'],row['scene'])
    data['skill_options']=[{'id':sid,'name':item.name} for sid,item in sorted(catalog.items(),key=lambda x:x[1].name)]
    data['filters']={'days':days,'scene':scene,'route':route,'skill':skill_filter}
    data['note'] += ' 纯文本/上传材料只比较轮次数和推荐率；不会复制正文、文件名或材料内容。'
    return jsonify(success=True,**data)


@bp.get('/api/admin/skill-path-analytics')
@require_admin
def skill_path_analytics():
    days=request.args.get('days','30')
    if days not in ('7','30','90','all'):
        return jsonify(success=False,error='时间范围无效'),400
    scene=request.args.get('scene','')
    if scene and scene not in SCENES:
        return jsonify(success=False,error='场景无效'),400
    skill_filter=request.args.get('skill','')
    catalog=current_app.extensions['product_runtime'].skills_dict
    if skill_filter and skill_filter not in catalog:
        return jsonify(success=False,error='Skill 无效'),400
    import skill_recommendations
    data=skill_recommendations.skill_path_analytics(days,scene,skill_filter)
    for row in data.get('skills',[]):
        item=catalog.get(row['skill_id'])
        row['name']=item.name if item else row['skill_id']
    for row in data.get('paths',[]):
        row['scene_name']=SCENES.get(scene,'全部场景')
    data['skill_options']=[{'id':sid,'name':item.name,'scene':getattr(item,'scene',''),
                            'scenes':getattr(item,'scenes',[getattr(item,'scene','')])}
                           for sid,item in sorted(catalog.items(),key=lambda x:x[1].name)]
    data['filters']={'days':days,'scene':scene,'skill':skill_filter}
    return jsonify(success=True,**data)


@bp.route('/api/admin/model-settings',methods=['PUT'])
@require_admin
def model_settings_update():
    if g.admin['role']!='owner': return jsonify(success=False,error='仅所有者可以配置模型密钥'),403
    import model_settings
    result=model_settings.save(body())
    with _conn() as c: commerce.audit(c,g.admin['id'],'保存模型配置',result['provider'],result['model']+' · 待重启生效')
    return jsonify(success=True,**result)
