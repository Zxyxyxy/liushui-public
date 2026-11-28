"""面试问题生成：检查回答框架、真实性约束和追问上下文。"""
import ast
import base64
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flask import Flask, jsonify, request

import interview_q

from graph.agent import _tool_result_for_history
from graph import agent
from skill_executor import SkillExecutor


class InterviewQuestionSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 读取提示模板即可，不初始化 LLM 客户端、不产生外部调用。
        cls.prompt = SkillExecutor.__new__(SkillExecutor)._load_skill_prompts()["interview-q"]

    def test_prompt_requires_evidence_based_answer_frameworks_and_followups(self):
        for expected in (
            "回答框架",
            "简历依据",
            "JD 依据",
            "岗位推断",
            "[待补充：",
            "高概率面试题（10 题）",
            "岗位专业 / 情景题（5 题）",
            "可能追问",
            "不要要求用户重新提交已有简历和 JD",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.prompt)

        # SkillExecutor 用 str.format 填充简历和 JD；模板里的字面量不能误触发格式化。
        self.prompt.format(resume="测试简历", jd="测试 JD")

    def test_interview_result_keeps_more_followup_context_than_default(self):
        output = "问题与回答框架。" * 4000

        interview_context = _tool_result_for_history("interview-q", output)
        regular_context = _tool_result_for_history("self-intro", output)

        self.assertEqual(len(interview_context), 24000 + len("…（后文省略）"))
        self.assertEqual(len(regular_context), 6000 + len("…（后文省略）"))


class ReaderText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


class InterviewReportTests(unittest.TestCase):
    def setUp(self):
        self.renderer = interview_q.renderer()

    def test_every_answer_survives_with_all_question_groups(self):
        headings = ('高概率面试题', '岗位专业 / 情景题', '岗位类别常见题')
        counts = (10, 5, 4)
        chunks, answers = [], []
        for group, prefix, count in zip(headings, 'QSC', counts):
            chunks.append(f'## {group}')
            for number in range(1, count + 1):
                answer = f'{prefix}{number:02d} 的证据 <不执行> & 完整回答，结果待核实。'
                answers.append(answer)
                chunks.append(f'### {prefix}{number:02d}｜P0｜问题 {number}\n- **依据：**测试材料\n- **回答框架：**\n1. {answer}\n- **可能追问：**如何核实？')
        chunks.append('## 最后一个空模块')
        rendered = self.renderer.build('\n\n'.join(chunks))
        parsed = ReaderText()
        parsed.feed(rendered)
        for answer in answers:
            self.assertIn(answer, parsed.parts)
        self.assertEqual(rendered.count('<details class="question'), 19)
        self.assertEqual(rendered.count('<article class="panel"'), 4)
        self.assertIn('最后一个空模块', rendered)
        self.assertIn('class="answer-label"', rendered)

    def test_legacy_titles_and_deeper_headings_keep_content(self):
        source = '前言\n### 高概率面试题\n**题目 1｜P0｜说明贡献？**\n唯一证据。\n### 岗位类别常见题\n#### C01｜P1｜能力怎么样？\n##### 细节\n边界说明。'
        rendered = self.renderer.build(source)
        self.assertEqual(rendered.count('<details class="question'), 2)
        self.assertIn('<h4>细节</h4>', rendered)
        self.assertIn('唯一证据。', rendered)
        self.assertIn('边界说明。', rendered)
        self.assertIn('前言', rendered)

    def test_untrusted_content_cannot_run_and_fixed_script_has_csp_hash(self):
        rendered = self.renderer.build('## 常规内容\n<script>window.pwned=true</script>\n<img src=x onerror=alert(1)>\n&内容')
        self.assertEqual(rendered.count('<script>'), 1)
        self.assertNotIn('<img src=', rendered)
        self.assertIn('&lt;script&gt;', rendered)
        script = re.search(r'<script>([\s\S]*)</script>', rendered).group(1)
        sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{sha}'", rendered)
        self.assertNotRegex(rendered, r'<(?:script|link)[^>]+(?:src|href)=')

    def test_redaction_does_not_remove_following_answer_or_link_label(self):
        source = '姓名：李明\n邮箱：person@example.test\n电话：13800138000\n来源文件：李明简历.pdf\n来源：/Users/example/我的简历.pdf，保留这段回答。\n[项目复盘](https://example.test/private)支持了这个判断。\n成果：用户增加 20%，收入 2000 元。'
        sanitized = self.renderer.redact(source)
        for private in ('李明', 'person@example.test', '13800138000', '/Users/', '简历.pdf', 'https://'):
            self.assertNotIn(private, sanitized)
        for evidence in ('保留这段回答。', '项目复盘', '支持了这个判断。', '用户增加 20%', '收入 2000 元'):
            self.assertIn(evidence, sanitized)

    def test_header_masking_stops_before_employment_and_preserves_non_names(self):
        fields, names = interview_q.prepare_inputs({'resume': '个人简历\n李明\n13800138000\n教育经历\n北京大学\n工作经历\n腾讯\n产品设计', 'jd': '产品运营'})
        self.assertIn('李明', names)
        self.assertNotIn('李明', fields['resume'])
        for evidence in ('北京大学', '腾讯', '产品设计'):
            self.assertIn(evidence, fields['resume'])
        for first in ('北京', '腾讯', '产品运营'):
            with self.subTest(first=first):
                fields, _ = interview_q.prepare_inputs({'resume': f'{first}\n邮箱：person@example.test'})
                self.assertIn(first, fields['resume'])


