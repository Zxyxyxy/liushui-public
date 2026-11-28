"""Render the report first, followed by seven interview replay frames."""
from pathlib import Path
import re
import base64
import html
import json

ROOT = Path(__file__).resolve().parent
source = (ROOT / '模拟面试-三阶段演示.md').read_text()
sections = re.split(r'^## ', source, flags=re.M)
messages = {}
for section in sections:
    if not re.match(r'M0[123]｜', section):
        continue
    key = section[:3]
    turns = re.findall(r'\*\*([🎤🎓🧭][^\n]+)\*\*\n\n(.*?)(?=\n\*\*[🎤🎓🧭]|\Z)', section, re.S)
    messages[key] = [(label, re.sub(r'\n### [^\n]+\n?', '', body).strip()) for label, body in turns]
assert [len(messages[k]) for k in ('M01', 'M02', 'M03')] == [2, 6, 7]
annotations = json.loads((ROOT / 'annotations.json').read_text())
note_labels = {'good': '亮点', 'gap': '待补', 'tip': '建议'}
for n, note in enumerate(annotations['turns'], 1):
    note['id'] = f'annotation-{n}'
    assert messages[note['key']][note['turn']][1].count(note['quote']) == 1, note


def paras(text, notes=()):
    output = ''.join('<p>' + html.escape(p) + '</p>' for p in text.split('\n\n') if p.strip())
    for note in notes:
        quote = html.escape(note['quote'])
        label = html.escape(f'{note_labels[note["kind"]]}：{note["note"]}', quote=True)
        output = output.replace(quote, f'<mark class="text-annotation note-{note["kind"]}" title="{label}" aria-describedby="{note["id"]}">{quote}</mark>', 1)
    return output


def annotation_notes(page):
    notes = [n for n in annotations['turns'] if n['page'] == page]
    if not notes:
        return ''
    rows = ''.join(f'<p class="annotation-note note-{n["kind"]}" id="{n["id"]}"><b>{note_labels[n["kind"]]}</b><span>{html.escape(n["note"])}</span></p>' for n in notes)
    return f'<aside class="annotation-notes" aria-label="本页批注">{rows}</aside>'


def report_preview(crop):
    marks = []
    for note in annotations['report']:
        x, y, width, height = note['rect']
        style = f'left:{x / 1060 * 100:.4f}%;top:{y / 1068 * 100:.4f}%;width:{width / 1060 * 100:.4f}%;height:{height / 1068 * 100:.4f}%'
        label = html.escape(f'{note_labels[note["kind"]]}：{note["note"]}', quote=True)
        marks.append(f'<span class="report-mark note-{note["kind"]}" style="{style}" title="{label}" role="note" aria-label="{label}"></span>')
    caption = '<div class="report-annotation-notes"><span class="note-good"><b>亮点</b> 经历主线清楚</span><span class="note-gap"><b>待补</b> 个人动作与指标口径</span><span class="note-tip"><b>建议</b> 补证据后独立换题练习</span></div>'
    return f'<div class="report-annotated"><img class="report-crop" src="data:image/png;base64,{crop}" alt="三阶段反馈概览：自我介绍、实习深挖、业务场景与优先重练">{"".join(marks)}{caption}</div>'


def turn(key, i, role, label, extra=''):
    avatar = dict(ai='AI', student='我', coach='提示')[role]
    notes = [n for n in annotations['turns'] if n['key'] == key and n['turn'] == i]
    return f'<div class="turn {role} {extra}"><div class="speaker"><span class="avatar">{avatar}</span><span>{label}</span></div><div class="bubble">{paras(messages[key][i][1], notes)}</div></div>'


def context(text, title):
    return f'<div class="context"><span>{title}</span><p>{html.escape(text)}</p></div>'


def status(text, green=False):
    return f'<div class="status-line {"green" if green else ""}"><span class="dot"></span>{text}</div>'


