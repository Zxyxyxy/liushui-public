"""Conversation browsing, trace persistence and deduplication in an isolated DB."""
import json
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from test_admin_commerce import srv, db, auth, admin_api
import conversation_records as records
import turn_jobs


class ConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('conversation-owner@example.test', 'isolated-password-123')
        cls.client = srv.app.test_client()
        login = cls.client.post('/api/auth/login', json={
            'email': 'conversation-owner@example.test', 'password': 'isolated-password-123'}).get_json()
        cls.admin = {'Authorization': 'Bearer ' + login['token']}

    def setUp(self):
        self.uid = self.make_user()
        self.headers = {'Authorization': 'Bearer ' + auth.issue_token(self.uid)}

    def make_user(self):
        return db.register_user(str(uuid.uuid4()) + '@example.test', 'unused', 'test', db.create_invite_codes(1)[0])['id']

    def legacy(self, scene='study', n=1):
        tid = db.create_thread(self.uid, '教材复习', scene)
        for i in range(n):
            db.append_messages(tid, [{'role': 'user', 'content': '问题 ' + str(i)},
                                     {'role': 'assistant', 'content': '回答 ' + str(i),
                                      '_artifacts': [{'skill_id': 'test-study', 'output': {'text': '结构化内容'}}]}])
        records.backfill_history(tid)
        return tid

    def get(self, path):
        r = self.client.get('/api/admin/' + path, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_identity_snapshot_survives_rename_and_failed_calls(self):
        import product_catalog
        sid='ppt-outline'
        code=product_catalog.skill_rows()[sid]['skill_code']
        thread=db.create_thread(self.uid,'编号测试','study')
        turn=records.start_turn(thread,self.uid,'study','输出一个大纲')
        rec=records.Recorder(turn)
        identity={'skill_id':sid,'skill_code':code,'skill_name':'调用时名称','skill_version':1,'tool_call_id':'call-1'}
        rec.event({'type':'tool_start','name':'调用时名称',**identity})
        rec.event({'type':'tool_done','name':'调用时名称','artifact':None,**identity})
        rec.finish('failed',[{'role':'user','content':'输出一个大纲'},
            {'role':'assistant','tool_calls':[{'id':'call-1','function':{'name':'run_ppt_outline','arguments':'{}'}}]},
            {'role':'tool','tool_call_id':'call-1','content':'执行失败'}])
        with patch('admin_conversations.catalog',return_value={sid:{'id':sid,'name':'已经改名','skill_code':code}}):
            detail=self.get('conversations/'+thread)
        result=detail['turns'][0]
        self.assertEqual(result['tools'][0]['skill_name'],'调用时名称')
        self.assertEqual(result['tools'][0]['skill_code'],code)
        self.assertEqual(result['tools'][0]['skill_version'],1)
        self.assertEqual(result['events'][0]['skill_id'],sid)
        self.assertFalse(result['events'][-1]['success'])

    def test_multi_scene_multiple_threads_legacy_idempotent(self):
        for scene in ('job', 'abroad', 'study', 'exam'):
            for _ in range(2): self.legacy(scene, 2)
        records.backfill_history()
        profile = self.get(f'users/{self.uid}/conversations')
        self.assertEqual(profile['total'], 8)
        self.assertEqual([r['conversations'] for r in profile['scenes']], [2]*4)
        listing = self.get(f'conversations?days=all&user_id={self.uid}')
        self.assertEqual(listing['total'], 8)
        self.assertEqual(listing['totals']['users'], 1)
        self.assertEqual(listing['totals']['turns'], 16)
        filtered = self.get(f'conversations?days=all&user_id={self.uid}&scene=study&skill=test-study')
        self.assertEqual(filtered['total'], 2)
        detail = self.get('conversations/' + listing['items'][0]['id'])
        self.assertEqual(len(detail['turns']), 2)
        self.assertEqual(detail['turns'][0]['status'], 'legacy')
        self.assertIsNone(detail['turns'][0]['duration_ms'])
        analytics = self.get(f'conversation-analytics?days=all&user_id={self.uid}')
        self.assertEqual(analytics['totals']['会话用户'], 1)
        self.assertEqual([s['users'] for s in analytics['scenes']], [1]*4)
        self.assertIsNone(analytics['items'][0]['success_rate'])

    def test_user_interaction_analytics_deduplicates_user_across_scenes(self):
        for scene in ('job', 'study'):
            self.legacy(scene, 2)
        overview = self.get('user-interaction-analytics?days=all')
        user = next(row for row in overview['items'] if row['id'] == self.uid)
        self.assertEqual(overview['behavior_funnel'][0]['users'],
                         sum(bool(row['active_current']) for row in overview['items']))
        self.assertEqual(sum(row['id'] == self.uid for row in overview['items']), 1)
        self.assertEqual(user['scenes'], ['job', 'study'])
        self.assertEqual(user['conversations'], 2)
        self.assertEqual(user['turns'], 4)
        self.assertGreaterEqual(overview['scenes'][0]['users'], 1)
        self.assertGreaterEqual(overview['scenes'][3]['users'], 1)
        # Scene is a cohort selector. Once selected, the person's detail keeps
        # interactions from every scene rather than silently truncating history.
        detail = self.get(f'user-interaction-analytics?days=all&user_id={self.uid}&scene=job')
        self.assertEqual(detail['items'][0]['scenes'], ['job', 'study'])
        self.assertEqual(detail['record_total'], 4)
        self.assertEqual(detail['behavior_funnel'][0]['users'], len(detail['items']))
        self.assertEqual([row['id'] for row in detail['behavior_funnel']],
                         ['active', 'conversation', 'skill', 'success'])
        self.assertTrue(all(left['users'] >= right['users'] for left, right in
                            zip(detail['behavior_funnel'], detail['behavior_funnel'][1:])))
        self.assertEqual(detail['behavior_funnel'][0]['filter'], 'active_current')
        filtered = self.get(f'user-interaction-analytics?days=all&user_id={self.uid}&record_kind=skill')
        self.assertEqual(filtered['record_total'], 4)
        matches_id = self.get('user-directory?q=' + self.uid)
        self.assertEqual(matches_id['items'][0]['id'], self.uid)
        email = self.get(f'users/{self.uid}/conversations')['user']['email']
        matches_email = self.get('user-directory?q=' + email)
        self.assertEqual(matches_email['items'][0]['email'], email)

    def test_user_funnel_uses_only_behavior_stages_and_supports_unassigned_scene(self):
        now = datetime.now(timezone.utc)
        users = {}

        def make_user_with_activity(name, activity_days_ago=()):
            uid = self.make_user()
            users[name] = uid
            if activity_days_ago:
                thread = db.create_thread(uid, name, 'study')
                for _ in activity_days_ago:
                    db.append_messages(thread, [{'role':'user','content':'问题'},
                                                {'role':'assistant','content':'回答'}])
                records.backfill_history(thread)
                with db._conn() as c:
                    turns = c.execute('SELECT id FROM conversation_turns WHERE thread_id=? ORDER BY started_at,id',
                                      (thread,)).fetchall()
                    self.assertEqual(len(turns), len(activity_days_ago))
                    for turn, days_ago in zip(turns, activity_days_ago):
                        stamp = (now - timedelta(days=days_ago)).isoformat()
                        c.execute('UPDATE conversation_turns SET started_at=? WHERE id=?', (stamp, turn['id']))
        make_user_with_activity('active-study', [1])
        login_only = self.make_user()
        users['login-only'] = login_only
        with db._conn() as c:
            c.execute('INSERT INTO login_events (id,user_id,created_at,user_agent) VALUES (?,?,?,?)',
                      ('login-only-test', login_only, now.isoformat(), 'test'))

        overview = self.get('user-interaction-analytics?days=30')
        self.assertEqual([row['id'] for row in overview['behavior_funnel']],
                         ['active', 'conversation', 'skill', 'success'])
        self.assertNotIn('lifecycle', json.dumps(overview))
        self.assertTrue(all(left['users'] >= right['users'] for left, right in
                            zip(overview['behavior_funnel'], overview['behavior_funnel'][1:])))
        for stage in overview['behavior_funnel']:
            filtered = [row for row in overview['items'] if row[stage['filter']]]
            self.assertEqual(len(filtered), stage['users'])
        unassigned = self.get('user-interaction-analytics?days=30&scene=none')
        self.assertTrue(any(row['id'] == login_only for row in unassigned['items']))
        login_records = self.get(f'user-interaction-analytics?days=30&user_id={login_only}&record_kind=entry')
        self.assertEqual(login_records['record_total'], 1)
        self.assertEqual(login_records['records'][0]['kind'], 'login')
        inactive = login_records['items'][0]
        self.assertEqual(inactive['effective_days'], 0)
        self.assertEqual(inactive['effective_weeks'], 0)
        self.assertEqual(inactive['scene_preferences'], [])
        self.assertEqual(inactive['skill_preferences'], [])
        self.assertIsNone(inactive['last_effective_at'])

    def test_usage_preferences_and_returns_use_actual_turns_and_shanghai_days(self):
        thread = db.create_thread(self.uid, '有效使用与回访', 'study')
        # These first two UTC dates are the same Shanghai Sunday. The next
        # two cross local midnight into Monday while retaining one UTC date.
        fixtures = [
            ('2026-11-14T18:00:00+00:00', 'study', 'ppt-outline'),
            ('2026-11-15T15:30:00+00:00', 'study', 'ppt-outline'),
            ('2026-11-15T16:30:00+00:00', 'job', 'resume-fix'),
            ('2026-11-15T17:00:00+00:00', 'study', ''),
            ('2026-10-01T12:00:00+00:00', 'exam', 'test-old'),
        ]
        for stamp, scene, sid in fixtures:
            turn = records.start_turn(thread, self.uid, scene, '实际提问', skill_id=sid)
            with db._conn() as c:
                c.execute("UPDATE conversation_turns SET started_at=?,status='success' WHERE id=?", (stamp, turn))
        # A recommendation and an empty placeholder must not add a used Skill,
        # an effective day, or a preferred scene.
        placeholder = records.start_turn(thread, self.uid, 'abroad', '')
        with db._conn() as c:
            c.execute("UPDATE conversation_turns SET started_at=?,status='success',messages=? WHERE id=?",
                      ('2026-11-17T00:00:00+00:00', json.dumps([{'role':'assistant','content':'推荐工具',
                       '_recommended':[{'skill_id':'ps-draft'}]}]), placeholder))
            c.execute('INSERT INTO login_events (id,user_id,created_at,user_agent) VALUES (?,?,?,?)',
                      (str(uuid.uuid4()), self.uid, '2026-11-17T02:00:00+00:00', 'test'))
        with patch('user_analytics.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
            detail = self.get(f'user-interaction-analytics?days=7&user_id={self.uid}&record_kind=effective')
            user = detail['items'][0]
            self.assertEqual(user['effective_days'], 2)
            self.assertEqual(user['effective_weeks'], 2)
            self.assertEqual(user['return_days'], 1)
            self.assertTrue(user['returned_in_period'])
            self.assertEqual(user['last_effective_at'], '2026-11-15T17:00:00+00:00')
            self.assertEqual([(r['scene'], r['turns']) for r in user['scene_preferences']], [('study', 3), ('job', 1)])
            self.assertEqual([(r['skill_id'], r['runs']) for r in user['skill_preferences']], [('ppt-outline', 2), ('resume-fix', 1)])
            self.assertEqual(detail['record_total'], 4)
            self.assertTrue(all(row['effective'] for row in detail['records']))
            # A scene filter selects users but keeps all their scene preferences.
            selected = self.get(f'user-interaction-analytics?days=7&user_id={self.uid}&scene=job')
            self.assertEqual(selected['items'][0]['scene_preferences'], user['scene_preferences'])
        executed = self.get(f'conversations?days=all&user_id={self.uid}&skill=ppt-outline&skill_scope=executed')
        self.assertEqual(executed['totals']['turns'], 2)
        self.assertEqual(executed['totals']['users'], 1)

    def test_failed_cancelled_reviews_permissions_and_delete(self):
        tid = db.create_thread(self.uid, '取消与失败', 'job')
        attempts = []
        for status in ('failed', 'cancelled', 'success'):
            turn = records.start_turn(tid, self.uid, 'job', '优化简历', 'run', 'resume-fix', fields={'resume':'测试简历','api_key':'private-key'})
            rec = records.Recorder(turn)
            rec.event({'type':'token','text':'已生成的部分'})
            rec.event({'type':'step','label':'生成结果','state':'running'})
            rec.finish(status, error='测试错误' if status == 'failed' else '')
            rec.finish(status)
            attempts.append(turn)
        with db._conn() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runs WHERE user_id=?', (self.uid,)).fetchone()[0], 2)
        detail = self.get('conversations/' + tid)
        self.assertEqual(len(detail['turns']), 3)
        self.assertNotIn('private-key', json.dumps(detail))
        self.assertTrue(all(t['duration_ms'] is not None for t in detail['turns']))
        endpoint = '/api/admin/conversation-turns/' + attempts[0] + '/review'
        payload = {'rating':'needs','category':'工具执行失败','status':'pending','note':'检查失败原因'}
        self.assertEqual(self.client.put(endpoint, headers=self.headers, json=payload).status_code, 403)
        reader = self.make_user()
        r = self.client.post('/api/admin/administrators', headers=self.admin, json={'user_id':reader,'role':'viewer'})
        self.assertEqual(r.status_code, 200, r.get_json())
        viewer = {'Authorization':'Bearer ' + auth.issue_token(reader)}
        self.assertEqual(self.client.put(endpoint, headers=viewer, json=payload).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/conversations/'+tid, headers=self.headers).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/conversations/'+tid).status_code, 401)
        self.assertEqual(self.client.put(endpoint, headers=self.admin, json=payload).status_code, 200)
        success_endpoint = '/api/admin/conversation-turns/' + attempts[2] + '/review'
        self.assertEqual(self.client.put(success_endpoint, headers=self.admin, json=payload).status_code, 200)
        interaction_filter = self.get(f'user-interaction-analytics?days=all&user_id={self.uid}&record_kind=failed')
        self.assertEqual({row['id'] for row in interaction_filter['records']}, {attempts[0], attempts[2]})
        self.assertEqual(interaction_filter['record_total'], 2)
        self.assertEqual(self.get(f'conversations?days=all&status=review&user_id={self.uid}')['total'], 1)
        stats = self.get(f'conversation-analytics?days=all&user_id={self.uid}')
        self.assertEqual(stats['items'][0]['failed'], 1)
        self.assertEqual(stats['items'][0]['cancelled'], 1)
        self.assertEqual(len(stats['pending']), 2)
        self.client.put(endpoint, headers=self.admin, json={**payload,'status':'resolved'})
        self.client.put(success_endpoint, headers=self.admin, json={**payload,'status':'resolved'})
        self.assertEqual(self.get(f'conversation-analytics?days=all&user_id={self.uid}')['pending'], [])
        self.assertEqual(len(self.get('conversations/'+tid)['turns'][0]['review_history']), 2)
        self.assertFalse(db.delete_thread(tid, reader))
        self.assertTrue(db.delete_thread(tid, self.uid))
        self.assertEqual(self.client.get('/api/admin/conversations/'+tid, headers=self.admin).status_code, 404)
        with db._conn() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM conversation_reviews WHERE turn_id=?',(attempts[0],)).fetchone()[0],0)

    def test_stream_success_regeneration_and_failure(self):
        from graph import agent
        events = [{'type':'token','text':'真实回答'}, {'type':'done','new_messages':[
            {'role':'user','content':'原始问题'}, {'role':'assistant','content':'真实回答'}], 'artifacts':[]}]
        def response(*args, **kwargs):
            yield from (json.dumps(e,ensure_ascii=False) for e in events)
        with patch.object(srv,'agent_ready',True), patch.object(agent,'run_turn_stream',side_effect=response):
            r = self.client.post('/api/chat/stream',headers=self.headers,json={'scene':'study','message':'原始问题'})
            chunks = [json.loads(s[6:]) for s in r.get_data(as_text=True).split('\n\n') if s.startswith('data: ')]
            self.assertEqual(chunks[-1]['type'],'done',chunks)
            self.assertTrue(chunks[-1].get('recommendation_id'))
            tid = chunks[-1]['thread_id']
            r = self.client.post('/api/chat/stream',headers=self.headers,json={'thread_id':tid,'regenerate':True})
            self.assertIn('"type": "done"',r.get_data(as_text=True))
        records.backfill_history(tid)
        detail = self.get('conversations/'+tid)
        self.assertEqual([t['kind'] for t in detail['turns']],['message','regenerate'])
        self.assertIsNotNone(detail['turns'][0].get('recommendation'))
        self.assertEqual(len(db.load_messages(tid)),2)
        def fail(*args,**kwargs):
            yield '{"type":"token","text":"部分内容"}'
            yield '{"type":"error","message":"模型失败"}'
        with patch.object(srv,'agent_ready',True), patch.object(agent,'run_turn_stream',side_effect=fail):
            r=self.client.post('/api/chat/stream',headers=self.headers,json={'thread_id':tid,'message':'失败问题'})
            r.get_data()
        self.assertEqual(self.get('conversations/'+tid)['turns'][-1]['status'],'failed')

    def test_background_new_chat_resume_and_cancel(self):
        from graph import agent
        entered, release = threading.Event(), threading.Event()
        def blocked(*args,**kwargs):
            entered.set()
            release.wait(5)
            yield '{"type":"token","text":"部分输出"}'
        with patch.object(srv,'agent_ready',True), patch.object(agent,'run_turn_stream',side_effect=blocked):
            r=self.client.post('/api/chat/stream',headers=self.headers,json={'scene':'exam','message':'稍后停止'},buffered=False)
            try:
                self.assertTrue(entered.wait(2))
                job=turn_jobs.running_new(self.uid,'exam')
                self.assertIsNotNone(job)
                thread=db.list_threads(self.uid)[0]['id']
                self.assertIs(turn_jobs.running_for_thread(thread,self.uid),job)
                self.assertEqual(self.client.get('/api/chat/live?thread_id='+thread,headers=self.headers).get_json()['job']['id'],job.id)
                self.assertEqual(self.client.get('/api/chat/live?scene=exam',headers=self.headers).get_json()['job']['id'],job.id)
                self.assertTrue(turn_jobs.cancel(job.id,self.uid))
            finally: release.set()
            r.get_data()
        self.assertEqual(self.get('conversations/'+thread)['turns'][0]['status'],'cancelled')

    def test_validation_and_pagination(self):
        for q in ('days=oops','scene=other','status=other','page=oops'):
            self.assertEqual(self.client.get('/api/admin/conversations?'+q,headers=self.admin).status_code,400)
        for _ in range(22): self.legacy()
        page=self.get(f'conversations?days=all&user_id={self.uid}&page=2')
        self.assertEqual(page['total'],22)
        self.assertEqual(len(page['items']),2)

    def test_autonomous_tool_event_is_visible_and_filterable(self):
        tid=db.create_thread(self.uid,'自动工具','study')
        turn=records.start_turn(tid,self.uid,'study','总结材料')
        rec=records.Recorder(turn)
        with patch('skill_retrieval.load_skills_from_frontend_data',return_value=[type('Skill',(),{'id':'pdf-summary','name':'PDF 与课件总结','scene':'study'})()]):
            rec.event({'type':'tool_start','name':'PDF 与课件总结'})
            rec.event({'type':'tool_done','name':'PDF 与课件总结','artifact':{'skill_id':'pdf-summary'}})
        rec.finish('success',[{'role':'user','content':'总结材料'},
                              {'role':'assistant','content':'已总结','_artifacts':[{'skill_id':'pdf-summary','output':'重点笔记'}]}])
        detail=self.get('conversations/'+tid)
        self.assertEqual(detail['turns'][0]['tools'][0]['output'],'重点笔记')
        self.assertEqual(self.get(f'conversations?days=all&skill=pdf-summary&user_id={self.uid}')['total'],1)


if __name__ == '__main__': unittest.main(verbosity=2)