class InterviewExecutionTests(unittest.TestCase):
    def setUp(self):
        self.executor = SkillExecutor.__new__(SkillExecutor)
        self.executor.skill_prompts = self.executor._load_skill_prompts()
        self.executor.client = Mock()
        self.executor.model, self.executor.llm_provider = 'offline-fixture', 'openai'
        self.available = patch('admin_api.skill_available', return_value=True)
        self.available.start()
        self.addCleanup(self.available.stop)

    def respond(self, output, reason='stop'):
        self.executor.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=output), finish_reason=reason)],
            usage=SimpleNamespace(total_tokens=1200))

    def test_interview_generates_redacted_markdown_and_html_together(self):
        self.respond('## 面试准备重点\n姓名：李明\n13800138000\n## 岗位类别常见题\n### C01｜P0｜能力怎么样？\n[待补充：真实作品]')
        result = self.executor.execute('interview-q', {'resume': '姓名：李明\n电话：13800138000\n项目：用户增长20%', 'jd': '内容运营'})
        self.assertTrue(result.success, result.error)
        call = self.executor.client.chat.completions.create.call_args.kwargs
        self.assertEqual(call['max_tokens'], 14000)
        for text in (call['messages'][1]['content'], result.output, result.extra['output_html']):
            self.assertNotIn('李明', text)
            self.assertNotIn('13800138000', text)
        self.assertIn('用户增长20%', call['messages'][1]['content'])
        self.assertEqual(result.extra['output_format'], 'html')
        self.assertIn('<details', result.extra['output_html'])
        self.assertIn('[待补充：真实作品]', result.output)

    def test_explicit_budget_and_model_truncation_are_not_hidden(self):
        self.respond('## 准备重点\n未完成', 'length')
        result = self.executor.execute('interview-q', {'resume': '经历', 'jd': '运营'}, max_tokens=1234)
        self.assertTrue(result.truncated)
        self.assertEqual(self.executor.client.chat.completions.create.call_args.kwargs['max_tokens'], 1234)
        self.assertIn('本次内容被模型截断', result.extra['output_html'])
        self.assertIn('本次内容被模型截断', result.output)
        self.assertIn('本次内容被模型截断', interview_q.build_html(result.output))

    def test_other_skills_keep_existing_unmask_behavior(self):
        self.executor.skill_prompts['test-plain'] = '{text}'
        self.respond('联系：〔手机号1〕')
        result = self.executor.execute('test-plain', {'text': '电话13800138000'})
        self.assertEqual(result.output, '联系：13800138000')
        self.assertIsNone(result.extra)
        self.assertEqual(self.executor.client.chat.completions.create.call_args.kwargs['max_tokens'], 8000)

    def test_form_stream_delivers_html_and_retains_redacted_followup_context(self):
        from skill_retrieval import load_skills_from_frontend_data
        skill = next(s for s in load_skills_from_frontend_data() if s.id == 'interview-q')
        resume = '姓名：李明\n电话：13800138000\n' + '真实项目说明。' * 300 + '末尾的项目证据'
        fields = {'resume': resume, 'jd': '内容运营岗位，基于真实材料分析'}
        self.respond('## 岗位类别常见题\n### C01｜P0｜能力怎么样？\n只使用真实证据。')
        with patch.multiple(agent, _executor=self.executor, _skills={'interview-q': skill},
                            _fields_map={'interview-q': [{'key': 'resume', 'label': '简历', 'required': True}, {'key': 'jd', 'label': 'JD', 'required': True}]}), \
                patch.object(agent, 'ready', return_value=True), \
                patch.object(agent.web_search, 'configured', return_value=False):
            events = [json.loads(e) for e in agent.run_skill_stream([], 'interview-q', fields, {'resume': ['李明简历.pdf']}, [{'id': 'file', 'name': '李明简历.pdf'}])]
        done = next(e for e in events if e['type'] == 'done')
        self.assertEqual(done['artifacts'][0]['output_format'], 'html')
        self.assertIn('<details', done['artifacts'][0]['output_html'])
        model_history, _ = agent._mask_all(done['new_messages'])
        serialized = json.dumps(model_history, ensure_ascii=False)
        for private in ('李明', '13800138000', '李明简历.pdf'):
            self.assertNotIn(private, serialized)
        self.assertIn('末尾的项目证据', serialized)


