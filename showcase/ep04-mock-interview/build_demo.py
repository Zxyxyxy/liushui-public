"""Build the local EP04 transcript preview. Does not implement a live interview."""
from pathlib import Path
import base64
import hashlib
import html
import re

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parents[1] / 'skills/interview-q/assets'
SOURCE = ROOT / '模拟面试-自问自答演示.md'


def inline(value):
    value = html.escape(value)
    value = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', value)
    return re.sub(r'`(.+?)`', r'<code>\1</code>', value)


def prose(lines):
    output, role, list_type = [], None, None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        label = re.fullmatch(r'\*\*([🎤🎓🧭].+)\*\*', line)
        item = re.match(r'^(?:- |(\d+)\. )(.+)', line)
        new_list = ('ol' if item[1] else 'ul') if item else None
        if new_list != list_type:
            if list_type:
                output.append(f'</{list_type}>')
            if new_list:
                output.append(f'<{new_list}>')
            list_type = new_list
        if label:
            if role:
                output.append('</div>')
            role = 'interviewer' if label[1].startswith('🎤') else 'candidate' if label[1].startswith('🎓') else 'coach'
            if '提示后练习' in label[1]:
                role += ' assisted'
            output.append(f'<div class="turn {role}"><p class="role">{inline(label[1])}</p>')
        elif item:
            output.append(f'<li>{inline(item[2])}</li>')
        else:
            cls = 'source-note' if line.startswith('**本题来源：**') else ''
            output.append(f'<p class="{cls}">{inline(line)}</p>')
    if list_type:
        output.append(f'</{list_type}>')
    if role:
        output.append('</div>')
    return '\n'.join(output)


def subgroups(lines):
    groups = [(None, [])]
    for line in lines:
        if line.startswith('### '):
            groups.append((line[4:], []))
        else:
            groups[-1][1].append(line)
    output = []
    for title, body in groups:
        if title:
            output.append(f'<details class="question"><summary><h3>{inline(title)}</h3><span class="chevron" aria-hidden="true"></span></summary><div class="answer">{prose(body)}</div></details>')
        else:
            output.append(prose(body))
    return '\n'.join(output), len(groups) - 1


def build():
    sections = []
    for line in SOURCE.read_text().splitlines():
        if line.startswith('## '):
            sections.append((line[3:], []))
        elif sections:
            sections[-1][1].append(line)
    nav_labels = ['本轮说明', '介绍与岗位匹配', '内容运营能力', '商家需求与取舍', '互动到咨询', '首次联系商家', '协作与资源取舍', '反问与结束', '结束反馈', '回答改进', '下一轮练习']
    markers = ['说明', 'M01', 'M02', 'M03', 'M04', 'M05', 'M06', '反问', '反馈', '改进', '重练']
    nav, panels = [], []
    for i, ((title, lines), label, marker) in enumerate(zip(sections, nav_labels, markers)):
        content, count = subgroups(lines)
        expand = '<button type="button" class="expand-button" data-expand>展开本组全部</button>' if count else ''
        separator = ' nav-divider' if i in (1, 8) else ''
        nav.append(f'<a class="nav-link{separator}" href="#panel-{i}" data-panel="panel-{i}"><span class="nav-marker">{marker}</span><span>{label}</span></a>')
        panels.append(f'<article class="panel" id="panel-{i}" aria-labelledby="heading-{i}"><div class="panel-context">AI 自问自答演示<span>非本人作答</span></div><div class="panel-heading"><h2 id="heading-{i}" tabindex="-1">{inline(title)}</h2>{expand}</div><div class="panel-content">{content}</div></article>')
    css = (ASSETS / 'report.css').read_text() + '\n' + (ROOT / 'demo.css').read_text()
    js = (ASSETS / 'report.js').read_text()
    script_hash = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    csp = f"default-src 'none'; script-src 'sha256-{script_hash}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; connect-src 'none'"
    output = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{csp}"><title>EP04 · 模拟面试｜自问自答演示</title><style>{css}</style></head><body>
<a class="skip-link" href="#reader">跳转到正文</a>
<header class="topbar"><div class="topbar-inner"><div class="title-group"><div class="page-mark" aria-hidden="true">面试<span>04</span></div><div><h1>练一场真面试</h1><p class="subtitle">AI B2B 产品增长运营 · 自问自答演示</p></div></div><div class="top-actions"><button type="button" id="print">打印 / 保存 PDF</button><button type="button" id="mode" class="mode-button" aria-pressed="false">阅读全文</button></div></div></header>
<div class="workspace"><aside class="sidebar"><p class="nav-caption">面试记录与反馈</p><nav class="nav-list" aria-label="阅读目录">{''.join(nav)}</nav><p class="sidebar-note">6 道主问题 · 7 次追问<br>含暂停提示与提示后练习<br><br>此页展示已生成的对话。<br>AI 台词不代表本人真实回答。</p></aside>
<main class="reader" id="reader"><div class="reader-status"><span id="chapter-label">按模块阅读</span><span class="status-hint">原回答保留 · 追问可展开</span></div>{''.join(panels)}<div class="reader-footer"><button type="button" id="previous">上一模块</button><span id="position" aria-live="polite"></span><button type="button" id="next">下一模块</button></div></main></div><script>{js}</script></body></html>'''
    target = ROOT / '模拟面试-自问自答演示.html'
    target.write_text(output)
    print(target)


if __name__ == '__main__':
    build()
