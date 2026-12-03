"""Published product catalog and reviewable drafts for the four fixed workspaces."""
import json
import re
import string
import hashlib
import threading
from functools import wraps
from db import _conn
import commerce

SCENE_IDS = ('job', 'abroad', 'exam', 'study')
CODE_MANAGED_SKILLS = frozenset(('resume-fix', 'jd-match', 'jd-decode', 'interview-q', 'interview-review'))
catalog_lock = threading.RLock()


def synchronized(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        with catalog_lock:
            return fn(*args, **kwargs)
    return wrapped


def seed_skills(defaults):
    """Migrate code-backed definitions once, preserving existing operating controls."""
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        for sid, base in defaults.items():
            if c.execute('SELECT 1 FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone():
                continue
            config=validate_skill(base)
            control=c.execute('SELECT status,credits FROM skill_controls WHERE skill_id=?',(sid,)).fetchone()
            if control: config['credits']=control['credits']
            _ensure_number(c,sid)
            payload=json.dumps(config,ensure_ascii=False)
            c.execute("INSERT INTO catalog_skills(skill_id,published,status,version,review,updated_at) VALUES (?,?,?,1,'published',?)",
                      (sid,payload,control['status'] if control else 'active',commerce.now()))
            _history(c,'skill',sid,1,payload)

SCENE_DEFAULTS = {
    'job': {'name':'求职实习','short':'求职','tagline':'简历、JD 匹配、面试模拟，一路陪到 offer','icon':'💼','greeting':'这里只聊求职。左边的投递、简历版本和 JD 都会带进对话，用工具时不用再贴一遍。','samples':['帮我看看简历和字节产品岗的 JD 匹配度','下周快手一面，帮我准备高频问题','我该怎么写一段没有实习的项目经历','我现在的投递进展怎么样'],'placeholder':'说说求职上想做的事…','sort':1},
    'abroad': {'name':'留学申请','short':'留学','tagline':'选校、文书、时间线，把申请季理顺','icon':'🌏','greeting':'这里只聊留学申请。左边每所学校的项目要求和文书版本都会带进对话。','samples':['GPA 3.4 想申英国商业分析，能上什么学校','帮我改一下 PS 的开头','这几所学校冲刺、主申、保底怎么分','推荐信该找谁、怎么开口'],'placeholder':'说说申请上想做的事…','sort':2},
    'exam': {'name':'期末考试','short':'考试','tagline':'复习计划、错题、模拟卷，按考试日期倒排','icon':'🎯','greeting':'这里只聊期末复习。把要考的科目和考试时间记在左边，计划会按考试日期倒排。','samples':['离高数期末还有 5 周，帮我排个复习计划','把这章的重点整理成一页笔记','给我出 10 道线代特征值的练习题','模拟卷只考了 62，怎么补'],'placeholder':'说说复习上想做的事…','sort':3},
    'study': {'name':'学习提效','short':'提效','tagline':'PPT、汇报、笔记、润色，把作业时间还给你','icon':'📚','greeting':'这里只聊作业和汇报。这周要交的东西记在左边，生成的稿子也会留在这里。','samples':['帮我把这份报告搭个结构','12 页的小组汇报 PPT 怎么分工','帮我润色这段课程论文','把这篇文献总结成 300 字'],'placeholder':'说说作业上想做的事…','sort':4},
}


def init_tables():
    with _conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS catalog_skill_numbers (
          number INTEGER PRIMARY KEY AUTOINCREMENT, skill_id TEXT NOT NULL UNIQUE);
        CREATE TABLE IF NOT EXISTS catalog_scenes (
          scene TEXT PRIMARY KEY, published TEXT NOT NULL, draft TEXT, version INTEGER NOT NULL DEFAULT 1,
          updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS catalog_skills (
          skill_id TEXT PRIMARY KEY, published TEXT, draft TEXT, status TEXT NOT NULL DEFAULT 'draft',
          version INTEGER NOT NULL DEFAULT 0, tested_hash TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS catalog_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, target TEXT NOT NULL,
          action TEXT NOT NULL, version INTEGER NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL,
          created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS catalog_scene_links (
          scene TEXT NOT NULL, skill_id TEXT NOT NULL, rank INTEGER NOT NULL,
          PRIMARY KEY(scene,skill_id));
        CREATE TABLE IF NOT EXISTS catalog_history (
          kind TEXT NOT NULL, target TEXT NOT NULL, version INTEGER NOT NULL,
          payload TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(kind,target,version));
        CREATE TABLE IF NOT EXISTS catalog_tests (
          id INTEGER PRIMARY KEY AUTOINCREMENT, skill_id TEXT NOT NULL, draft_hash TEXT NOT NULL,
          success INTEGER NOT NULL, output TEXT NOT NULL, error TEXT NOT NULL,
          duration_ms INTEGER NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL);
        ''')
        for table in ('catalog_scenes','catalog_skills'):
            cols={r['name'] for r in c.execute(f'PRAGMA table_info({table})')}
            if 'revision' not in cols: c.execute(f'ALTER TABLE {table} ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
        cols={r['name'] for r in c.execute('PRAGMA table_info(catalog_skills)')}
        if 'draft_base_version' not in cols: c.execute('ALTER TABLE catalog_skills ADD COLUMN draft_base_version INTEGER NOT NULL DEFAULT 0')
        if 'review' not in cols: c.execute("ALTER TABLE catalog_skills ADD COLUMN review TEXT NOT NULL DEFAULT 'draft'")
        for row in c.execute('SELECT skill_id FROM catalog_skills ORDER BY skill_id').fetchall():
            _ensure_number(c,row['skill_id'])
        for sid, item in SCENE_DEFAULTS.items():
            c.execute('INSERT OR IGNORE INTO catalog_scenes(scene,published,draft,version,updated_at) VALUES (?,?,NULL,1,?)',
                      (sid, json.dumps(item, ensure_ascii=False), commerce.now()))


def scenes(published_only=True):
    with _conn() as c:
        controls = {r['scene']: bool(r['enabled']) for r in c.execute('SELECT scene,enabled FROM scene_controls')}
        result = []
        for row in c.execute('SELECT * FROM catalog_scenes'):
            item = json.loads(row['published'])
            item.update(id=row['scene'], enabled=controls.get(row['scene'], True), version=row['version'], revision=row['revision'])
            if not published_only:
                item['draft'] = json.loads(row['draft']) if row['draft'] else None
            result.append(item)
        return sorted(result, key=lambda x: (x.get('sort', 99), x['id']))


def validate_scene(sid, data):
    if sid not in SCENE_IDS or not isinstance(data, dict): raise ValueError('场景无效')
    out = {}
    for key, limit in [('name',30),('short',12),('tagline',150),('icon',8),('greeting',300),('placeholder',100)]:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit: raise ValueError(f'{key} 缺失或过长')
        out[key] = value.strip()
    samples = data.get('samples')
    if not isinstance(samples, list) or not 1 <= len(samples) <= 6 or any(not isinstance(x,str) or not x.strip() or len(x)>160 for x in samples):
        raise ValueError('示例问题应为 1—6 条，每条不超过 160 字')
    out['samples'] = [x.strip() for x in samples]
    order = data.get('sort')
    if type(order) is not int or not 1 <= order <= 100: raise ValueError('排序应为 1—100')
    out['sort'] = order
    return out


def save_scene(sid, data, actor):
    out = validate_scene(sid, data)
    with _conn() as c:
        cur=c.execute('UPDATE catalog_scenes SET draft=?,revision=revision+1,updated_at=? WHERE scene=? AND revision=?',
                  (json.dumps(out, ensure_ascii=False), commerce.now(), sid, data.get('revision',0)))
        if not cur.rowcount: raise ValueError('场景已被修改，请刷新后重试')
        _event(c,'scene',sid,'save_draft',actor,'')
        out['revision']=data.get('revision',0)+1
    return out


def publish_scene(sid, actor, reason, revision):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM catalog_scenes WHERE scene=?',(sid,)).fetchone()
        if not row or not row['draft']: raise ValueError('没有待发布的场景草稿')
        if row['revision']!=revision: raise ValueError('场景草稿已变化，请刷新后重试')
        v = row['version'] + 1
        _history(c,'scene',sid,row['version'],row['published'])
        c.execute('UPDATE catalog_scenes SET published=draft,draft=NULL,version=?,revision=revision+1,updated_at=? WHERE scene=?',
                  (v,commerce.now(),sid))
        _history(c,'scene',sid,v,row['draft'])
        _event(c,'scene',sid,'publish',actor,reason,v)
    return v


def _event(c, kind, target, action, actor, reason, version=0):
    c.execute('INSERT INTO catalog_events(kind,target,action,version,actor,reason,created_at) VALUES (?,?,?,?,?,?,?)',
              (kind,target,action,version,actor,reason,commerce.now()))
    commerce.audit(c,actor,f'产品目录 · {action}',target,reason)


def _history(c,kind,sid,version,payload):
    if payload:
        c.execute('INSERT OR IGNORE INTO catalog_history VALUES (?,?,?,?,?)',(kind,sid,version,payload,commerce.now()))


def _keys(prompt):
    try:
        names = set()
        for _, field, _, _ in string.Formatter().parse(prompt):
            if field is not None:
                if not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*',field): raise ValueError('提示词变量只能用 {字段代号}')
                names.add(field)
        return names
    except ValueError as exc:
        raise ValueError(f'提示词格式无效：{exc}') from exc


def validate_skill(data, known_ids=()):
    if not isinstance(data,dict): raise ValueError('Skill 配置应为 JSON 对象')
    sid = data.get('id')
    if not isinstance(sid,str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,49}',sid): raise ValueError('Skill 代号须为 2—50 位小写字母、数字或连字符')
    out = {'id':sid}
    for key,limit in [('name',80),('promise',300),('icon',8)]:
        v = data.get(key)
        if not isinstance(v,str) or not v.strip() or len(v)>limit: raise ValueError(f'{key} 缺失或过长')
        out[key]=v.strip()
    for key in ('tags','good_for','needs'):
        v=data.get(key)
        if not isinstance(v,list) or len(v)>12 or any(not isinstance(x,str) or not x.strip() or len(x)>120 for x in v):
            raise ValueError(f'{key} 须为最多 12 条文字')
        out[key]=[x.strip() for x in v]
    scene_ids=data.get('scenes')
    if not isinstance(scene_ids,list) or not scene_ids or any(not isinstance(x,str) or x not in SCENE_IDS for x in scene_ids) or len(scene_ids)!=len(set(scene_ids)):
        raise ValueError('至少绑定一个有效场景，不能重复')
    primary=data.get('scene')
    if primary not in scene_ids: raise ValueError('主场景必须在关联场景中')
    out['scene']=primary; out['scenes']=scene_ids
    credits=data.get('credits')
    if type(credits) is not int or not 0<=credits<=10000: raise ValueError('积分应在 0—10000 之间')
    out['credits']=credits
    fields=data.get('fields')
    if not isinstance(fields,list) or not 1<=len(fields)<=20: raise ValueError('输入字段应为 1—20 个')
    keys=[]; normalized=[]
    for f in fields:
        if not isinstance(f,dict) or not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*',str(f.get('key',''))): raise ValueError('输入字段代号无效')
        if f.get('type') not in ('text','textarea','select'): raise ValueError('只支持文字、多行文字和单选字段')
        if not isinstance(f.get('label'),str) or not f['label'].strip(): raise ValueError('输入字段缺少标题')
        if f['type']=='select' and (not isinstance(f.get('options'),list) or not 1<=len(f['options'])<=50 or any(not isinstance(x,str) or not x.strip() or len(x)>200 for x in f['options'])): raise ValueError('单选字段必须有 1—50 个文字选项')
        for key in ('required','upload'):
            if key in f and type(f[key]) is not bool: raise ValueError(f'{key} 必须为布尔值')
        if 'placeholder' in f and not isinstance(f['placeholder'],str): raise ValueError('输入提示必须为文字')
        keys.append(f['key']); normalized.append({k:f[k] for k in ('key','label','type','required','placeholder','options','upload') if k in f})
    if len(keys)!=len(set(keys)): raise ValueError('输入字段代号不能重复')
    prompt=data.get('prompt')
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>100000: raise ValueError('提示词为空或超过 10 万字')
    used=set(keys) if sid in CODE_MANAGED_SKILLS else _keys(prompt)
    if used!=set(keys):
        raise ValueError('提示词变量与输入字段不一致：缺少 '+','.join(sorted(set(keys)-used))+'；未知 '+','.join(sorted(used-set(keys))))
    out['fields']=normalized;out['prompt']=prompt
    sample=data.get('sample') or {'input':'','output':''}
    if not isinstance(sample,dict) or any(not isinstance(sample.get(k,''),str) or len(sample.get(k,''))>30000 for k in ('input','output')):
        raise ValueError('示例输入输出须为文字，最多 30000 字')
    out['sample']={k:sample.get(k,'') for k in ('input','output')}
    for key in ('source_repo','source_origin','source_badge','recommend_reason','group','variant_label'):
        out[key]=str(data.get(key) or '')[:500]
    dims=data.get('compare_dims') or {}
    if not isinstance(dims,dict) or any(not isinstance(v,str) for v in dims.values()): raise ValueError('对比维度须为文字键值对')
    out['compare_dims']=dims
    out['sort']=data.get('sort') if type(data.get('sort')) is int else 50
    return out


def save_skill(data, actor, base=None):
    out=validate_skill(data)
    if out['id'] in CODE_MANAGED_SKILLS and base and (out['fields']!=validate_skill(base)['fields'] or out['prompt']!=base['prompt']):
        raise ValueError('此工具使用专用管线，执行提示词与字段由研发维护')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM catalog_skills WHERE skill_id=?',(out['id'],)).fetchone()
        if row and (data.get('revision',0)!=row['revision'] or data.get('version',0)!=row['version']):
            raise ValueError('草稿已被其他管理员修改，请刷新后再编辑')
        if row:
            c.execute("UPDATE catalog_skills SET draft=?,tested_hash=?,revision=revision+1,draft_base_version=version,review='draft',updated_at=? WHERE skill_id=?",
                      (json.dumps(out,ensure_ascii=False),'',commerce.now(),out['id']))
        else:
            legacy=c.execute('SELECT status,credits FROM skill_controls WHERE skill_id=?',(out['id'],)).fetchone()
            if base and legacy: base={**base,'credits':legacy['credits']}
            c.execute('INSERT INTO catalog_skills(skill_id,published,draft,status,version,tested_hash,updated_at,revision,draft_base_version) VALUES (?,?,?,?,?,"",?,1,?)',
                      (out['id'],json.dumps(base,ensure_ascii=False) if base else None,json.dumps(out,ensure_ascii=False),
                       legacy['status'] if base and legacy else 'active' if base else 'draft',1 if base else 0,commerce.now(),1 if base else 0))
        out['skill_code']=_ensure_number(c,out['id'])
        _event(c,'skill',out['id'],'save_draft',actor,'')
        current=c.execute('SELECT revision,version,status FROM catalog_skills WHERE skill_id=?',(out['id'],)).fetchone()
        out.update(revision=current['revision'],version=current['version'],status=current['status'])
    return out


def _ensure_number(c, sid):
    row=c.execute('SELECT number FROM catalog_skill_numbers WHERE skill_id=?',(sid,)).fetchone()
    if row is None:
        number=c.execute('INSERT INTO catalog_skill_numbers(skill_id) VALUES (?)',(sid,)).lastrowid
    else: number=row['number']
    return f'SK-{number:06d}'


def skill_rows():
    with _conn() as c:
        return {r['skill_id']:dict(r) for r in c.execute(
            "SELECT s.*, printf('SK-%06d',n.number) AS skill_code FROM catalog_skills s JOIN catalog_skill_numbers n ON n.skill_id=s.skill_id")}



def mark_tested(sid, actor, draft_hash, result, duration_ms):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT draft FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or not row['draft']: raise ValueError('没有草稿')
        digest=hashlib.sha256(row['draft'].encode()).hexdigest()
        c.execute('INSERT INTO catalog_tests(skill_id,draft_hash,success,output,error,duration_ms,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',
                  (sid,draft_hash,int(result.success and not result.truncated),result.output[:30000],str(result.error or '')[:1000],duration_ms,actor,commerce.now()))
        if digest!=draft_hash: raise ValueError('试运行期间草稿已变化，请重新测试')
        c.execute('UPDATE catalog_skills SET tested_hash=? WHERE skill_id=?',
                  (digest if result.success and not result.truncated else '',sid))
        if result.success and not result.truncated:
            _event(c,'skill',sid,'test_success',actor,'')


def submit_skill(sid, actor, revision):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or not row['draft'] or row['revision']!=revision: raise ValueError('草稿已变化，请刷新')
        if row['tested_hash']!=hashlib.sha256(row['draft'].encode()).hexdigest(): raise ValueError('当前草稿尚未试运行成功')
        c.execute("UPDATE catalog_skills SET review='pending',revision=revision+1,updated_at=? WHERE skill_id=?",(commerce.now(),sid))
        _event(c,'skill',sid,'submit_review',actor,'')
        return row['revision']+1


def reject_skill(sid, actor, reason, revision):
    if not reason.strip(): raise ValueError('请填写驳回原因')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or row['review']!='pending' or row['revision']!=revision: raise ValueError('草稿不是待审核状态或版本已变化')
        c.execute("UPDATE catalog_skills SET review='rejected',revision=revision+1,updated_at=? WHERE skill_id=?",(commerce.now(),sid))
        _event(c,'skill',sid,'reject',actor,reason)
        return row['revision']+1


def _touch_linked_scenes(c, before, after):
    previous=json.loads(before).get('scenes',[]) if before else []
    for scene in set(previous) | set(after.get('scenes',[])):
        c.execute('UPDATE catalog_scenes SET revision=revision+1,updated_at=? WHERE scene=?',
                  (commerce.now(),scene))


def publish_skill(sid, actor, reason, revision):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or not row['draft']: raise ValueError('没有待发布的 Skill 草稿')
        if row['revision']!=revision or row['draft_base_version']!=row['version'] or row['review']!='pending': raise ValueError('草稿未提交审核，或配置已变化，请刷新')
        if row['tested_hash']!=hashlib.sha256(row['draft'].encode()).hexdigest(): raise ValueError('当前草稿尚未试运行成功')
        data=validate_skill(json.loads(row['draft']))
        controls={r['scene']:bool(r['enabled']) for r in c.execute('SELECT * FROM scene_controls')}
        if not any(controls.get(s,True) for s in data['scenes']): raise ValueError('关联场景均未开放')
        version=row['version']+1
        _history(c,'skill',sid,row['version'],row['published'])
        _history(c,'skill',sid,version,row['draft'])
        c.execute("UPDATE catalog_skills SET published=draft,draft=NULL,status='active',review='published',revision=revision+1,version=?,updated_at=? WHERE skill_id=?",
                  (version,commerce.now(),sid))
        c.execute('INSERT OR REPLACE INTO skill_controls VALUES (?,?,?,?,?)',(sid,'active',data['credits'],reason,commerce.now()))
        _touch_linked_scenes(c,row['published'],data)
        _event(c,'skill',sid,'publish',actor,reason,version)
    return version


def change_status(sid, status, actor, reason):
    if status not in ('active','inactive','rejected'): raise ValueError('状态无效')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT published FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or not row['published']: raise ValueError('Skill 尚未发布')
        c.execute('UPDATE catalog_skills SET status=?,updated_at=? WHERE skill_id=?',(status,commerce.now(),sid))
        config=json.loads(row['published'])
        c.execute('INSERT OR REPLACE INTO skill_controls VALUES (?,?,?,?,?)',
                  (sid,status,config['credits'],reason,commerce.now()))
        _touch_linked_scenes(c,row['published'],config)
        _event(c,'skill',sid,status,actor,reason)


def update_legacy_control(sid, status, credits, actor, reason):
    """Keep older management clients on the same published catalog."""
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM catalog_skills WHERE skill_id=?',(sid,)).fetchone()
        if not row or not row['published']: raise ValueError('Skill 尚未发布')
        data=json.loads(row['published']); data['credits']=credits
        payload=json.dumps(data,ensure_ascii=False); version=row['version']+1
        _history(c,'skill',sid,row['version'],row['published'])
        _history(c,'skill',sid,version,payload)
        c.execute('UPDATE catalog_skills SET published=?,status=?,version=?,revision=revision+1,updated_at=? WHERE skill_id=?',
                  (payload,status,version,commerce.now(),sid))
        c.execute('INSERT OR REPLACE INTO skill_controls VALUES (?,?,?,?,?)',(sid,status,credits,reason,commerce.now()))
        _touch_linked_scenes(c,row['published'],data)
        _event(c,'skill',sid,'update_control',actor,reason,version)


def history(kind,sid):
    if kind not in ('scene','skill'): raise ValueError('类型无效')
    with _conn() as c:
        return [{'version':r['version'],'created_at':r['created_at']} for r in
                c.execute('SELECT version,created_at FROM catalog_history WHERE kind=? AND target=? ORDER BY version DESC',(kind,sid))]


def rollback(kind,sid,version,actor,reason):
    if kind not in ('scene','skill') or type(version) is not int: raise ValueError('回滚目标无效')
    table='catalog_scenes' if kind=='scene' else 'catalog_skills'
    key='scene' if kind=='scene' else 'skill_id'
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute(f'SELECT * FROM {table} WHERE {key}=?',(sid,)).fetchone()
        old=c.execute('SELECT payload FROM catalog_history WHERE kind=? AND target=? AND version=?',(kind,sid,version)).fetchone()
        if not row or not old: raise ValueError('未找到该历史版本')
        if kind=='scene': validate_scene(sid,json.loads(old['payload']))
        else: validate_skill(json.loads(old['payload']))
        _history(c,kind,sid,row['version'],row['published'])
        new=row['version']+1
        if kind=='scene':
            c.execute('UPDATE catalog_scenes SET published=?,draft=NULL,version=?,revision=revision+1,updated_at=? WHERE scene=?',
                      (old['payload'],new,commerce.now(),sid))
        else:
            d=json.loads(old['payload'])
            c.execute("UPDATE catalog_skills SET published=?,draft=NULL,status='active',review='published',version=?,revision=revision+1,updated_at=? WHERE skill_id=?",
                      (old['payload'],new,commerce.now(),sid))
            c.execute('INSERT OR REPLACE INTO skill_controls VALUES (?,?,?,?,?)',(sid,'active',d['credits'],reason,commerce.now()))
            _touch_linked_scenes(c,row['published'],d)
        _history(c,kind,sid,new,old['payload'])
        _event(c,kind,sid,'rollback',actor,reason,new)
        return new


def published_skills():
    return {sid:json.loads(row['published']) for sid,row in skill_rows().items() if row['published'] and row['status']=='active'}


def skill_scenes(sid, fallback):
    row=skill_rows().get(sid)
    if row:
        if row['status']!='active': return []
        if row['published']: return json.loads(row['published'])['scenes']
    return [fallback]


def set_scene_links(sid, skill_ids, defaults, actor, revision):
    """Reorder/rebind already published skills without changing their execution definition."""
    if sid not in SCENE_IDS or not isinstance(skill_ids,list) or any(not isinstance(x,str) for x in skill_ids) or len(skill_ids)!=len(set(skill_ids)):
        raise ValueError('关联 Skill 列表无效')
    rows=skill_rows()
    known=set(defaults)|set(rows)
    if any(x not in known for x in skill_ids): raise ValueError('包含不存在的 Skill')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        current=c.execute('SELECT revision FROM catalog_scenes WHERE scene=?',(sid,)).fetchone()
        if not current or current['revision']!=revision:
            raise ValueError('场景关联已被修改，请刷新后重试')
        for skill_id in known:
            row=rows.get(skill_id)
            if row and row['status']!='active':
                if skill_id in skill_ids: raise ValueError(f'{skill_id} 尚未上架')
                continue
            config=json.loads(row['published']) if row and row['published'] else defaults.get(skill_id)
            if not config: continue
            linked=list(config.get('scenes') or [config['scene']])
            desired=skill_id in skill_ids
            if desired and sid not in linked: linked.append(sid)
            if not desired and sid in linked: linked.remove(sid)
            if not linked: raise ValueError(f'{config["name"]} 至少保留一个关联场景，请先关联其他场景')
            if linked==config.get('scenes'): continue
            config['scenes']=linked
            if config['scene'] not in linked: config['scene']=linked[0]
            payload=json.dumps(config,ensure_ascii=False)
            if row:
                _history(c,'skill',skill_id,row['version'],row['published'])
                next_version=row['version']+1
                c.execute('UPDATE catalog_skills SET published=?,version=?,revision=revision+1,updated_at=? WHERE skill_id=?',
                          (payload,next_version,commerce.now(),skill_id))
            else:
                next_version=1
                c.execute('INSERT INTO catalog_skills(skill_id,published,draft,status,version,tested_hash,updated_at) VALUES (?,?,NULL,"active",1,"",?)',
                          (skill_id,payload,commerce.now()))
            _history(c,'skill',skill_id,next_version,payload)
            _event(c,'skill',skill_id,'change_scene_links',actor,sid,next_version)
        c.execute('DELETE FROM catalog_scene_links WHERE scene=?',(sid,))
        for rank,skill_id in enumerate(skill_ids,1):
            c.execute('INSERT INTO catalog_scene_links VALUES (?,?,?)',(sid,skill_id,rank))
        c.execute('UPDATE catalog_scenes SET revision=revision+1,updated_at=? WHERE scene=?',
                  (commerce.now(),sid))
        _event(c,'scene',sid,'bind_skills',actor,'关联 '+','.join(skill_ids)[:400])
        return revision+1


def scene_skill_order(sid):
    with _conn() as c:
        return [r['skill_id'] for r in c.execute('SELECT skill_id FROM catalog_scene_links WHERE scene=? ORDER BY rank',(sid,))]
