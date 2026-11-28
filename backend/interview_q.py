"""Shared prompt, privacy preparation and deterministic HTML for interview-q."""
from functools import lru_cache
import importlib.util
from pathlib import Path
import re

SKILL = Path(__file__).resolve().parents[1] / 'skills' / 'interview-q'


def load_prompt():
    return (SKILL / 'prompt.md').read_text(encoding='utf-8')


@lru_cache(maxsize=1)
def renderer():
    spec = importlib.util.spec_from_file_location('interview_report_renderer', SKILL / 'scripts' / 'render_report.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_inputs(fields):
    """Remove the personal header, without changing employment or project details."""
    fields = dict(fields)
    resume = str(fields.get('resume') or '')
    names = []
    # Only inspect the personal header, not the first company/school in a resume.
    header = []
    for line in resume.splitlines()[:8]:
        text = line.strip().strip('#* ')
        if re.match(r'^(教育|学习|工作|实习|项目|校园|个人技能|专业技能)', text):
            break
        if text and text not in ('简历', '个人简历', '个人信息', '基本信息', 'Resume', 'CV'):
            header.append(text)
        match = re.match(r'(?:姓名|Name)\s*[:：]\s*([^|｜\n]+)', text, re.I)
        if match:
            value = match[1].strip()
            if re.fullmatch(r'[\u4e00-\u9fff]{2,4}|[A-Za-z]+(?:[ -][A-Za-z]+){1,3}', value):
                names.append(value)
    # A bare name is inferred only at the top, with adjacent contact information.
    # This deliberately leaves ambiguous headers to the prompt/reviewer.
    if header and re.search(r'@|1[3-9]\d{9}|(?:电话|手机|邮箱|Phone|Email)\s*[:：]', '\n'.join(header), re.I):
        candidate = re.split(r'[|｜]', header[0])[0].strip()
        surnames = ('王李张刘陈杨黄赵吴周徐孙马朱胡郭何林高罗郑梁谢宋唐许韩冯邓曹彭曾萧田董袁潘于蒋蔡余杜叶程苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦傅方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤欧阳司徒上官诸葛')
        if re.fullmatch(r'[\u4e00-\u9fff]{2,4}', candidate) and candidate[0] in surnames and not any(word in candidate for word in ('公司', '大学', '学院', '信息', '简介', '求职', '产品', '运营', '北京', '上海', '广州', '深圳', '杭州', '香港', '腾讯', '百度', '字节')):
            names.append(candidate)
    return {key: renderer().redact(value, names) for key, value in fields.items()}, names


def sanitize_output(markdown, names=()):
    return renderer().redact(markdown, names)


def build_html(markdown, truncated=False):
    return renderer().build(markdown, truncated=truncated)