crop = base64.b64encode((ROOT / '报告概览截图.png').read_bytes()).decode()
pages = [
    dict(title='先从自我介绍开始', sub='说清经历主线，让面试官找到继续聊的方向。', phase=0, state='M01 · 自我介绍', cls='intro', body=
         turn('M01', 0, 'ai', '面试官 · 主问题') + turn('M01', 1, 'student', '候选人 · 模拟回答') + status('下一步，沿刚才提到的实习继续深挖')),
    dict(title='顺着实习，问你具体做了什么', sub='从自我介绍里提到的 AI 生图工具切入。', phase=1, state='M02 · 实习主问题', cls='internship', body=
         turn('M02', 0, 'ai', '面试官 · 主问题') + turn('M02', 1, 'student', '候选人 · 模拟回答') + status('先听项目与职责，再选择追问点')),
    dict(title='从“做过”，追到动作和数据', sub='同一段实习，逐轮问清个人工作与成果含义。', phase=1, state='M02 · 两轮接续追问', cls='deep-dive', body=
         turn('M02', 2, 'ai', '面试官 · 追问 1') + turn('M02', 3, 'student', '候选人 · 模拟回答') + turn('M02', 4, 'ai', '面试官 · 追问 2') + turn('M02', 5, 'student', '候选人 · 模拟回答') + status('“+20%”来自简历自述，口径仍待本人核对')),
    dict(title='再换一道岗位业务场景题', sub='从已有产品经历，转到内容与商家咨询。', phase=2, state='M03 · 场景初答', cls='scenario', body=
         turn('M03', 0, 'ai', '面试官 · 主问题') + turn('M03', 1, 'student', '候选人 · 模拟回答') + status('题目数字为假设条件 · 此时尚未给提示')),
    dict(title='接住刚才的话，继续追问', sub='追问判断依据，候选人也可以卡住。', phase=2, state='M03 · 场景追问', cls='followup', body=
         context('200 个赞看起来不算少，我第一反应会觉得内容还可以，可能转化入口没有做好。', '候选人刚才说') + turn('M03', 2, 'ai', '面试官 · 追问') + turn('M03', 3, 'student', '候选人 · 请求暂停与提示') + status('收到“暂停”请求，进入辅导')),
    dict(title='卡住时，给一点提示再继续', sub='保留初答，只提示一个关键方向。', phase=2, state='M03 · 暂停辅导', cls='hint', body=
         context('先暂停一下，可以给我一点思路吗？先别直接给完整答案。', '候选人的请求') + turn('M03', 4, 'coach', '教练 · 提供一个提示') + '<div class="hint-map"><div><b>暂停</b><span>保留原回答</span></div><i>→</i><div class="active"><b>给方向</b><span>只提示关键缺口</span></div><i>→</i><div><b>再作答</b><span>标记提示后练习</span></div></div>' + status('结束反馈将初答与提示后表现分开记录', True)),
    dict(title='再答一次，仍然不用答得完美', sub='有调整，也保留还没想明白的部分。', phase=2, state='M03 · 提示后重答与收尾', cls='retry', body=
         turn('M03', 5, 'student', '候选人 · 提示后练习', 'assisted') + turn('M03', 6, 'ai', '面试官 · 收尾') + status('三阶段演示结束，接下来统一反馈', True)),
    dict(title='本场模拟面试总结报告', sub='', phase=3, state='', cls='feedback', body=
         '<div class="report-intro"><span class="file-icon">H</span><div><b>模拟面试 · 结束反馈</b></div><span class="report-badge">局部展示</span></div>' + report_preview(crop) + '<div class="report-features"><span>完整问答</span><span>逐题展开</span><span>全文阅读</span><span>打印 / PDF</span></div>'),
]
pages = [pages[-1], *pages[:-1]]
for page in pages:
    page['phase'] = 0 if page['cls'] == 'feedback' else page['phase'] + 1
    notes = annotation_notes(page['cls'])
    if notes:
        page['body'] = page['body'].replace('<div class="status-line ', notes + '<div class="status-line ', 1)
