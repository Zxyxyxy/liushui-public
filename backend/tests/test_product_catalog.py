"""Offline catalog publishing checks against the public and management APIs."""
import unittest
from test_admin_commerce import srv, db, admin_api
import product_catalog
from skill_executor import SkillResult
from db import _conn
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
from skill_executor import SkillExecutor


class ProductCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('catalog-owner@example.test', 'isolated-password-123')
        cls.client = srv.app.test_client()
        login = cls.client.post('/api/auth/login', json={
            'email': 'catalog-owner@example.test', 'password': 'isolated-password-123'}).get_json()
        cls.owner = {'Authorization': 'Bearer ' + login['token']}

    def test_code_managed_skills_preserve_execution_and_publish_metadata(self):
        from graph import agent
        entries = self.client.get('/api/admin/catalog/skills', headers=self.owner).get_json()['items']
        for sid in ('jd-decode', 'interview-q', 'interview-review'):
            with self.subTest(skill=sid):
                entry = next(item for item in entries if item['id'] == sid)
                self.assertTrue(entry['code_managed'])
                base = srv.catalog_skill(sid)
                config = {**base, 'name': base['name'] + ' · 发布验证',
                          'revision': entry['revision'], 'version': entry['version']}
                altered = self.client.post('/api/admin/catalog/skills/draft', headers=self.owner,
                                           json={**config, 'prompt': '覆盖执行流程'})
                self.assertEqual(altered.status_code, 400, altered.get_json())
                saved = self.client.post('/api/admin/catalog/skills/draft', headers=self.owner, json=config)
                self.assertEqual(saved.status_code, 200, saved.get_json())
                revision = saved.get_json()['item']['revision']
                values = {field['key']: (field.get('options') or ['离线测试输入'])[0]
                          for field in base['fields']}
                result = SkillResult(success=True, output='离线验证通过', credits_used=0)
                executor = self.fake_executor()
                with patch.object(srv, 'skill_executor', executor), \
                        patch.object(agent, 'run_skill', return_value=result) as pipeline, \
                        patch.object(SkillExecutor, 'execute', return_value=result) as ordinary:
                    response = self.client.post(f'/api/admin/catalog/skills/{sid}/test',
                                                headers=self.owner, json={'input': values})
                    self.assertEqual(response.status_code, 200, response.get_json())
                    if sid == 'jd-decode':
                        pipeline.assert_called_once_with(sid, values)
                        ordinary.assert_not_called()
                    else:
                        ordinary.assert_called_once_with(sid, values)
                        pipeline.assert_not_called()
                submitted = self.client.post(f'/api/admin/catalog/skills/{sid}/submit',
                                             headers=self.owner, json={'revision': revision})
                self.assertEqual(submitted.status_code, 200, submitted.get_json())
                published = self.client.post(f'/api/admin/catalog/skills/{sid}/publish',
                                             headers=self.owner, json={'revision': submitted.get_json()['revision']})
                self.assertEqual(published.status_code, 200, published.get_json())
                self.assertEqual(srv.skills_dict[sid].name, config['name'])
                self.assertEqual(srv.EXECUTABLE_FIELDS[sid], product_catalog.validate_skill(base)['fields'])
                persisted = json.loads(product_catalog.skill_rows()[sid]['published'])
                self.assertEqual(persisted['prompt'], base['prompt'])
                restored = self.client.post(f'/api/admin/catalog/skills/{sid}/rollback',
                                            headers=self.owner, json={'version': entry['version']})
                self.assertEqual(restored.status_code, 200, restored.get_json())

    def test_unresolved_trial_cannot_be_submitted(self):
        item = self.import_md('trial-needs-review')
        executor = self.fake_executor()
        for status in ('needs_review', 'needs_input'):
            result = SkillResult(success=True, output='尚需确认', credits_used=0)
            result.extra = {'status': status}
            with self.subTest(status=status), patch.object(srv, 'skill_executor', executor), \
                    patch.object(SkillExecutor, 'execute', return_value=result):
                trial = self.client.post('/api/admin/catalog/skills/trial-needs-review/test',
                                         headers=self.owner, json={'input': {'goal': '离线测试'}})
                self.assertEqual(trial.status_code, 422, trial.get_json())
                submitted = self.client.post('/api/admin/catalog/skills/trial-needs-review/submit',
                                             headers=self.owner, json={'revision': item['revision']})
                self.assertEqual(submitted.status_code, 400, submitted.get_json())

    def test_document_preview_validation_and_stable_numbers(self):
        md = '---\nname: document-test\ndescription: 生成测试说明\nmetadata:\n  liushui-name: 文件测试\n---\n# 步骤\n输出 JSON {"ok": true}。'
        payload = {'filename':'SKILL.md','content':md,'scene':'study'}
        preview = self.client.post('/api/admin/catalog/skills/preview', headers=self.owner, json=payload)
        self.assertEqual(preview.status_code,200,preview.get_json())
        item=preview.get_json()['item']
        self.assertEqual(item['name'],'文件测试')
        self.assertNotIn('document-test', product_catalog.skill_rows())
        self.assertIn('{"ok": true}',item['prompt'].format(goal='输入材料'))
        saved=self.client.post('/api/admin/catalog/skills/draft',headers=self.owner,json=item).get_json()['item']
        self.assertRegex(saved['skill_code'],r'^SK-\d{6}$')
        changed=self.client.post('/api/admin/catalog/skills/draft',headers=self.owner,
            json={**saved,'name':'新名字','skill_code':'SK-999999'}).get_json()['item']
        self.assertEqual(changed['skill_code'],saved['skill_code'])
        product_catalog.init_tables()
        self.assertEqual(product_catalog.skill_rows()['document-test']['skill_code'],saved['skill_code'])
        self.assertEqual(self.client.post('/api/admin/catalog/skills/draft',headers=self.owner,json=item).status_code,400)
        for content in ('---\nname: bad\n---\nbody',
                        '---\nname: good-name\nname: duplicate\ndescription: text\n---\nbody',
                        '---\nname: test-skill\ndescription: !!python/object/apply:os.system [echo]\n---\nbody',
                        '---\nname: test-skill\ndescription: &a [*a]\n---\nbody'):
            response=self.client.post('/api/admin/catalog/skills/preview',headers=self.owner,json={**payload,'content':content})
            self.assertEqual(response.status_code,400,response.get_json())
        mismatch=self.client.post('/api/admin/catalog/skills/preview',headers=self.owner,
            json={**payload,'target_id':'other-skill'})
        self.assertEqual(mismatch.status_code,400)
        self.assertEqual(self.client.post('/api/admin/catalog/skills/preview',headers=self.owner,
            json={**payload,'content':'中'*50001}).status_code,400)
        codes=[r['skill_code'] for r in product_catalog.skill_rows().values()]
        self.assertEqual(len(codes),len(set(codes)))

    def test_scene_draft_revision_and_publish(self):
        original = next(x for x in self.client.get('/api/scenes').get_json()['items'] if x['id'] == 'study')
        draft = {**original, 'name': '学习提效测试', 'revision': original['revision']}
        saved = self.client.put('/api/admin/catalog/scenes/study/draft', headers=self.owner, json=draft)
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertEqual(next(x for x in self.client.get('/api/scenes').get_json()['items'] if x['id'] == 'study')['name'], original['name'])
        self.assertEqual(self.client.put('/api/admin/catalog/scenes/study/draft', headers=self.owner, json=draft).status_code, 400)
        rev = saved.get_json()['item']['revision']
        published = self.client.post('/api/admin/catalog/scenes/study/publish', headers=self.owner, json={'revision': rev})
        self.assertEqual(published.status_code, 200, published.get_json())
        self.assertEqual(next(x for x in self.client.get('/api/scenes').get_json()['items'] if x['id'] == 'study')['name'], '学习提效测试')
        old = original['version']
        restored = self.client.post('/api/admin/catalog/scenes/study/rollback', headers=self.owner, json={'version': old})
        self.assertEqual(restored.status_code, 200, restored.get_json())
        self.assertEqual(next(x for x in self.client.get('/api/scenes').get_json()['items'] if x['id'] == 'study')['name'], original['name'])

    def test_new_skill_draft_publish_links_and_status(self):
        config = {'id': 'catalog-test', 'name': '目录测试', 'promise': '验证上线链路', 'icon': '✨',
                  'scene': 'job', 'scenes': ['job', 'abroad'], 'credits': 5,
                  'tags': [], 'good_for': [], 'needs': [], 'sort': 10,
                  'fields': [{'key': 'goal', 'label': '目标', 'type': 'text', 'required': True}],
                  'prompt': '请完成：{goal}'}
        saved = self.client.post('/api/admin/catalog/skills/draft', headers=self.owner, json=config)
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertNotIn('catalog-test', [x['id'] for x in self.client.get('/api/skills').get_json()['skills']])
        row = product_catalog.skill_rows()['catalog-test']
        digest = hashlib.sha256(row['draft'].encode()).hexdigest()
        product_catalog.mark_tested('catalog-test', 'test-admin', digest,
                                    SkillResult(success=True, output='测试通过', credits_used=5), 1)
        rev = saved.get_json()['item']['revision']
        submitted = self.client.post('/api/admin/catalog/skills/catalog-test/submit', headers=self.owner, json={'revision': rev})
        self.assertEqual(submitted.status_code, 200, submitted.get_json())
        self.assertEqual(self.client.post('/api/admin/catalog/skills/catalog-test/publish', headers=self.owner, json={'revision': rev}).status_code, 400)
        rev = submitted.get_json()['revision']
        result = self.client.post('/api/admin/catalog/skills/catalog-test/publish', headers=self.owner, json={'revision': rev})
        self.assertEqual(result.status_code, 200, result.get_json())
        live = next(x for x in self.client.get('/api/skills').get_json()['skills'] if x['id'] == 'catalog-test')
        self.assertEqual(live['scenes'], ['job', 'abroad'])
        self.assertTrue(admin_api.skill_available('catalog-test', 'abroad'))
        self.assertFalse(admin_api.skill_available('catalog-test', 'exam'))
        self.assertEqual(self.client.patch('/api/admin/catalog/skills/catalog-test/status', headers=self.owner,
                                           json={'status': 'inactive', 'reason': 'test'}).status_code, 200)
        self.assertNotIn('catalog-test', [x['id'] for x in self.client.get('/api/skills').get_json()['skills']])
        self.assertEqual(self.client.patch('/api/admin/catalog/skills/catalog-test/status', headers=self.owner,
                                           json={'status': 'active', 'reason': 'test'}).status_code, 200)
        self.assertIn('catalog-test', [x['id'] for x in self.client.get('/api/skills').get_json()['skills']])
        links = self.client.get('/api/admin/catalog/scenes', headers=self.owner).get_json()['items']
        abroad = next(x for x in links if x['id'] == 'abroad')
        ids = [x['id'] for x in abroad['skills']]
        self.assertIn('catalog-test', ids)
        changed = self.client.put('/api/admin/catalog/scenes/abroad/skills', headers=self.owner,
                                  json={'skill_ids': [x for x in ids if x != 'catalog-test'], 'revision': abroad['revision']})
        self.assertEqual(changed.status_code, 200, changed.get_json())
        self.assertFalse(admin_api.skill_available('catalog-test', 'abroad'))
        self.assertTrue(admin_api.skill_available('catalog-test', 'job'))

    def fake_executor(self):
        executor=SkillExecutor.__new__(SkillExecutor)
        executor.skill_prompts={}; executor.model='offline'; executor.llm_provider='openai'
        executor.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(
            return_value=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='离线验收结果'),
                finish_reason='stop')],usage=SimpleNamespace(total_tokens=120))))))
        return executor

    def import_md(self, sid):
        response=self.client.post('/api/admin/catalog/skills/import',headers=self.owner,
            json={'filename':'SKILL.md','id':sid,'name':'离线验收工具','promise':'验证配置链路',
                  'scene':'job','content':'请输出 JSON 示例 {"ok": true}，回答用户需求。'})
        self.assertEqual(response.status_code,200,response.get_json())
        return response.get_json()['item']

    def trial_publish(self, sid, revision):
        trial=self.client.post(f'/api/admin/catalog/skills/{sid}/test',headers=self.owner,json={'input':{'goal':'测试需求'}})
        self.assertEqual(trial.status_code,200,trial.get_json())
        submit=self.client.post(f'/api/admin/catalog/skills/{sid}/submit',headers=self.owner,json={'revision':revision})
        self.assertEqual(submit.status_code,200,submit.get_json())
        result=self.client.post(f'/api/admin/catalog/skills/{sid}/publish',headers=self.owner,
                               json={'revision':submit.get_json()['revision']})
        self.assertEqual(result.status_code,200,result.get_json())

    def test_import_trial_execution_and_stale_scene_editor(self):
        from graph import agent
        item=self.import_md('trial-import')
        before=next(x for x in product_catalog.scenes() if x['id']=='job')
        balance=self.client.get('/api/credits',headers=self.owner).get_json()['balance']
        executor=self.fake_executor()
        with patch.object(srv,'skill_executor',executor):
            self.trial_publish(item['id'],item['revision'])
            prompt=executor.client.chat.completions.create.call_args.kwargs['messages'][-1]['content']
            self.assertIn('{"ok": true}',prompt)
            self.assertIn('测试需求',prompt)
            self.assertNotIn(item['id'],executor.skill_prompts)
            with agent.use_snapshot(agent.snapshot('job')):
                self.assertTrue(agent.run_skill(item['id'],{'goal':'实际执行'}).success)
            with agent.use_snapshot(agent.snapshot('exam')):
                self.assertFalse(agent.run_skill(item['id'],{'goal':'不可用'}).success)
            stale=self.client.put('/api/admin/catalog/scenes/job/skills',headers=self.owner,
                json={'skill_ids':[],'revision':before['revision']})
            self.assertEqual(stale.status_code,400)
        self.assertEqual(self.client.get('/api/credits',headers=self.owner).get_json()['balance'],balance)
        public=next(x for x in self.client.get('/api/skills').get_json()['skills'] if x['id']==item['id'])
        self.assertNotIn('prompt',public)
        # Same-ID JSON import creates a new draft, without changing the published name.
        row=product_catalog.skill_rows()[item['id']]
        payload={**json.loads(row['published']),'name':'尚未发布的名字','schema_version':1}
        response=self.client.post('/api/admin/catalog/skills/import',headers=self.owner,
            json={'filename':'config.json','content':json.dumps(payload),'revision':row['revision'],'version':row['version']})
        self.assertEqual(response.status_code,200,response.get_json())
        self.assertEqual(srv.skills_dict[item['id']].name,'离线验收工具')
        self.assertEqual(self.client.post('/api/admin/catalog/skills/import',headers=self.owner,
            json={'filename':'config.json','content':json.dumps(payload),'revision':row['revision'],'version':row['version']}).status_code,400)

    def test_failed_trial_revokes_success_and_reject_rollback(self):
        item=self.import_md('trial-failure'); sid=item['id']; executor=self.fake_executor()
        with patch.object(srv,'skill_executor',executor):
            endpoint=f'/api/admin/catalog/skills/{sid}/test'
            self.assertEqual(self.client.post(endpoint,headers=self.owner,json={'input':{}}).status_code,400)
            self.assertEqual(self.client.post(endpoint,headers=self.owner,json={'input':{'goal':'成功'}}).status_code,200)
            executor.client.chat.completions.create.side_effect=RuntimeError('offline failure')
            self.assertEqual(self.client.post(endpoint,headers=self.owner,json={'input':{'goal':'失败'}}).status_code,422)
            submit=f'/api/admin/catalog/skills/{sid}/submit'
            self.assertEqual(self.client.post(submit,headers=self.owner,json={'revision':item['revision']}).status_code,400)
            executor.client.chat.completions.create.side_effect=None
            self.assertEqual(self.client.post(endpoint,headers=self.owner,json={'input':{'goal':'重试'}}).status_code,200)
            rev=self.client.post(submit,headers=self.owner,json={'revision':item['revision']}).get_json()['revision']
            rejected=self.client.post(f'/api/admin/catalog/skills/{sid}/reject',headers=self.owner,json={'revision':rev,'reason':'需核验'})
            self.assertEqual(rejected.status_code,200)
            rev=rejected.get_json()['revision']
            self.assertEqual(self.client.post(f'/api/admin/catalog/skills/{sid}/publish',headers=self.owner,json={'revision':rev}).status_code,400)
            self.trial_publish(sid,rev)
            row=product_catalog.skill_rows()[sid]
            updated={**json.loads(row['published']),'name':'版本二','version':row['version'],'revision':row['revision']}
            saved=self.client.post('/api/admin/catalog/skills/draft',headers=self.owner,json=updated).get_json()['item']
            self.trial_publish(sid,saved['revision'])
            restored=self.client.post(f'/api/admin/catalog/skills/{sid}/rollback',headers=self.owner,json={'version':1})
            self.assertEqual(restored.status_code,200,restored.get_json())
            self.assertEqual(srv.skills_dict[sid].name,'离线验收工具')
            self.assertEqual(srv.skills_dict[sid].version,3)

    def test_secondary_scene_run_and_version_guard(self):
        from graph import agent
        item=self.import_md('trial-secondary'); sid=item['id']
        import commerce
        with _conn() as c: uid=c.execute('SELECT id FROM users WHERE email=?',('catalog-owner@example.test',)).fetchone()['id']
        commerce.grant(uid,50,'test credits','catalog-test-grant','gift')
        item['scenes']=['job','abroad']; item['credits']=5
        saved=self.client.post('/api/admin/catalog/skills/draft',headers=self.owner,json=item).get_json()['item']
        with patch.object(srv,'skill_executor',self.fake_executor()), patch.object(srv,'agent_ready',True):
            self.trial_publish(sid,saved['revision'])
            request={'scene':'abroad','run_skill':{'skill_id':sid,'fields':{'goal':{'text':'次场景测试','uploads':[]}},'version':0,'credits':5}}
            balance=self.client.get('/api/credits',headers=self.owner).get_json()['balance']
            stale=self.client.post('/api/chat/stream',headers=self.owner,json=request)
            self.assertEqual(stale.status_code,409)
            self.assertEqual(self.client.get('/api/credits',headers=self.owner).get_json()['balance'],balance)
            request['run_skill']['version']=1
            denied=self.client.post('/api/chat/stream',headers=self.owner,json={**request,'scene':'exam'})
            self.assertEqual(denied.status_code,403)
            with agent.use_snapshot(agent.snapshot('abroad')):
                self.assertTrue(agent.run_skill(sid,{'goal':'留学场景'}).success)
            completed=self.client.post('/api/chat/stream',headers=self.owner,json=request)
            stream=completed.get_data(as_text=True)
            events=[json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: ')]
            done=next((e for e in events if e.get('type')=='done'),None)
            self.assertIsNotNone(done,stream)
            started=next(e for e in events if e.get('type')=='tool_start')
            self.assertEqual(started['skill_code'],saved['skill_code'])
            self.assertEqual(started['skill_id'],sid)
            detail=self.client.get('/api/admin/conversations/'+done['thread_id'],headers=self.owner).get_json()
            tool=detail['turns'][0]['tools'][0]
            self.assertEqual(tool['skill_code'],saved['skill_code'])
            self.assertEqual(tool['skill_name'],'离线验收工具')
            self.assertEqual(tool['skill_version'],1)
            self.assertEqual(self.client.get('/api/credits',headers=self.owner).get_json()['balance'],balance-5)
            with _conn() as c:
                run=c.execute('SELECT scene,skill_version FROM runs WHERE skill_id=?',(sid,)).fetchone()
                self.assertEqual((run['scene'],run['skill_version']),('abroad',1))
            self.assertGreater(len(srv.load_messages(done['thread_id'])),0)
            snapshot=agent.snapshot('abroad')
            self.client.patch(f'/api/admin/catalog/skills/{sid}/status',headers=self.owner,json={'status':'inactive'})
            with agent.use_snapshot(snapshot):
                self.assertTrue(agent.run_skill(sid,{'goal':'已开始请求保持版本'}).success)
            with agent.use_snapshot(agent.snapshot('abroad')):
                self.assertFalse(agent.run_skill(sid,{'goal':'新请求不再可用'}).success)

    def test_viewer_cannot_write_catalog(self):
        import auth
        user = db.register_user('catalog-viewer@example.test', auth.hash_password('viewer-password-123'),
                                'viewer', db.create_invite_codes(1)[0])
        self.client.post('/api/admin/administrators', headers=self.owner,
                         json={'user_id': user['id'], 'role': 'viewer'})
        token = self.client.post('/api/auth/login', json={'email': 'catalog-viewer@example.test',
                                                         'password': 'viewer-password-123'}).get_json()['token']
        h = {'Authorization': 'Bearer ' + token}
        self.assertEqual(self.client.get('/api/admin/catalog/scenes', headers=h).status_code, 200)
        self.assertEqual(self.client.post('/api/admin/catalog/skills/draft', headers=h, json={}).status_code, 403)


if __name__ == '__main__':
    unittest.main()
