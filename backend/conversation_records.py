"""Durable conversation attempts, separate from model history and regenerated replies.

Only observed events are recorded. Legacy history has unknown execution timing/status.
"""
import json
import time
import uuid
from datetime import datetime, timezone
from db import _conn


def now():
    return datetime.now(timezone.utc).isoformat()


def init_tables():
    with _conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS conversation_turns (
          id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, user_id TEXT NOT NULL,
          scene TEXT NOT NULL, kind TEXT NOT NULL, skill_id TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL, question TEXT NOT NULL, messages TEXT NOT NULL DEFAULT '[]',
          events TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '',
          started_at TEXT NOT NULL, finished_at TEXT, duration_ms INTEGER,
          coverage TEXT NOT NULL DEFAULT 'complete');
        CREATE INDEX IF NOT EXISTS conversation_turn_thread ON conversation_turns(thread_id,started_at,id);
        CREATE INDEX IF NOT EXISTS conversation_turn_user ON conversation_turns(user_id,scene,started_at);
        CREATE TABLE IF NOT EXISTS conversation_reviews (
          turn_id TEXT PRIMARY KEY REFERENCES conversation_turns(id) ON DELETE CASCADE,
          rating TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL,
          actor TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS conversation_review_history (
          id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
          actor TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL);
        ''')
        cols={r['name'] for r in c.execute('PRAGMA table_info(conversation_turns)')}
        if 'skill_snapshot' not in cols: c.execute("ALTER TABLE conversation_turns ADD COLUMN skill_snapshot TEXT NOT NULL DEFAULT '{}'")
        c.execute("UPDATE conversation_turns SET status='interrupted',error='服务重启前未完成',finished_at=? WHERE status='running'",(now(),))
    backfill_history()


def backfill_history(thread_id=None):
    """Idempotent legacy import, keyed by persisted message ID, never guess run joins."""
    with _conn() as c:
        sql='''SELECT m.id,m.thread_id,m.payload,m.created_at,t.user_id,t.scene
               FROM chat_messages m JOIN chat_threads t ON t.id=m.thread_id'''
        args=()
        if thread_id:
            sql+=' WHERE t.id=?'; args=(thread_id,)
        rows=c.execute(sql+' ORDER BY m.thread_id,m.id',args).fetchall()
        group=[]
        def save():
            if not group: return
            first,msg=group[0]
            if msg.get('_usage_turn_id'): return
            payload=[m for _,m in group]
            sid=msg.get('_run') or ''
            c.execute('''INSERT OR IGNORE INTO conversation_turns
              (id,thread_id,user_id,scene,kind,skill_id,status,question,messages,started_at,finished_at,coverage)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
              ('legacy-'+str(first['id']),first['thread_id'],first['user_id'],first['scene'],
               'legacy',sid,'legacy',str(msg.get('_text',msg.get('content',''))),
               json.dumps(payload,ensure_ascii=False),first['created_at'],group[-1][0]['created_at'],'legacy'))
        for r in rows:
            try: m=json.loads(r['payload'])
            except (ValueError,TypeError): continue
            if not isinstance(m,dict): continue
            if group and (r['thread_id']!=group[0][0]['thread_id'] or m.get('role')=='user'):
                save(); group=[]
            if m.get('role')=='user' or group: group.append((r,m))
        save()


def start_turn(thread_id,user_id,scene,question,kind='message',skill_id='',attachments=None,fields=None,skill_snapshot=None):
    tid=uuid.uuid4().hex
    initial=[{'role':'user','content':question,'_attachments':attachments or []}]
    if fields: initial[0]['_submitted_fields']=fields
    with _conn() as c:
        c.execute('''INSERT INTO conversation_turns
          (id,thread_id,user_id,scene,kind,skill_id,status,question,messages,started_at,skill_snapshot)
          VALUES (?,?,?,?,?,?,'running',?,?,?,?)''',
          (tid,thread_id,user_id,scene,kind,skill_id,question,json.dumps(initial,ensure_ascii=False),now(),json.dumps(skill_snapshot or {},ensure_ascii=False)))
    return tid


