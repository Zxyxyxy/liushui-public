"""合流回归：新版工具管线、工作台与统一管理权限共同运行；临时库 + 模拟模型。"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_admin_commerce import srv, db, auth, admin_api
from graph import agent
import workspace_db


RESUME = '某大学 新闻传播 本科\n负责公众号运营，撰写推文，维护粉丝群'
DIAGNOSIS = json.dumps({
    'summary': '需要补充运营成果', 'problems': ['缺少数据'],
    'questions': [{'quote': '负责公众号运营，撰写推文，维护粉丝群', 'ask': '每周写几篇？'}],
}, ensure_ascii=False)


class UserAdminIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('owner@example.test', 'isolated-password-123')
        cls.client = srv.app.test_client()
        login = cls.client.post('/api/auth/login', json={
            'email': 'owner@example.test', 'password': 'isolated-password-123',
        }).get_json()
        cls.admin = {'Authorization': 'Bearer ' + login['token']}
        executor = SimpleNamespace(skill_prompts=dict.fromkeys(srv.skills_dict), model='offline-test')
        srv.skill_executor = executor
        agent.configure(executor, srv.skills_dict, srv.EXECUTABLE_FIELDS, srv.keyword_search)
        srv.agent_ready = True

    def setUp(self):
        import uuid
        self.user = db.register_user(str(uuid.uuid4()) + '@example.test', 'unused', 'test',
                                     db.create_invite_codes(1)[0])
        self.uid = self.user['id']
        self.headers = {'Authorization': 'Bearer ' + auth.issue_token(self.uid)}
        with db._conn() as c:
            c.execute('DELETE FROM skill_controls')
            c.execute('UPDATE scene_controls SET enabled=1')

    def configure_skill(self, sid, price, status='active'):
        response = self.client.patch('/api/admin/skills/' + sid, headers=self.admin, json={
            'status': status, 'credits': price, 'reason': '合流回归',
        })
        self.assertEqual(response.status_code, 200, response.get_json())

    def run_skill(self, sid, fields, **extra):
        response = self.client.post('/api/chat/stream', headers=self.headers, json={
            'scene': 'job', 'run_skill': {'skill_id': sid, 'fields': fields}, **extra,
        })
        events = [json.loads(line[6:]) for line in response.get_data(as_text=True).split('\n\n')
                  if line.startswith('data: ')]
        return response, events

    def test_free_diagnosis_then_admin_priced_rewrite_saved_to_workspace(self):
        self.configure_skill('resume-fix', 37)
        fields = {'resume_content': RESUME, 'target_role': '运营实习'}
        with patch.object(agent, '_call_json', return_value=DIAGNOSIS), \
                patch.object(agent.web_search, 'configured', return_value=False):
            response, events = self.run_skill('resume-fix', fields)
        self.assertEqual(response.status_code, 200)
        done = events[-1]
        self.assertEqual(done['type'], 'done', events)
        self.assertEqual(done['balance'], 200)
        diagnosis = done['artifacts'][0]
        self.assertEqual(diagnosis['credits'], 0)
        self.assertEqual(diagnosis['next']['skill_id'], 'resume-fix')

        fields['answers'] = '每周写 3 篇'
        with patch.object(agent, '_call_text', return_value='## 完整优化版简历\n每周撰写 3 篇推文'), \
                patch.object(agent.web_search, 'configured', return_value=False):
            _, events = self.run_skill('resume-fix', fields, thread_id=done['thread_id'])
        done = events[-1]
        self.assertEqual(done['type'], 'done', events)
        self.assertEqual(done['balance'], 163)
        self.assertEqual(done['artifacts'][0]['credits'], 37)
        outputs = self.client.get('/api/ws-outputs', headers=self.headers).get_json()['outputs']
        self.assertEqual(sorted(o['credits'] for o in outputs), [0, 37])
        self.assertTrue(all(o['thread_id'] == done['thread_id'] for o in outputs))
        transcript = self.client.get('/api/admin/conversations/' + done['thread_id'], headers=self.admin).get_json()
        self.assertEqual(len(transcript['turns']), 2)
        self.assertTrue(all(t['status'] == 'success' and t['coverage'] == 'complete' for t in transcript['turns']))
        self.assertEqual(sorted(r['credits'] for t in transcript['turns'] for r in t['runs']), [0, 37])
        self.assertEqual({r['output_id'] for t in transcript['turns'] for r in t['runs']}, {o['id'] for o in outputs})
        self.assertEqual(self.client.get('/api/ws-outputs/' + diagnosis['output_id'],
                                        headers=self.admin).status_code, 404)

    def test_jd_pipeline_uses_admin_price_and_invalid_input_refunds(self):
        self.configure_skill('jd-match', 29)
        fields = {'resume': '某大学 计算机本科\n使用 Python 开发接口',
                  'jd': '任职要求：\n1、本科及以上学历；\n2、熟悉 Python 开发。'}
        report = json.dumps({'overall': {'oneLine': '学历和技能符合'}, 'requirements': [
            {'requirement': '本科及以上学历', 'status': 'matched',
             'evidence': {'quote': '某大学 计算机本科', 'section': '教育'}},
            {'requirement': '熟悉 Python 开发', 'status': 'matched',
             'evidence': {'quote': '使用 Python 开发接口', 'section': '经历'}},
        ], 'meta': {'jdRequirementCount': 2}}, ensure_ascii=False)
        with patch.object(agent, '_call_json', return_value=report) as model, \
                patch.object(agent.web_search, 'configured', return_value=False):
            _, events = self.run_skill('jd-match', fields)
            self.assertEqual(events[-1]['type'], 'done', events)
            self.assertEqual(events[-1]['balance'], 171)
            self.assertEqual(events[-1]['artifacts'][0]['credits'], 29)
            model.reset_mock()
            _, events = self.run_skill('jd-match', {**fields, 'jd': '开发岗位'})
            self.assertEqual(events[-1]['type'], 'error', events)
            model.assert_not_called()
        self.assertEqual(db.get_balance(self.uid), 171)
        self.assertTrue(any(row['kind'] == 'refund' for row in db.list_ledger(self.uid)))

    def test_jd_decode_pipeline_uses_jd_only_and_saves_grounded_preparation_brief(self):
        self.configure_skill('jd-decode', 23)
        fields = {'jd': '岗位职责：\n1. 支持增长实验设计和效果复盘。\n2. 与产品、运营协作推进结论落地。\n任职要求：\n1. 熟悉 SQL 数据分析。'}
        decoded = json.dumps({
            'overview': {'roleSummary': '岗位围绕增长实验分析和协作落地开展工作。',
                         'interpretationNote': '仅根据 JD 职责与要求概括。',
                         'basisQuotes': ['支持增长实验设计和效果复盘', '与产品、运营协作推进结论落地']},
            'tasks': [
                {'task': '支持增长实验设计和复盘', 'jdQuote': '支持增长实验设计和效果复盘',
                 'interpretation': '准备增长实验案例。', 'certainty': '明确'},
                {'task': '跨团队推进结论落地', 'jdQuote': '与产品、运营协作推进结论落地',
                 'interpretation': '准备协作推进案例。', 'certainty': '明确'},
            ],
            'requirements': [{'requirement': 'SQL 数据分析', 'jdQuote': '熟悉 SQL 数据分析',
                              'whyItMatters': '需说明分析过程和口径。'}],
            'bonusItems': [],
            'questionsToConfirm': [{'question': '当前重点增长指标是什么？', 'why': '决定案例和指标准备重点。',
                                    'basisQuote': '支持增长实验设计和效果复盘'}],
            'preparationChecklist': [
                {'priority': 'P0', 'action': '整理增长实验案例', 'deliverable': '包含假设、指标和复盘的案例提纲',
                 'basisQuotes': ['支持增长实验设计和效果复盘']},
                {'priority': 'P0', 'action': '复习 SQL 分析过程', 'deliverable': '可解释数据提取与分析思路',
                 'basisQuotes': ['熟悉 SQL 数据分析']},
                {'priority': 'P1', 'action': '准备协作案例', 'deliverable': '说明协作对象、个人动作和落地结果',
                 'basisQuotes': ['与产品、运营协作推进结论落地']},
            ],
        }, ensure_ascii=False)
        with patch.object(agent, '_call_json', return_value=decoded), \
                patch.object(agent.web_search, 'configured', return_value=False):
            _, events = self.run_skill('jd-decode', fields)
        done = events[-1]
        self.assertEqual(done['type'], 'done', events)
        self.assertEqual(done['balance'], 177)
        self.assertEqual(done['artifacts'][0]['credits'], 23)
        self.assertIn('### 先准备什么', done['artifacts'][0]['output'])
        tool = next(s for s in self.client.get('/api/skills', headers=self.headers).get_json()['skills']
                    if s['id'] == 'jd-decode')
        self.assertTrue(tool['is_executable'])
        self.assertEqual([f['key'] for f in tool['fields']], ['jd'])

        with patch.object(agent, '_call_json', Mock(side_effect=AssertionError('不应调用模型'))):
            _, events = self.run_skill('jd-decode', {'jd': '增长分析岗'})
        self.assertEqual(events[-1]['type'], 'error', events)
        self.assertEqual(db.get_balance(self.uid), 177)

    def test_disabled_pipeline_skill_or_scene_never_calls_model_or_spends(self):
        for control in ('skill', 'scene'):
            with self.subTest(control=control):
                self.configure_skill('resume-fix', 37, 'inactive' if control == 'skill' else 'active')
                if control == 'scene':
                    response = self.client.patch('/api/admin/scenes', headers=self.admin,
                        json={'scene': 'job', 'enabled': False, 'reason': '合流回归'})
                    self.assertEqual(response.status_code, 200)
                with patch.object(agent, '_call_json', Mock(side_effect=AssertionError('不应调用模型'))):
                    response, events = self.run_skill('resume-fix', {
                        'resume_content': RESUME, 'target_role': '运营', 'answers': '每周 3 篇',
                    })
                self.assertEqual(response.status_code, 403)
                self.assertEqual(events[-1]['type'], 'error')
                self.assertEqual(db.get_balance(self.uid), 200)
                skills = self.client.get('/api/skills').get_json()['skills']
                self.assertNotIn('resume-fix', [s['id'] for s in skills])

    def test_legacy_agent_cannot_execute_disabled_dedicated_pipelines(self):
        # 底层 Agent 工具节点也必须检查停用状态，避免绕过表单入口。
        for sid, params in (
            ('resume-fix', {'resume_content': RESUME, 'target_role': '运营'}),
            ('jd-match', {'resume': RESUME, 'jd': '任职要求：\n1、本科学历；\n2、熟悉运营。'}),
        ):
            with self.subTest(skill=sid):
                self.configure_skill(sid, 37, 'inactive')
                with patch.object(agent, '_call_json', return_value=DIAGNOSIS) as model:
                    result = agent.tools_node({'messages': [{
                        'role': 'assistant', 'content': '', 'tool_calls': [{
                            'id': 'offline-call', 'type': 'function', 'function': {
                                'name': 'run_' + sid.replace('-', '_'),
                                'arguments': json.dumps(params, ensure_ascii=False),
                            },
                        }],
                    }]})
                model.assert_not_called()
                self.assertEqual(result['artifacts'], [])
                self.assertIn('暂停', result['messages'][0]['content'])

    def test_unbilled_legacy_http_chat_is_retired(self):
        with patch.object(agent, 'run_turn') as run:
            for headers in ({}, self.headers, self.admin):
                response = self.client.post('/api/chat', headers=headers, json={'message': '改简历'})
                self.assertEqual(response.status_code, 410)
                self.assertIn('/api/chat/stream', response.get_json()['error'])
            run.assert_not_called()
        self.assertEqual(db.get_balance(self.uid), 200)
        self.assertEqual(workspace_db.list_outputs(self.uid), [])

    def test_admin_token_keeps_user_workspace_and_pending_progress_isolated(self):
        grant = self.client.post('/api/admin/administrators', headers=self.admin,
            json={'user_id': self.uid, 'role': 'operator'})
        self.assertEqual(grant.status_code, 200)
        self.assertEqual(self.client.get('/api/admin/users', headers=self.headers).status_code, 200)
        for kind in ('job', 'abroad', 'exam', 'study'):
            response = self.client.post('/api/workspaces', headers=self.headers, json={'kind': kind})
            self.assertEqual(response.status_code, 200)
            ws_id = response.get_json()['id']
            self.assertEqual(self.client.get('/api/workspaces/' + ws_id, headers=self.admin).status_code, 404)
        ws_id = workspace_db.ensure_default(self.uid, 'job')
        target = self.client.post('/api/workspaces/' + ws_id + '/targets', headers=self.headers,
                                  json={'org': '测试公司', 'stage': 'applied'}).get_json()['target']
        items = [{'type': 'stage', 'ws': 'job', 'target_id': target['id'], 'stage': 'interview1'}]
        pid = workspace_db.add_pending(self.uid, None, 'offline-job', 'job', '测试公司约了一面', items, 'rule')
        url = '/api/progress/pending/' + pid
        self.assertNotIn(pid, [i['id'] for i in self.client.get('/api/progress/pending',
                                                             headers=self.admin).get_json()['items']])
        self.assertEqual(self.client.post(url, headers=self.admin,
                                         json={'action': 'apply', 'items': items}).status_code, 404)
        before = self.client.get('/api/workspaces/' + ws_id, headers=self.headers).get_json()['workspace']
        self.assertEqual(before['targets'][0]['stage'], 'applied')
        response = self.client.post(url, headers=self.headers, json={'action': 'apply', 'items': items})
        self.assertEqual(response.get_json()['stages'], 1)
        after = self.client.get('/api/workspaces/' + ws_id, headers=self.headers).get_json()['workspace']
        self.assertEqual(after['targets'][0]['stage'], 'interview1')
        self.assertEqual(self.client.post(url, headers=self.headers,
                                         json={'action': 'apply', 'items': items}).status_code, 404)


if __name__ == '__main__':
    unittest.main(verbosity=2)
