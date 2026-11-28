"""每日汇总接口契约：摘取实际路由 + 临时手造库；不导入服务入口、不读 .env。"""
import ast
from pathlib import Path
import sys
import tempfile
import unittest

from flask import Flask, jsonify, request

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
import db
import workspace_db as W


class ProgressReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='liushui-progress-test-')
        self.previous_db = db.DB_PATH
        db.DB_PATH = Path(self.temp.name) / 'test.db'
        db.init_db()
        W.init_tables()
        app = Flask(__name__)
        namespace = {
            'app': app, 'request': request, 'jsonify': jsonify, 'workspace_db': W,
            '_ws_user': lambda: request.headers.get('X-Test-User'),
            '_ws_body': lambda: request.get_json(silent=True) or {},
            'auth_required_response': lambda: (jsonify(success=False), 401),
        }
        tree = ast.parse((BACKEND / 'simple_server.py').read_text())
        names = {'progress_pending', 'progress_pending_close', '_thread_summary'}
        routes = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
        exec(compile(routes, str(BACKEND / 'simple_server.py'), 'exec'), namespace)
        self.client = app.test_client()
        self.headers = {'X-Test-User': 'user-a'}

    def tearDown(self):
        db.DB_PATH = self.previous_db
        self.temp.cleanup()

    def add(self, uid='user-a', thread='thread-a', scene='job', items=None):
        return W.add_pending(uid, thread, '', scene, '测试原话', items or [
            {'type': 'target', 'ws': scene, 'org': '手造公司' if scene == 'job' else '手造大学', 'role': '测试岗位', 'quote': '测试原话'},
            {'type': 'todo', 'ws': scene, 'text': '测试待办', 'due': '2026-11-20', 'quote': '测试原话'},
        ], 'rule')

    def get(self, query=''):
        return self.client.get('/api/progress/pending' + query, headers=self.headers).get_json()['items']

    def post(self, pid, body, headers=None):
        return self.client.post('/api/progress/pending/' + pid, headers=headers or self.headers, json=body)

    def assert_no_workspace(self):
        # list_workspaces 本身会创建默认工作台，检查无写入必须直接读表。
        with db._conn() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM workspaces').fetchone()[0], 0)

    def test_read_only_user_scope_and_thread_filter(self):
        p1 = self.add()
        p2 = self.add(thread='thread-b', scene='abroad')
        self.add(uid='user-b')
        self.assertEqual({r['id'] for r in self.get()}, {p1, p2})
        self.assertEqual([r['id'] for r in self.get('?thread_id=thread-b')], [p2])
        self.assert_no_workspace()
        self.assertEqual(self.client.get('/api/progress/pending').status_code, 401)

    def test_selected_items_and_edited_date_only(self):
        pid = self.add()
        item = self.get()[0]['items'][1]
        item['due'] = '2026-11-25'
        response = self.post(pid, {'action': 'apply', 'items': [item]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['targets'], 0)
        self.assertEqual(response.get_json()['todos'], 1)
        ws = W.get_workspace('user-a', W.find_workspace('user-a', 'job'))
        self.assertEqual(ws['targets'], [])
        self.assertEqual(ws['todos'][0]['due'], '2026-11-25')
        self.assertEqual(self.get(), [])
        self.assertEqual(self.post(pid, {'action': 'apply', 'items': [item]}).status_code, 404)
        self.assertEqual(len(W.get_workspace('user-a', ws['id'])['todos']), 1)

    def test_dismiss_does_not_write_workspace_and_other_user_cannot_close(self):
        pid = self.add()
        self.assertEqual(self.post(pid, {'action': 'dismiss'}, {'X-Test-User': 'user-b'}).status_code, 404)
        self.assertEqual(len(self.get()), 1)
        self.assertEqual(self.post(pid, {'action': 'dismiss'}).status_code, 200)
        self.assertEqual(self.get(), [])
        self.assert_no_workspace()

    def test_job_and_abroad_keep_their_destinations(self):
        job = self.add()
        abroad = self.add(scene='abroad')
        for row in self.get():
            self.assertEqual(self.post(row['id'], {'action': 'apply', 'items': row['items']}).status_code, 200)
        self.assertNotEqual(job, abroad)
        for kind in ['job', 'abroad']:
            ws = W.get_workspace('user-a', W.find_workspace('user-a', kind))
            self.assertEqual(len(ws['targets']), 1)
            # 新留学申请会自动附带 5 条材料清单，独立核对所选待办。
            self.assertEqual(len([t for t in ws['todos'] if t['text'] == '测试待办']), 1)

    def test_invalid_payload_keeps_pending(self):
        pid = self.add()
        self.assertEqual(self.post(pid, {'action': 'apply', 'items': 'bad'}).status_code, 400)
        self.assertEqual(len(self.get()), 1)

    def test_thirty_group_window_can_be_drained(self):
        for _ in range(32):
            self.add()
        self.assertEqual(len(self.get()), 30)
        for row in self.get():
            self.assertEqual(self.post(row['id'], {'action': 'dismiss'}).status_code, 200)
        self.assertEqual(len(self.get()), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