class Recorder:
    def __init__(self,turn_id,recommendation_id='',user_id='',skill_id='',entry_attribution_id='',entry_skill_id='',thread_id=''):
        self.id=turn_id; self.started=time.monotonic(); self.events=[]; self.reply=''; self.error=''
        self.recommendation_id=recommendation_id; self.user_id=user_id; self.skill_id=skill_id
        self.entry_attribution_id=entry_attribution_id; self.entry_skill_id=entry_skill_id
        self.thread_id=thread_id

    def event(self,obj):
        kind=obj.get('type')
        if kind=='token':
            self.reply=(self.reply+str(obj.get('text','')))[:200000]
            return
        if kind not in ('step','tool_start','tool_done','error','skill_form','skill_choice'): return
        event={k:v for k,v in obj.items() if k in ('type','id','state','label','detail','name','message','skill_id','skill_ids','skill_code','skill_name','skill_version','tool_call_id')}
        if kind in ('tool_start','tool_done') and obj.get('name') and not obj.get('skill_id'):
            from skill_retrieval import load_skills_from_frontend_data
            matches=[s.id for s in load_skills_from_frontend_data() if s.name==obj['name']]
            event['skill_id']=matches[0] if len(matches)==1 else ''
        if kind=='tool_done' and isinstance(obj.get('artifact'),dict):
            for key in ('skill_id','skill_code','skill_name','skill_version'):
                if obj['artifact'].get(key) is not None: event[key]=obj['artifact'][key]
            event['success']=True
        elif kind=='tool_done': event['success']=False
        event['elapsed_ms']=round((time.monotonic()-self.started)*1000)
        self.events.append(event)
        if kind=='error': self.error=str(obj.get('message',''))[:2000]
        with _conn() as c:
            c.execute('UPDATE conversation_turns SET events=?,error=? WHERE id=?',
                      (json.dumps(self.events,ensure_ascii=False),self.error,self.id))

    def finish(self,status,messages=None,error=''):
        with _conn() as c:
            row=c.execute('SELECT messages,status FROM conversation_turns WHERE id=?',(self.id,)).fetchone()
            if not row or row['status']!='running': return
            if messages is None:
                messages=json.loads(row['messages'])
                if self.reply: messages.append({'role':'assistant','content':self.reply})
            c.execute('''UPDATE conversation_turns SET status=?,messages=?,error=?,finished_at=?,duration_ms=? WHERE id=?''',
                      (status,json.dumps(messages,ensure_ascii=False),error or self.error,now(),
                       round((time.monotonic()-self.started)*1000),self.id))
            if status in ('failed','cancelled'):
                meta=c.execute('SELECT user_id,thread_id,skill_id,scene,skill_snapshot FROM conversation_turns WHERE id=?',(self.id,)).fetchone()
                if meta['skill_id'] and not c.execute('SELECT 1 FROM runs WHERE turn_id=?',(self.id,)).fetchone():
                    c.execute('''INSERT INTO runs(id,skill_id,user_id,credits,status,summary,created_at,thread_id,turn_id,output_id,scene,skill_version)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',(uuid.uuid4().hex,meta['skill_id'],meta['user_id'],0,status,
                      (error or self.error)[:500],now(),meta['thread_id'],self.id,'',meta['scene'],json.loads(meta['skill_snapshot']).get('skill_version')))
        if self.recommendation_id and self.user_id and self.skill_id:
            import skill_recommendations
            event_type={'success':'run_succeeded','failed':'run_failed','cancelled':'run_cancelled',
                        'interrupted':'run_failed'}.get(status)
            if event_type:
                skill_recommendations.record_server_event(
                    attempt_id=self.recommendation_id,user_id=self.user_id,event_type=event_type,
                    skill_id=self.skill_id,turn_id=self.id)
        if self.entry_attribution_id and self.user_id and self.entry_skill_id:
            import skill_recommendations
            event_type={'success':'run_succeeded','failed':'run_failed','cancelled':'run_cancelled',
                        'interrupted':'run_failed'}.get(status)
            if event_type:
                skill_recommendations.record_attributed_run(
                    attribution_id=self.entry_attribution_id,user_id=self.user_id,
                    skill_id=self.entry_skill_id,event_type=event_type,
                    thread_id=self.thread_id,turn_id=self.id)


def purge_thread(c,thread_id):
    # Respect the user-facing deletion; do not retain an invisible copy of deleted chats.
    c.execute('DELETE FROM conversation_turns WHERE thread_id=?',(thread_id,))