steps = ['面试报告', '自我介绍', '实习深挖', '业务场景']
legend = '<div class="annotation-key" aria-label="批注颜色图例"><span class="note-good"><i aria-hidden="true"></i>亮点</span><span class="note-gap"><i aria-hidden="true"></i>待补</span><span class="note-tip"><i aria-hidden="true"></i>建议</span></div>'
frames = []
for i, page in enumerate(pages, 1):
    rail = ''.join(f'<div class="step {"current" if n == page["phase"] else "done" if n < page["phase"] else ""}"><span>{n+1}</span>{s}</div>' for n, s in enumerate(steps))
    report = page['cls'] == 'feedback'
    subtitle = f'<p class="subtitle">{page["sub"]}</p>' if page['sub'] else ''
    state = f'<span>{page["state"]}</span>' if page['state'] else ''
    footer_note = '' if report else '<span>演示台词由 AI 编写，不代表用户真实作答</span>'
    frames.append(f'''<article class="frame" id="frame-{i}" aria-label="第{i}张：{page['title']}"><header class="page-header"><div class="meta"><span><b>EP04</b>面试 Skill 分享 3</span><span class="demo-badge">AI 自问自答演示</span></div><h1>{page['title']}</h1>{subtitle}</header><nav class="rail" aria-label="展示顺序">{rail}</nav><section class="stage"><div class="stage-header"><span class="stage-icon">{'报' if report else '面'}</span><div><b>{'练习报告' if report else '模拟面试'}</b>{state}</div><span class="replay-tag">{'真实页面截图' if report else '对话回放'}</span>{legend}</div><div class="stage-body {page['cls']}">{page['body']}</div></section><footer>{footer_note}<b>{i:02d} / 08</b></footer></article>''')
css = (ROOT / 'effects.css').read_text() + '''
.bubble{font-size:32px;line-height:1.7}.stage-body{gap:25px}.stage-body .status-line{font-size:21px}
footer b{margin-left:auto}
.intro .bubble,.internship .bubble{font-size:32px}.deep-dive{gap:18px;padding-top:25px}.deep-dive .bubble{font-size:28px;line-height:1.62}.deep-dive .bubble p+p{margin-top:14px}.deep-dive .turn{gap:8px}.deep-dive .student .bubble{padding:18px 24px}.deep-dive .speaker{font-size:19px}.deep-dive .ai .bubble{padding-top:8px;padding-bottom:8px}.deep-dive .status-line{padding-top:18px;font-size:19px}
.scenario .bubble{font-size:34px}.scenario .ai .bubble{font-size:31px}.followup .ai .bubble{font-size:34px}.retry .ai .bubble{font-size:28px}.retry .student .bubble{font-size:32px}.feedback{padding:24px 35px;gap:20px}.feedback .report-crop{width:82%;margin:0 auto}.feedback .report-features{padding-top:15px;font-size:20px}.step{gap:15px}.context p{font-size:26px}
'''
css += '\n' + (ROOT / 'annotations.css').read_text()
js = '''const frames=[...document.querySelectorAll('.frame')];const exporting=new URLSearchParams(location.search).has('export');let active=1;function fit(){document.documentElement.style.setProperty('--scale',exporting?1:Math.max(.15,Math.min((innerWidth-32)/1200,(innerHeight-100)/1600)));}function show(n){active=Math.max(1,Math.min(frames.length,n||1));frames.forEach((f,i)=>f.hidden=i!==active-1);document.querySelector('#position').textContent=active+' / '+frames.length;document.querySelector('#prev').disabled=active===1;document.querySelector('#next').disabled=active===frames.length;history.replaceState(null,'','#'+active);}document.body.classList.toggle('export',exporting);document.querySelector('#prev').onclick=()=>show(active-1);document.querySelector('#next').onclick=()=>show(active+1);addEventListener('hashchange',()=>show(Number(location.hash.slice(1))));addEventListener('resize',fit);document.addEventListener('keydown',e=>{if(e.key==='ArrowRight')show(active+1);if(e.key==='ArrowLeft')show(active-1);});fit();show(Number(location.hash.slice(1)));'''
output = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EP04｜三阶段面试效果图</title><style>{css}</style></head><body><main class="canvas"><div class="frames">{''.join(frames)}</div></main><div class="controls"><button id="prev">上一张</button><span id="position"></span><button id="next">下一张</button><a href="模拟面试-三阶段演示.html">完整演示报告</a></div><script>{js}</script></body></html>'''
(ROOT/'效果图预览.html').write_text(output)
print(ROOT/'效果图预览.html')
