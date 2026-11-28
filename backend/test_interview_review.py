"""Offline coverage of outcome routing, old inputs, reports and follow-up context."""
import ast
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flask import Flask, jsonify, request

import interview_review as review
from graph import agent
from skill_executor import SkillExecutor


def form_fields():
    tree = ast.parse(Path(__file__).with_name('simple_server.py').read_text())
    node = next(n for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == 'EXECUTABLE_FIELDS' for t in n.targets))
    return ast.literal_eval(next(value for key, value in zip(node.value.keys, node.value.values)
                                 if isinstance(key, ast.Constant) and key.value == 'interview-review'))


class ReviewExecutionTests(unittest.TestCase):
    def setUp(self):
        self.executor = SkillExecutor.__new__(SkillExecutor)
        self.executor.skill_prompts = self.executor._load_skill_prompts()
        self.executor.client = Mock()
        self.executor.model, self.executor.llm_provider = 'offline-fixture', 'openai'
        self.respond('## 本场复盘结论\n仅为离线测试。\n## 逐题分析\n### Q01｜问题\n- **待补：**数据口径未知。')
        available = patch('admin_api.skill_available', return_value=True)
        available.start()
        self.addCleanup(available.stop)

    def respond(self, content, finish='stop'):
        self.executor.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish)],
            usage=SimpleNamespace(total_tokens=1200))

    def execute(self, **extra):
        return self.executor.execute('interview-review', {'recall': '问题：怎么判断效果？\n回答思路：先看目标。',
                                                        'position': '内容运营', **extra})

    def prompt(self):
        return self.executor.client.chat.completions.create.call_args.kwargs['messages'][1]['content']

    def test_each_outcome_selects_only_its_branch(self):
        for value, expected in [('通过', '已通过'), ('挂了', '未通过'), ('等待结果', '等待结果或尚未告知结果')]:
            with self.subTest(value=value):
                result = self.execute(result=value, round='一面', next_round='周五业务面')
                self.assertTrue(result.success, result.error)
                selected = [line for line in self.prompt().splitlines() if line.startswith('当前分支：')]
                self.assertEqual(len(selected), 1)
                self.assertTrue(selected[0].startswith('当前分支：' + expected))
                self.assertIn('周五业务面', self.prompt())
                self.assertIn('面试轮次：一面', self.prompt())
                self.assertEqual(result.extra['output_format'], 'html')

    def test_legacy_input_and_form_placeholder_keep_result_unknown(self):
        for value in (None, '', '（未提供）'):
            with self.subTest(value=value):
                result = self.execute(result=value)
                self.assertTrue(result.success, result.error)
                self.assertIn('用户告知的结果：未提供', self.prompt())
                self.assertIn('当前分支：等待结果或尚未告知结果', self.prompt())

    def test_invalid_result_and_missing_recall_do_not_call_model(self):
        for extra in ({'result': '随便猜通过'}, {'recall': ''}, {'position': '（未提供）'}):
            with self.subTest(extra=extra):
                result = self.execute(**extra)
                self.assertFalse(result.success)
                self.assertEqual(result.credits_used, 0)
        self.executor.client.chat.completions.create.assert_not_called()

    def test_input_is_not_mutated_and_original_notes_survive(self):
        fields = {'position': '产品运营', 'recall': '原话 {保持花括号}：完成率 34%，不记得追问。'}
        saved = dict(fields)
        result = self.executor.execute('interview-review', fields)
        self.assertTrue(result.success, result.error)
        self.assertEqual(fields, saved)
        self.assertIn(saved['recall'], self.prompt())

    def test_identifiers_do_not_return_in_report(self):
        self.respond('## 本场复盘结论\n测试甲说留存率 20%。电话13800138000\n## 待补材料\n口径未知。')
        result = self.execute(resume='姓名：测试甲\n电话：13800138000', recall='测试甲说留存率 20%。')
        self.assertTrue(result.success, result.error)
        for text in (self.prompt(), result.output, result.extra['output_html']):
            self.assertNotIn('测试甲', text)
            self.assertNotIn('13800138000', text)
            self.assertIn('留存率 20%', text)

    def test_truncation_remains_visible_in_saved_markdown_and_html(self):
        self.respond('## 本场复盘结论\n尚未完成', finish='length')
        result = self.executor.execute('interview-review', {'recall': '记录', 'position': '运营'}, max_tokens=900)
        self.assertTrue(result.truncated)
        self.assertIn(review.renderer().TRUNCATION_NOTICE, result.output)
        self.assertIn(review.renderer().TRUNCATION_NOTICE, result.extra['output_html'])
        self.assertEqual(self.executor.client.chat.completions.create.call_args.kwargs['max_tokens'], 900)

    def test_real_form_schema_and_stream_keep_late_answer_for_followups(self):
        from skill_retrieval import load_skills_from_frontend_data
        fields = form_fields()
        skill = next(s for s in load_skills_from_frontend_data() if s.id == 'interview-review')
        result_field = next(f for f in fields if f['key'] == 'result')
        self.assertEqual(agent._field_schema(result_field)['enum'], ['已通过', '未通过', '等待结果'])
        long_recall = '问题回忆。' * 600 + '末尾真实回答证据'
        data = {'recall': long_recall, 'position': '运营', 'result': '已通过', 'round': '一面',
                'resume': '姓名：测试甲\n原始职责：内容分析'}
        with patch.multiple(agent, _executor=self.executor, _skills={'interview-review': skill},
                            _fields_map={'interview-review': fields}), \
                patch.object(agent, 'ready', return_value=True), \
                patch.object(agent.web_search, 'configured', return_value=False):
            events = [json.loads(e) for e in agent.run_skill_stream([], 'interview-review', data,
                      {'recall': ['测试甲的记录.md']}, [{'id': 'test', 'name': '测试甲的记录.md'}])]
        done = next(e for e in events if e['type'] == 'done')
        self.assertEqual(done['artifacts'][0]['output_format'], 'html')
        model_history, _ = agent._mask_all(done['new_messages'])
        serialized = json.dumps(model_history, ensure_ascii=False)
        self.assertIn('末尾真实回答证据', serialized)
        self.assertIn('已通过', serialized)
        self.assertNotIn('测试甲', serialized)
        long_report = '真实回答和分析。' * 1500
        self.assertEqual(agent._tool_result_for_history('interview-review', long_report), long_report)

    def test_form_invalid_outcome_returns_error_event(self):
        skill = SimpleNamespace(name='面试复盘')
        with patch.multiple(agent, _executor=self.executor, _skills={'interview-review': skill},
                            _fields_map={'interview-review': form_fields()}), patch.object(agent, 'ready', return_value=True):
            events = [json.loads(e) for e in agent.run_skill_stream([], 'interview-review',
                      {'recall': '问题', 'position': '运营', 'result': '意向不明确'}, {}, [])]
        self.assertEqual([e['type'] for e in events], ['error'])
        self.executor.client.chat.completions.create.assert_not_called()


class Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, text):
        self.parts.append(text)


class ReviewReportTests(unittest.TestCase):
    def test_complete_records_and_analysis_survive_with_safe_markup(self):
        answer = '仅记得播放 5000、点赞 200；<script>alert(1)</script>，不知道后续。'
        markdown = f'## 本场复盘结论\n离线测试\n## 面试问答记录\n### Q01｜怎么判断？\n{answer}\n## 逐题分析\n### Q01｜怎么判断？\n- **亮点：**提到了反馈指标。\n- **待补：**目标未知。\n- **调整建议：**先核实目标。\n## 下一轮准备\n### P01｜Q01 的延伸\n仅为预测。'
        output = review.build_html(markdown)
        reader = Reader()
        reader.feed(output)
        self.assertIn(answer, ''.join(reader.parts))
        self.assertEqual(output.count('<details class="question'), 2)
        self.assertEqual(output.count('<script>'), 1)
        self.assertNotIn('<script>alert(1)', output)
        for label in ('review-good', 'review-gap', 'review-tip'):
            self.assertIn('class="' + label + '"', output)
        self.assertIn(review.TITLE, output)

    def test_cli_outputs_redacted_pair_without_overwriting_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.md'
            source.write_text('## 面试问答记录\n项目鲸鱼提高留存 20%。\n## 本场复盘结论\n口径待核实。')
            original = source.read_bytes()
            output = root / 'review.html'
            command = [sys.executable, str(review.SKILL / 'scripts/render_report.py'), '--input', str(source),
                       '--output', str(output), '--redact', '项目鲸鱼']
            subprocess.run(command, check=True, capture_output=True)
            for path in (output, root / 'review-脱敏.md'):
                self.assertTrue(path.is_file())
                self.assertNotIn('项目鲸鱼', path.read_text())
                self.assertIn('提高留存 20%', path.read_text())
            self.assertEqual(source.read_bytes(), original)
            collision = subprocess.run(command[:command.index('--output')] + ['--output', str(source)], capture_output=True)
            self.assertNotEqual(collision.returncode, 0)
            self.assertEqual(source.read_bytes(), original)


class ReviewExportTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).with_name('simple_server.py')
        function = next(n for n in ast.parse(source.read_text()).body
                        if isinstance(n, ast.FunctionDef) and n.name == 'ws_output_export')
        app = Flask('review-export-test')
        app.testing = True
        self.user = Mock(return_value='owner')
        self.db = Mock()
        self.db.get_output.return_value = {'skill_id': 'interview-review', 'skill_name': '姓名：测试甲',
            'output': '## 本场复盘结论\n姓名：测试甲\n口径待核实。', 'created_at': '2026-11-27'}
        namespace = {'app': app, 'jsonify': jsonify, 'request': request, '_ws_user': self.user,
                     'auth_required_response': lambda: (jsonify(success=False), 401), 'workspace_db': self.db,
                     'EXPORT_RESUME_SKILLS': set(), 'EXPORT_PRACTICE_SKILLS': {'interview-q'}}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
        self.client = app.test_client()

    def test_saved_report_exports_html_and_redacted_markdown(self):
        response = self.client.get('/api/ws-outputs/review/export?format=html')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.mimetype.startswith('text/html'))
        self.assertIn(review.TITLE, response.get_data(as_text=True))
        self.assertNotIn('测试甲', response.get_data(as_text=True))
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        md = self.client.get('/api/ws-outputs/review/export?format=md').get_json()
        self.assertNotIn('测试甲', md['text'])
        self.assertEqual(md['filename'], review.TITLE)

    def test_export_checks_login_and_output_ownership(self):
        self.user.return_value = None
        self.assertEqual(self.client.get('/api/ws-outputs/review/export?format=html').status_code, 401)
        self.db.get_output.assert_not_called()
        self.user.return_value = 'owner'
        self.db.get_output.return_value = None
        self.assertEqual(self.client.get('/api/ws-outputs/review/export?format=html').status_code, 404)
        self.db.get_output.assert_called_with('owner', 'review')


if __name__ == '__main__':
    unittest.main()
