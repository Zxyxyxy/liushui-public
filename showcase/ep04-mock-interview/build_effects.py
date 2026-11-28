"""Create six replay frames from the approved transcript, with an actual report crop."""
from pathlib import Path
import base64
import html
import re

ROOT = Path(__file__).resolve().parent
source = (ROOT / '模拟面试-自问自答演示.md').read_text()
section = source.split('## M04｜', 1)[1].split('\n## M05｜', 1)[0]
turns = re.findall(r'\*\*([🎤🎓🧭][^\n]+)\*\*\n\n(.*?)(?=\n\*\*[🎤🎓🧭]|\Z)', section, re.S)
messages = []
for label, content in turns:
    content = re.sub(r'\n### [^\n]+\n?', '', content).strip()
    messages.append((label, content))
assert len(messages) == 7, len(messages)


def esc(v):
    return html.escape(v)


def paras(v):
    return ''.join('<p>' + esc(p) + '</p>' for p in v.split('\n\n') if p.strip())


def turn(i, role, label, extra=''):
    return f'<div class="turn {role} {extra}"><div class="speaker"><span class="avatar">{dict(ai="AI",student="我",coach="提示")[role]}</span><span>{label}</span></div><div class="bubble">{paras(messages[i][1])}</div></div>'


def context(text, title='上一轮'):
    return f'<div class="context"><span>{title}</span><p>{esc(text)}</p></div>'


crop = base64.b64encode((ROOT / '报告局部-M04.png').read_bytes()).decode()
pages = [
    dict(title='AI 先问，你再回答', subtitle='接上简历、JD 和题单，每次只推进一个问题。', state='M04 · 情景题', body=f'''
    <div class="setup"><p class="setup-label">本次练习岗位</p><h2>AI B2B 产品增长运营实习生</h2><div class="materials"><div><b>简历</b><span>AI 产品实习与个人项目经历</span></div><div><b>岗位 JD</b><span>内容运营、商家获客与转化</span></div><div><b>上一期题单</b><span>interview-q 的内容转化情景题</span></div></div></div>
    {turn(0,'ai','面试官 · 主问题','question-hero')}
    <div class="flow-note"><b>此时等候选人作答</b><p>回答提交后，再决定追问或换题。<br>暂不展示参考答案，也不提前点评。</p></div>'''),
    dict(title='先听完不完美的回答', subtitle='保留口语、犹豫和没想清楚的地方。', state='M04 · 独立作答', body=f'''
    {context(messages[0][1], '当前问题')}
    {turn(1,'student','候选人 · 模拟回答')}
    <div class="status-line"><span class="dot"></span>原回答完整保留 · 尚未接受提示</div>'''),
    dict(title='追问跟着刚才的回答走', subtitle='面试官继续问“依据”，候选人也可以卡住。', state='M04 · 第一次追问', body=f'''
    {context('200 个赞看起来不算少，我第一反应会觉得内容还可以，可能转化入口没有做好。', '候选人刚才说')}
    {turn(2,'ai','面试官 · 追问')}
    {turn(3,'student','候选人 · 请求暂停与提示')}
    <div class="status-line"><span class="dot"></span>收到“暂停”请求，进入辅导</div>'''),
    dict(title='卡住了，可以只要一点提示', subtitle='暂停模拟，先给方向，再让候选人自己组织答案。', state='M04 · 暂停辅导', body=f'''
    {context('先暂停一下，可以给我一点思路吗？先别直接给完整答案。', '候选人的请求')}
    {turn(4,'coach','教练 · 提供一个提示')}
    <div class="hint-map"><div><b>暂停</b><span>保留原回答</span></div><i>→</i><div class="active"><b>给方向</b><span>只提示关键缺口</span></div><i>→</i><div><b>再作答</b><span>标记提示后练习</span></div></div>
    <div class="flow-note"><b>提示不会覆盖初答</b><p>结束反馈会分别看独立作答与提示后的表现。</p></div>'''),
    dict(title='重答有进步，也仍有缺口', subtitle='给过提示的回答，单独标为“提示后练习”。', state='M04 · 提示后练习', body=f'''
    {turn(5,'student','候选人 · 提示后练习','assisted')}
    {turn(6,'ai','面试官 · 回到模拟')}
    <div class="status-line green"><span class="dot"></span>本题记录保留，接着进入下一题</div>'''),
    dict(title='结束后，看有依据的反馈', subtitle='完整问答与改进建议，整理成可回看的 HTML。', state='HTML 报告 · M04 局部', body=f'''
    <div class="report-intro"><span class="file-icon">H</span><div><b>模拟面试 · 结束反馈</b><p>下方为已生成 HTML 的实际截图</p></div><span class="report-badge">局部展示</span></div>
    <img class="report-crop" src="data:image/png;base64,{crop}" alt="M04 反馈：分开评价初答与提示后回答，列出下一轮重练建议">
    <div class="report-features"><span>完整问答</span><span>按题折叠</span><span>全文阅读</span><span>打印 / PDF</span></div>'''),
]
steps = ['提问', '回答', '追问', '提示', '重答', '反馈']
frames = []
for i, page in enumerate(pages):
    rail = ''.join(f'<div class="step {"current" if n == i else "done" if n < i else ""}"><span>{n + 1}</span>{s}</div>' for n, s in enumerate(steps))
    frames.append(f'''<article class="frame" id="frame-{i+1}" aria-label="第{i+1}张：{page['title']}">
    <header class="page-header"><div class="meta"><span><b>EP04</b>面试 Skill 分享 3</span><span class="demo-badge">AI 自问自答演示</span></div><h1>{page['title']}</h1><p class="subtitle">{page['subtitle']}</p></header>
    <nav class="rail" aria-label="演示顺序">{rail}</nav>
    <section class="stage"><div class="stage-header"><span class="stage-icon">{('面' if i < 5 else '报')}</span><div><b>{('模拟面试' if i < 5 else '练习报告')}</b><span>{page['state']}</span></div><span class="replay-tag">{('对话回放' if i < 5 else '真实页面截图')}</span></div><div class="stage-body scene-{i+1}">{page['body']}</div></section>
    <footer><span>演示台词由 AI 编写，不代表用户真实作答</span><b>{i+1:02d} / 06</b></footer></article>''')

