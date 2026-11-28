"""Outcome-aware review of real interviews, backed by the distributable skill."""
from functools import lru_cache
import importlib.util
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / 'skills' / 'interview-review'
TITLE = '面试复盘与下一轮准备'
OPTIONAL_FIELDS = ('round', 'feedback', 'next_round', 'jd', 'resume')
_ALIASES = {
    '已通过': ('已通过', '通过', 'passed', 'pass'),
    '未通过': ('未通过', '不通过', '没通过', '挂了', '淘汰', 'failed', 'fail', 'rejected'),
    '等待结果': ('等待结果', '待结果', '待定', 'pending'),
    '未提供': ('', '未提供', '（未提供）', '未知', 'unknown'),
}


def normalize_result(value):
    raw = str(value or '').strip().lower()
    for result, aliases in _ALIASES.items():
        if raw in aliases:
            return result
    raise ValueError('面试结果请填写已通过、未通过或等待结果；尚未告知时可留空。')


def load_prompt(result='未提供'):
    branch = {'已通过': 'passed', '未通过': 'not-passed'}.get(normalize_result(result), 'pending')
    instructions = (SKILL / 'references' / (branch + '.md')).read_text(encoding='utf-8')
    return (SKILL / 'prompt.md').read_text(encoding='utf-8').replace('{branch_instructions}', instructions)


@lru_cache(maxsize=1)
def renderer():
    spec = importlib.util.spec_from_file_location('interview_review_renderer', SKILL / 'scripts' / 'render_report.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_inputs(fields):
    fields = dict(fields)
    for key, label in (('recall', '面试过程回忆'), ('position', '面试岗位')):
        if not str(fields.get(key) or '').strip() or fields[key] == '（未提供）':
            raise ValueError('缺少必需参数：' + label)
    fields['result'] = normalize_result(fields.get('result'))
    for key in OPTIONAL_FIELDS:
        fields[key] = str(fields.get(key) or '').strip() or '未提供'
    # Detect explicit identifiers across all materials so an unlabelled repeat of
    # the same name is masked in the recall as well as in the resume header.
    names = renderer().identifiers('\n'.join(str(value or '') for value in fields.values()))
    return {key: renderer().redact(value, names) for key, value in fields.items()}, names


def sanitize_output(markdown, names=()):
    return renderer().redact(markdown, names)


def build_html(markdown, truncated=False):
    return renderer().build(markdown, truncated=truncated)
