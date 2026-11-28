"""Commerce and credit accounting. All amounts and entitlement changes are transactional."""
import json
import uuid
from datetime import datetime, timezone, timedelta
from db import _conn, InsufficientCredits


def now():
    return datetime.now(timezone.utc).isoformat()


def init_tables():
    with _conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS business_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS packages (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, price_cents INTEGER NOT NULL,
          credits INTEGER NOT NULL, valid_days INTEGER NOT NULL, benefits TEXT NOT NULL,
          status TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS package_versions (package_id TEXT NOT NULL, version INTEGER NOT NULL,
          snapshot TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(package_id, version));
        CREATE TABLE IF NOT EXISTS commerce_orders (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), package_id TEXT NOT NULL,
          snapshot TEXT NOT NULL, amount_cents INTEGER NOT NULL, status TEXT NOT NULL, fulfillment TEXT NOT NULL,
          request_key TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          UNIQUE(user_id, request_key));
        CREATE TABLE IF NOT EXISTS entitlements (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), order_id TEXT UNIQUE,
          package_name TEXT NOT NULL, benefits TEXT NOT NULL, starts_at TEXT NOT NULL, expires_at TEXT, status TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS credit_lots (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), source TEXT NOT NULL,
          original INTEGER NOT NULL, remaining INTEGER NOT NULL CHECK(remaining>=0), expires_at TEXT,
          ref TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(user_id, ref));
        CREATE TABLE IF NOT EXISTS credit_allocations (
          user_id TEXT NOT NULL, spend_ref TEXT NOT NULL, lot_id TEXT NOT NULL REFERENCES credit_lots(id),
          amount INTEGER NOT NULL, PRIMARY KEY(user_id, spend_ref, lot_id));
        CREATE TABLE IF NOT EXISTS credit_migrations (user_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS credit_batches (
          id TEXT PRIMARY KEY, actor TEXT NOT NULL, amount INTEGER NOT NULL, source TEXT NOT NULL,
          reason TEXT NOT NULL, expires_at TEXT, targets TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS credit_batch_items (batch_id TEXT NOT NULL REFERENCES credit_batches(id),
          user_id TEXT NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', PRIMARY KEY(batch_id,user_id));
        CREATE TABLE IF NOT EXISTS admin_audit (id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
          target TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
        ''')
        c.execute('INSERT OR IGNORE INTO business_settings VALUES (?,?)', ('credit_rules', json.dumps({'signup':200,'post':30,'dailyCap':30})))


def audit(c, actor, action, target, reason):
    c.execute('INSERT INTO admin_audit VALUES (?,?,?,?,?,?)', (str(uuid.uuid4()),actor,action,target,reason,now()))


def rules(c=None):
    if c is None:
        with _conn() as c:
            return rules(c)
    row=c.execute("SELECT value FROM business_settings WHERE key='credit_rules'").fetchone()
    return json.loads(row[0]) if row else {'signup':200,'post':30,'dailyCap':30}


def _migrate(c, uid):
    if c.execute('SELECT 1 FROM credit_migrations WHERE user_id=?',(uid,)).fetchone():
        return
    bal=c.execute('SELECT COALESCE(SUM(amount),0) FROM ledger WHERE user_id=?',(uid,)).fetchone()[0]
    if bal>0:
        c.execute('INSERT INTO credit_lots VALUES (?,?,?,?,?,?,?,?)', (str(uuid.uuid4()),uid,'legacy',bal,bal,None,'legacy-opening',now()))
    c.execute('INSERT INTO credit_migrations VALUES (?)',(uid,))


def _expire(c, uid):
    _migrate(c,uid)
    for lot in c.execute('SELECT * FROM credit_lots WHERE user_id=? AND remaining>0 AND expires_at IS NOT NULL AND expires_at<=?',(uid,now())).fetchall():
        # A refund into an expired lot may require a later expiry entry too.
        c.execute('INSERT INTO ledger(user_id,amount,kind,title,ref,created_at) VALUES (?,?,?,?,?,?)',
                  (uid,-lot['remaining'],'expiry','积分到期',f"expiry:{lot['id']}:{uuid.uuid4()}",now()))
        c.execute('UPDATE credit_lots SET remaining=0 WHERE id=?',(lot['id'],))


def _balance(c, uid):
    return c.execute('SELECT COALESCE(SUM(amount),0) FROM ledger WHERE user_id=?',(uid,)).fetchone()[0]


def balance(uid):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        _expire(c,uid)
        return _balance(c,uid)


def _grant(c,uid,amount,title,ref,source='gift',expires_at=None):
    if type(amount) is not int or amount<0:
        raise ValueError('积分必须为非负整数')
    _expire(c,uid)
    if c.execute("SELECT 1 FROM ledger WHERE user_id=? AND kind='grant' AND ref=?",(uid,ref)).fetchone():
        return False
    c.execute('INSERT INTO ledger(user_id,amount,kind,title,ref,created_at) VALUES (?,?,?,?,?,?)',(uid,amount,'grant',title,ref,now()))
    if amount:
        c.execute('INSERT INTO credit_lots VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),uid,source,amount,amount,expires_at,ref,now()))
    return True


def grant(uid,amount,title,ref,source='gift',expires_at=None):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        return _grant(c,uid,amount,title,ref,source,expires_at)


def spend(uid,amount,title,ref):
    if type(amount) is not int or amount<0:
        raise ValueError('扣费必须为非负整数')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        _expire(c,uid)
        bal=_balance(c,uid)
        if c.execute("SELECT 1 FROM ledger WHERE user_id=? AND kind='spend' AND ref=?",(uid,ref)).fetchone():
            return bal
        if bal<amount: raise InsufficientCredits(bal,amount)
        left=amount
        for lot in c.execute("SELECT * FROM credit_lots WHERE user_id=? AND remaining>0 ORDER BY COALESCE(expires_at,'9999'), CASE WHEN source='purchased' THEN 1 ELSE 0 END, created_at,id",(uid,)).fetchall():
            take=min(left,lot['remaining'])
            if not take: break
            c.execute('UPDATE credit_lots SET remaining=remaining-? WHERE id=?',(take,lot['id']))
            c.execute('INSERT INTO credit_allocations VALUES (?,?,?,?)',(uid,ref,lot['id'],take))
            left-=take
        if left: raise ValueError('积分来源与账本不一致，请联系管理员核对')
        c.execute('INSERT INTO ledger(user_id,amount,kind,title,ref,created_at) VALUES (?,?,?,?,?,?)',(uid,-amount,'spend',title,ref,now()))
        return bal-amount


def refund(uid,ref,title):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        _expire(c,uid)
        original=c.execute("SELECT amount FROM ledger WHERE user_id=? AND kind='spend' AND ref=?",(uid,ref)).fetchone()
        if not original or c.execute("SELECT 1 FROM ledger WHERE user_id=? AND kind='refund' AND ref=?",(uid,ref)).fetchone():
            return _balance(c,uid)
        allocations=c.execute('SELECT * FROM credit_allocations WHERE user_id=? AND spend_ref=?',(uid,ref)).fetchall()
        c.execute('INSERT INTO ledger(user_id,amount,kind,title,ref,created_at) VALUES (?,?,?,?,?,?)',(uid,-original[0],'refund',title,ref,now()))
        if allocations:
            for a in allocations: c.execute('UPDATE credit_lots SET remaining=remaining+? WHERE id=?',(a['amount'],a['lot_id']))
        elif original[0]<0:
            amount=-original[0]
            c.execute('INSERT INTO credit_lots VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),uid,'legacy',amount,amount,None,'legacy-refund:'+ref,now()))
        _expire(c,uid)
        return _balance(c,uid)


def wallet(uid):
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        _expire(c,uid)
        lots=[dict(r) for r in c.execute('SELECT id,source,original,remaining,expires_at,ref FROM credit_lots WHERE user_id=? AND remaining>0 ORDER BY COALESCE(expires_at,\'9999\')',(uid,))]
        ent=[dict(r) for r in c.execute("SELECT * FROM entitlements WHERE user_id=? AND status='active' AND (expires_at IS NULL OR expires_at>?)",(uid,now()))]
        for x in ent: x['benefits']=json.loads(x['benefits'])
        claimed=[r[0] for r in c.execute("SELECT package_id FROM commerce_orders WHERE user_id=? AND status='completed'",(uid,))]
        return {'balance':_balance(c,uid),'lots':lots,'entitlements':ent,'claimed_package_ids':claimed,'payment_enabled':False}


def package_dict(r):
    d=dict(r); d['benefits']=json.loads(d['benefits']); return d


def save_package(data,actor,pid=None):
    name=str(data.get('name','')).strip()
    if not name or len(name)>80: raise ValueError('套餐名称必填，最多 80 字')
    kind=data.get('kind','credits')
    if kind not in ('free','credits','membership'): raise ValueError('套餐类型无效')
    for field in ('price_cents','credits','valid_days'):
        if type(data.get(field)) is not int or not 0<=data[field]<=10000000: raise ValueError(field+' 必须为非负整数')
    if data['valid_days']>3650: raise ValueError('有效期最多 3650 天，0 表示长期')
    if kind=='free' and data['price_cents']: raise ValueError('免费套餐价格必须为 0')
    benefits=data.get('benefits',[])
    if not isinstance(benefits,list) or len(benefits)>12 or any(not isinstance(x,str) or len(x)>200 for x in benefits): raise ValueError('权益说明格式不正确')
    status=data.get('status','draft')
    if status not in ('draft','active','inactive'): raise ValueError('套餐状态无效')
    if status=='active' and (data['price_cents']>0 or kind!='free'): raise ValueError('支付尚未接入，当前只能上架免费套餐；积分包与会员可保存草稿')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT * FROM packages WHERE id=?',(pid,)).fetchone() if pid else None
        if pid and not old: raise ValueError('套餐不存在')
        if old and data.get('version')!=old['version']: raise ValueError('套餐已被修改，请刷新后重试')
        pid=pid or str(uuid.uuid4()); version=old['version']+1 if old else 1
        values=(pid,name,kind,data['price_cents'],data['credits'],data['valid_days'],json.dumps(benefits,ensure_ascii=False),status,version,old['created_at'] if old else now(),now())
        c.execute('INSERT OR REPLACE INTO packages VALUES (?,?,?,?,?,?,?,?,?,?,?)',values)
        snapshot=package_dict(c.execute('SELECT * FROM packages WHERE id=?',(pid,)).fetchone())
        c.execute('INSERT INTO package_versions VALUES (?,?,?,?)',(pid,version,json.dumps(snapshot,ensure_ascii=False),now()))
        audit(c,actor,'保存套餐',pid,f'{name} · {status} · v{version}')
        return snapshot


def claim_free(uid,pid,request_key):
    if not isinstance(request_key,str) or not 8<=len(request_key)<=100: raise ValueError('请求编号无效')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        prior=c.execute('SELECT * FROM commerce_orders WHERE user_id=? AND request_key=?',(uid,request_key)).fetchone()
        if prior:
            if prior['package_id']!=pid: raise ValueError('请求编号已用于其他套餐')
            return dict(prior)
        row=c.execute("SELECT * FROM packages WHERE id=? AND status='active'",(pid,)).fetchone()
        if not row: raise ValueError('套餐未上架')
        if row['price_cents'] or row['kind']!='free': raise ValueError('在线支付尚未开通')
        if c.execute("SELECT 1 FROM commerce_orders WHERE user_id=? AND package_id=? AND status='completed'",(uid,pid)).fetchone(): raise ValueError('每位用户只能领取一次此免费套餐')
        p=package_dict(row); oid=str(uuid.uuid4()); t=now()
        expiry=(datetime.now(timezone.utc)+timedelta(days=p['valid_days'])).isoformat() if p['valid_days'] else None
        c.execute('INSERT INTO commerce_orders VALUES (?,?,?,?,?,?,?,?,?,?)',(oid,uid,pid,json.dumps(p,ensure_ascii=False),0,'completed','fulfilled',request_key,t,t))
        _grant(c,uid,p['credits'],'领取套餐 · '+p['name'],'order:'+oid,'gift',expiry)
        c.execute('INSERT INTO entitlements VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),uid,oid,p['name'],json.dumps(p['benefits'],ensure_ascii=False),t,expiry,'active'))
        audit(c,uid,'领取免费套餐',oid,p['name'])
        return dict(c.execute('SELECT * FROM commerce_orders WHERE id=?',(oid,)).fetchone())


def issue_batch(data,actor):
    bid=str(data.get('batch_id',''))
    targets=data.get('user_ids',[]); amount=data.get('amount'); source=data.get('source','gift'); reason=str(data.get('reason','')).strip()
    if not 8<=len(bid)<=100 or not isinstance(targets,list) or not 1<=len(targets)<=200: raise ValueError('请提供批次号和 1–200 位用户')
    if any(not isinstance(x,str) for x in targets): raise ValueError('用户编号无效')
    targets=sorted(set(targets))
    if type(amount) is not int or not 1<=amount<=100000: raise ValueError('每人发放 1–100000 整数积分')
    if source not in ('gift','compensation'): raise ValueError('发放来源须为赠送或补偿')
    if not reason or len(reason)>500: raise ValueError('请输入发放原因，最多 500 字')
    expiry=data.get('expires_at') or None
    if expiry:
        try:
            dt=datetime.fromisoformat(expiry.replace('Z','+00:00'))
            if not dt.tzinfo or dt<=datetime.now(timezone.utc): raise ValueError()
            expiry=dt.astimezone(timezone.utc).isoformat()
        except (ValueError,TypeError): raise ValueError('有效期必须为未来时间')
    with _conn() as c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT * FROM credit_batches WHERE id=?',(bid,)).fetchone()
        if old:
            if (old['amount'],old['source'],old['reason'],old['expires_at'],old['targets'])!=(amount,source,reason,expiry,json.dumps(targets)): raise ValueError('同一批次号不能修改发放内容')
        else:
            c.execute('INSERT INTO credit_batches VALUES (?,?,?,?,?,?,?,?)',(bid,actor,amount,source,reason,expiry,json.dumps(targets),now()))
        for uid in targets:
            item=c.execute('SELECT status FROM credit_batch_items WHERE batch_id=? AND user_id=?',(bid,uid)).fetchone()
            if item and item[0]=='success': continue
            valid=c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone()
            if valid:
                _grant(c,uid,amount,reason,'batch:'+bid,source,expiry)
            c.execute('INSERT OR REPLACE INTO credit_batch_items VALUES (?,?,?,?)',(bid,uid,'success' if valid else 'failed','' if valid else '用户不存在'))
        if not old: audit(c,actor,'发放积分',bid,f'{len(targets)} 人 × {amount}：{reason}')
        return [dict(r) for r in c.execute('SELECT * FROM credit_batch_items WHERE batch_id=?',(bid,))]