css = (ROOT / 'effects.css').read_text()
js = '''const frames=[...document.querySelectorAll('.frame')];
const params=new URLSearchParams(location.search);const exporting=params.has('export');
let active=Math.max(1,Math.min(6,Number(location.hash.slice(1))||1));
function fit(){const scale=exporting?1:Math.min((innerWidth-32)/1200,(innerHeight-100)/1600);document.documentElement.style.setProperty('--scale',Math.max(.15,scale));}
function show(n){active=Math.max(1,Math.min(6,n));frames.forEach((f,i)=>f.hidden=i!==active-1);document.querySelector('#position').textContent=active+' / 6';document.querySelector('#prev').disabled=active===1;document.querySelector('#next').disabled=active===6;history.replaceState(null,'','#'+active);}
document.body.classList.toggle('export',exporting);document.querySelector('#prev').onclick=()=>show(active-1);document.querySelector('#next').onclick=()=>show(active+1);window.addEventListener('hashchange',()=>show(Number(location.hash.slice(1))||1));window.addEventListener('resize',fit);document.addEventListener('keydown',e=>{if(e.key==='ArrowRight')show(active+1);if(e.key==='ArrowLeft')show(active-1);});fit();show(active);'''
output = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EP04｜六张连续效果图</title><style>{css}</style></head><body><main class="canvas"><div class="frames">{''.join(frames)}</div></main><div class="controls"><button id="prev">上一张</button><span id="position"></span><button id="next">下一张</button><a href="模拟面试-自问自答演示.html#panel-4">完整演示报告</a></div><script>{js}</script></body></html>'''
(ROOT / '效果图预览.html').write_text(output)
# Store the exact source turns used so completeness can be audited separately.
(ROOT / '效果图-对话素材.md').write_text('# M04 效果图对话素材\n\nAI 自问自答演示。下列台词逐段沿用已确认演示稿。\n\n'+'\n\n'.join('## '+label+'\n\n'+content for label,content in messages))
print(ROOT / '效果图预览.html')