class InterviewExportTests(unittest.TestCase):
    def setUp(self):
        # Exercise the real route without importing server startup or opening a DB.
        source = Path(__file__).with_name('simple_server.py')
        function = next(n for n in ast.parse(source.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'ws_output_export')
        app = Flask('interview-export-test')
        app.testing = True
        self.user = Mock(return_value='owner')
        self.db = Mock()
        self.db.get_output.return_value = {'skill_id': 'interview-q', 'skill_name': '姓名：李明', 'output': '## 准备重点\n姓名：李明\n事实保留。', 'created_at': '2026-11-26'}
        namespace = {'app': app, 'jsonify': jsonify, 'request': request, '_ws_user': self.user,
                     'auth_required_response': lambda: (jsonify(success=False), 401), 'workspace_db': self.db,
                     'EXPORT_RESUME_SKILLS': set(), 'EXPORT_PRACTICE_SKILLS': {'interview-q'}}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
        self.client = app.test_client()

    def test_export_requires_login_and_owner_scoped_lookup(self):
        self.user.return_value = None
        self.assertEqual(self.client.get('/api/ws-outputs/one/export?format=html').status_code, 401)
        self.db.get_output.assert_not_called()
        self.user.return_value = 'owner'
        self.db.get_output.return_value = None
        self.assertEqual(self.client.get('/api/ws-outputs/one/export?format=html').status_code, 404)
        self.db.get_output.assert_called_with('owner', 'one')

    def test_export_returns_private_standalone_html_and_neutral_filename(self):
        response = self.client.get('/api/ws-outputs/one/export?format=html')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'text/html')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertIn('attachment;', response.headers['Content-Disposition'])
        self.assertIn('export.html', response.headers['Content-Disposition'])
        self.assertNotIn('李明', response.get_data(as_text=True))
        self.assertIn('事实保留。', response.get_data(as_text=True))

    def test_other_skill_cannot_request_interview_renderer(self):
        self.db.get_output.return_value['skill_id'] = 'self-intro'
        response = self.client.get('/api/ws-outputs/one/export?format=html')
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
