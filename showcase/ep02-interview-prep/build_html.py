from pathlib import Path
import html
import json
import re
import hashlib

ROOT = Path(__file__).resolve().parent
original_source = (ROOT / '面试准备-原文.md').read_text(encoding='utf-8')
supplement = (ROOT / '岗位类别常见题.md').read_text(encoding='utf-8')
source = original_source + '\n\n' + supplement
expected = []


def inline(text):
    text = html.escape(text)
    return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)


def block(text, tag='p', extra=''):
    index = len(expected)
    expected.append(re.sub(r'\*\*(.+?)\*\*', r'\1', text))
    return f'<{tag} data-source="{index}" {extra}>{inline(text)}</{tag}>'


def prose(md):
    lines = md.strip().splitlines()
    result = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line == '---':
            result.append('<hr>')
            index += 1
            continue
        ordered = re.match(r'^\d+\. (.+)', line)
        unordered = re.match(r'^- (.+)', line)
        if ordered or unordered:
            tag = 'ol' if ordered else 'ul'
            pattern = r'^\d+\. (.+)' if ordered else r'^- (.+)'
            items = []
            while index < len(lines):
                match = re.match(pattern, lines[index].strip())
                if not match:
                    break
                items.append(block(match.group(1), 'li'))
                index += 1
            result.append(f'<{tag}>' + ''.join(items) + f'</{tag}>')
            continue
        text = line
        index += 1
        while index < len(lines) and lines[index].strip() and not re.match(r'^(?:---|\d+\. |\- )', lines[index].strip()):
            # A hard line break only affects layout, not the underlying text.
            text += '\n' + lines[index].strip()
            index += 1
        class_name = ''
        if re.match(r'^\*\*\d{2}｜', text):
            class_name = 'class="item-lead"'
        elif text.startswith('**🧭'):
            class_name = 'class="answer-label"'
        elif text.startswith('**🪝'):
            class_name = 'class="follow-label"'
        elif text.startswith('**📌') or text.startswith('**🔍'):
            class_name = 'class="evidence"'
        result.append(block(text, extra=class_name))
    return '\n'.join(result)


sections = re.split(r'^## (.+)$', source, flags=re.M)
preface = sections[0].strip()
panels = []
nav = []
question_groups = []

for section_index in range(1, len(sections), 2):
    panel_index = (section_index - 1) // 2
    title, body = sections[section_index], sections[section_index + 1]
    panel_id = f'panel-{panel_index}'
    intro = prose(preface) if panel_index == 0 else ''
    heading = block(title, 'h2', 'tabindex="-1"')
    questions = re.split(r'^### (.+)$', body, flags=re.M)
    content = prose(questions[0])
    question_count = 0
    for question_index in range(1, len(questions), 2):
        question_count += 1
        question_title = questions[question_index]
        question_body = questions[question_index + 1].strip()
        if question_body.endswith('---'):
            question_body = question_body[:-3].strip()
        priority = 'p0' if 'P0｜' in question_title else 'p1'
        question_id = f'{panel_id}-q{question_count}'
        question_heading = block(question_title, 'h3')
        content += f'''<details class="question {priority}" id="{question_id}">
<summary>{question_heading}<span class="chevron" aria-hidden="true"></span></summary>
<div class="answer">{prose(question_body)}</div>
</details>'''
    if panel_index in (2, 5, 6):
        content = '<div class="reading-list">' + content + '</div>'
    tool = ''
    if question_count:
        tool = '<button type="button" class="expand-button" data-expand>展开本组全部</button>'
    panels.append(f'''<article class="panel" id="{panel_id}" aria-labelledby="nav-{panel_index}">
{intro}<div class="panel-heading">{heading}{tool}</div>
<div class="panel-content">{content}</div></article>''')
    short_title = re.sub(r'^\S+\s+(?:\d+\.\s*)?', '', title)
    icon = title.split()[0]
    count = f'<span class="nav-count">{question_count} 题</span>' if question_count else ''
    if question_count:
        group_label = short_title.replace('高概率面试题', '高概率题').replace('岗位专业 / 情景题', '情景题').replace('岗位类别常见题', '类别常见题')
        question_groups.append(f'{question_count} 道{group_label}')
    nav.append(f'<a href="#{panel_id}" id="nav-{panel_index}" class="nav-link" data-panel="{panel_id}"><span class="nav-icon" aria-hidden="true">{icon}</span><span>{short_title}</span>{count}</a>')

reading_order = list(range(1, len(panels)))
reading_order.insert(4, reading_order.pop())
reading_nav = ''.join(nav[i] for i in reading_order)
reading_panels = panels[0] + ''.join(panels[i] for i in reading_order)
summary_hint = ' + '.join(question_groups)

css = r'''
:root{--paper:#fff;--canvas:#f2f5fa;--ink:#1d2c43;--cobalt:#234fd2;--soft-blue:#e8eeff;--muted:#5b687c;--line:#dce3ef;font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;color:var(--ink);background:var(--canvas);font-synthesis:none}
*{box-sizing:border-box}html{scroll-behavior:auto}body{margin:0;font-size:16px;line-height:1.85}button,a{-webkit-tap-highlight-color:transparent}button{font:inherit;cursor:pointer}button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid var(--cobalt);outline-offset:4px}a{color:inherit;text-decoration:none}button{color:var(--ink)}
.topbar{background:var(--paper);border-bottom:1px solid var(--line)}.topbar-inner{max-width:1320px;margin:auto;padding:24px 40px;display:flex;align-items:center;justify-content:space-between;gap:28px}.title-group{display:flex;gap:16px;align-items:center}.page-mark{width:48px;height:54px;background:var(--cobalt);color:#fff;border-radius:5px 5px 18px 5px;display:grid;place-content:center;font-weight:650;line-height:1.15;text-align:center;font-size:12px;flex-shrink:0}.page-mark span{font-size:21px;line-height:1.5}.title-group h1{font-size:24px;line-height:1.4;letter-spacing:-.5px;margin:0 0 3px;font-weight:650}.subtitle{font-size:13px;color:var(--muted);margin:0}.top-actions{display:flex;gap:10px;align-items:center;flex-shrink:0}.top-actions button,.expand-button{border:1px solid var(--line);background:white;padding:7px 14px;border-radius:7px;font-size:13px;line-height:1.8}.top-actions button:hover,.expand-button:hover{border-color:var(--cobalt);color:var(--cobalt)}.top-actions .mode-button{background:var(--cobalt);color:white;border-color:var(--cobalt)}
.workspace{max-width:1320px;margin:auto;display:grid;grid-template-columns:238px minmax(0,1fr);gap:36px;padding:32px 40px 64px;align-items:start}.sidebar{position:sticky;top:28px}.nav-caption{font-size:12px;color:var(--muted);margin:0 0 12px 12px}.nav-list{display:flex;flex-direction:column;gap:5px}.nav-link{display:flex;align-items:center;gap:10px;min-height:47px;padding:10px 11px;font-size:14px;border-radius:7px;border-left:3px solid transparent;line-height:1.5}.nav-link:hover{background:#e9eef8}.nav-link[aria-current="page"]{background:var(--soft-blue);border-left-color:var(--cobalt);font-weight:600;color:#2346b1}.nav-icon{font-size:17px;width:22px;text-align:center;flex-shrink:0}.nav-count{font-size:11px;margin-left:auto;white-space:nowrap;color:var(--muted);font-weight:400}.nav-secondary{border-top:1px solid var(--line);padding-top:12px;margin-top:18px}.sidebar-note{margin:24px 14px 0;font-size:12px;line-height:1.8;color:var(--muted)}
.reader{min-width:0}.reader-status{font-size:12px;color:var(--muted);display:flex;justify-content:space-between;margin-bottom:14px;gap:10px}.reader-status .status-hint{color:#365a95}.panel{background:var(--paper);padding:30px 36px 36px;border:1px solid var(--line);border-radius:12px;margin-bottom:24px;box-shadow:0 3px 12px rgba(36,67,124,.025)}.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:26px;padding-bottom:20px;border-bottom:1px solid var(--line)}.panel-heading h2{font-size:24px;line-height:1.45;margin:0;font-weight:650;letter-spacing:-.4px}.panel-heading h2:focus{outline:none}.expand-button{white-space:nowrap;flex-shrink:0;font-size:12px;padding:5px 9px}.panel p{margin:0 0 23px;white-space:pre-line;overflow-wrap:anywhere}.panel p:last-child{margin-bottom:0}.panel strong{font-weight:650;color:#1d355b}.panel-content>p:first-child strong:first-child,.panel-content>p:nth-child(2) strong:first-child{display:inline-block;margin-right:3px}.panel-content>p{line-height:2}.panel>p{font-size:13px;color:var(--muted);margin-bottom:22px}
.question{border-bottom:1px solid var(--line);margin:0}.question:first-child{border-top:1px solid var(--line)}.question summary{list-style:none;display:flex;align-items:center;justify-content:space-between;gap:18px;padding:21px 4px;cursor:pointer}.question summary::-webkit-details-marker{display:none}.question summary:hover{color:var(--cobalt)}.question h3{font-size:16px;line-height:1.75;font-weight:600;margin:0;overflow-wrap:anywhere}.chevron{width:8px;height:8px;border-right:1.5px solid #7587a5;border-bottom:1.5px solid #7587a5;transform:rotate(45deg);flex-shrink:0;margin-right:5px}.question[open] .chevron{transform:rotate(225deg)}.question[open] summary{color:#2448b1}.question[open] .answer{padding:8px 4px 30px}.question .evidence{font-size:14px;color:var(--muted);line-height:1.95;margin-bottom:14px}.question .answer-label{background:var(--soft-blue);color:var(--cobalt);padding:7px 13px;border-radius:5px;font-size:14px;margin:25px 0 14px}.question .follow-label{font-size:14px;border-top:1px dashed var(--line);padding-top:19px;margin:24px 0 10px}.question ul,.question ol{padding-left:26px;margin:0}.question li{padding-left:6px;margin-bottom:13px;line-height:1.9;overflow-wrap:anywhere}.question li:last-child{margin-bottom:0}.question ol li::marker{font-size:14px;font-weight:600;color:var(--cobalt)}.question ul{font-size:14px;color:#42536b;list-style-type:disc}.question ul li{margin-bottom:6px}.question ul li::marker{color:#8397b9}.question hr{display:none}.panel-content:has(.question) .panel-heading{margin-bottom:0}.reading-list .item-lead{font-size:16px;border-top:1px solid var(--line);padding-top:23px;margin-top:25px;margin-bottom:12px;line-height:1.9}.reading-list .item-lead:first-child{border-top:0;padding-top:0;margin-top:0}.reading-list .item-lead strong{display:block;line-height:1.65;margin-bottom:8px}.reading-list p{line-height:1.95}.reading-list hr{border:0;border-top:1px solid var(--line);margin:24px 0}.reading-list hr+p{font-size:14px;color:var(--muted)}
.panel:has(.question) .panel-heading{margin-bottom:0}.question:first-child{border-top:0}.reader-footer{display:none;justify-content:space-between;align-items:center;gap:12px;font-size:13px;color:var(--muted);padding:2px 2px 0}.reader-footer button{background:transparent;border:0;padding:9px 0;color:#3054a6}.reader-footer button:disabled{color:#a1abbd;cursor:default}.js .reader-footer{display:flex}.skip-link{position:absolute;left:10px;top:-100px;background:#fff;padding:8px 20px;z-index:5}.skip-link:focus{top:10px}[hidden]{display:none!important}
@media(min-width:1500px){.workspace{gap:46px}.panel{padding:36px 44px}.question h3{font-size:17px}}
@media(max-width:1000px){.topbar-inner{padding:22px 24px}.workspace{padding:25px 24px 48px;grid-template-columns:206px minmax(0,1fr);gap:24px}.panel{padding:25px 26px}.panel-heading{flex-wrap:wrap}.panel-heading h2{font-size:22px}.title-group h1{font-size:22px}.top-actions button{font-size:12px;padding:7px 11px}.nav-link{font-size:13px}}
@media(max-width:760px){body{font-size:15px}.topbar-inner{padding:20px;display:block}.top-actions{margin-top:16px;gap:8px}.top-actions button{padding:6px 13px}.title-group h1{font-size:21px}.subtitle{font-size:12px}.page-mark{width:40px;height:47px;font-size:10px}.page-mark span{font-size:18px}.workspace{display:block;padding:18px 16px 35px}.sidebar{position:static;margin:0 -1px 20px}.nav-caption,.sidebar-note{display:none}.nav-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}.nav-link{min-height:43px;background:#e9eef7;font-size:12px;border-radius:6px;padding:8px;gap:7px}.nav-icon{width:18px;font-size:15px}.nav-count{font-size:10px}.nav-secondary{padding-top:0;border-top:0;margin-top:6px;display:block}.nav-secondary .nav-link{background:transparent;color:var(--muted);display:inline-flex;min-height:32px}.nav-secondary .nav-link[aria-current="page"]{background:var(--soft-blue);color:var(--cobalt)}.reader-status{font-size:11px;margin-bottom:10px}.panel{padding:23px 21px;border-radius:9px;margin-bottom:16px}.panel-heading{margin-bottom:22px;padding-bottom:17px;gap:12px}.panel-heading h2{font-size:20px}.question summary{padding:18px 0;gap:12px}.question h3{font-size:15px;line-height:1.85}.question .evidence{font-size:13px}.question[open] .answer{padding:3px 0 25px}.question li{padding-left:3px}.question ol,.question ul{padding-left:22px}.question ul{font-size:13px}.reading-list .item-lead{font-size:15px}.panel-content>p{line-height:2}.status-hint{max-width:58%;text-align:right}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
@media print{body{background:#fff;font-size:11pt;line-height:1.7}.top-actions,.sidebar,.reader-status,.reader-footer,.expand-button,.skip-link{display:none!important}.topbar{border-bottom:1px solid #aaa}.topbar-inner{padding:0 0 15px}.workspace{display:block;padding:0;max-width:none}.panel,.panel[hidden]{display:block!important;border:0;border-radius:0;box-shadow:none;padding:24px 0;margin:0;break-before:page}.panel:first-child{break-before:auto}.panel-heading{margin-bottom:16px}.panel-heading h2{font-size:18pt}.question summary{padding:15px 0}.question h3{font-size:12pt;break-after:avoid}.question .answer{display:block!important}.question .answer-label{background:#f2f2f2}.chevron{display:none}.question{break-inside:auto}.reading-list .item-lead{break-after:avoid}.panel p{orphans:3;widows:3}@page{size:A4;margin:18mm}}
'''

script = r'''
(() => {
  const panels = [...document.querySelectorAll('.panel')];
  const links = [...document.querySelectorAll('[data-panel]')];
  const sequence = links.map(link => link.dataset.panel);
  const modeButton = document.querySelector('#mode');
  const label = document.querySelector('#chapter-label');
  const position = document.querySelector('#position');
  let current = sequence.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'panel-1';
  let all = false;
  function updateUI() {
    panels.forEach(panel => { panel.hidden = !all && panel.id !== current; });
    links.forEach(link => {
      if (link.dataset.panel === current) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    });
    label.textContent = all ? '阅读全文' : '按模块阅读';
    modeButton.textContent = all ? '返回分模块' : '阅读全文';
    modeButton.setAttribute('aria-pressed', String(all));
    position.textContent = all ? `全部 ${sequence.length} 个模块` : `${sequence.indexOf(current) + 1} / ${sequence.length}`;
    document.querySelector('#previous').disabled = all || sequence.indexOf(current) === 0;
    document.querySelector('#next').disabled = all || sequence.indexOf(current) === sequence.length - 1;
  }
  function select(id, focus = true) {
    if (!sequence.includes(id)) return;
    if (all) savedOpen.forEach(([q,open]) => {q.open=open;});
    all = false; current = id;
    updateUI();
    history.replaceState(null,'','#'+id);
    if (focus) {
      document.querySelector('#'+id+' h2').focus({preventScroll:true});
      document.querySelector('.reader').scrollIntoView({block:'start'});
    }
  }
  links.forEach(link => link.addEventListener('click', event => {
    event.preventDefault(); select(link.dataset.panel);
  }));
  window.addEventListener('hashchange', () => select(location.hash.slice(1)));
  document.querySelector('#previous').addEventListener('click', () => select(sequence[sequence.indexOf(current)-1]));
  document.querySelector('#next').addEventListener('click', () => select(sequence[sequence.indexOf(current)+1]));
  document.querySelectorAll('[data-expand]').forEach(button => {
    const panel = button.closest('.panel');
    const questions = [...panel.querySelectorAll('.question')];
    const sync = () => {
      const expanded = questions.every(q => q.open);
      button.textContent = expanded ? '收起本组全部' : '展开本组全部';
      button.setAttribute('aria-expanded',String(expanded));
    };
    button.addEventListener('click', () => {
      const open = !questions.every(q => q.open);
      questions.forEach(q => {q.open = open;}); sync();
    });
    questions.forEach(q => q.addEventListener('toggle', sync));
    sync();
  });
  let savedOpen = [];
  modeButton.addEventListener('click', () => {
    all = !all;
    if(all) {
      savedOpen = panels.flatMap(p => [...p.querySelectorAll('details')]).map(q => [q,q.open]);
      savedOpen.forEach(([q]) => {q.open = true;});
    } else {
      savedOpen.forEach(([q,open]) => {q.open=open;});
    }
    updateUI();
    document.querySelector('.reader').scrollIntoView({block:'start'});
  });
  let printState;
  window.addEventListener('beforeprint', () => {
    printState = [...document.querySelectorAll('details')].map(q=>[q,q.open]);
    printState.forEach(([q]) => {q.open=true;});
  });
  window.addEventListener('afterprint', () => printState?.forEach(([q,open])=>{q.open=open;}));
  document.querySelector('#print').addEventListener('click', () => window.print());
  updateUI();
  document.documentElement.classList.add('js');
})();
'''

document = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>面试预判与追问 · 某 AI 公司 AI B2B 产品增长运营</title><style>{css}</style></head>
<body><a class="skip-link" href="#reader">跳转到正文</a>
<header class="topbar"><div class="topbar-inner"><div class="title-group"><div class="page-mark" aria-hidden="true">面试<span>02</span></div><div><h1>面试预判与追问</h1><p class="subtitle">某 AI 公司｜AI B2B 产品增长运营实习生</p></div></div><div class="top-actions"><button type="button" id="print">打印 / 保存 PDF</button><button type="button" id="mode" class="mode-button" aria-pressed="false">阅读全文</button></div></div></header>
<div class="workspace"><aside class="sidebar"><p class="nav-caption">阅读目录</p><nav aria-label="阅读目录"><div class="nav-list">{reading_nav}</div><div class="nav-secondary">{nav[0]}</div></nav><p class="sidebar-note">按模块阅读，点击题目展开。<br>原文完整保留，补充类别常见题。</p></aside>
<main class="reader" id="reader"><div class="reader-status"><span id="chapter-label">按模块阅读</span><span class="status-hint">{summary_hint}</span></div>{reading_panels}<div class="reader-footer"><button type="button" id="previous">上一模块</button><span id="position">1 / {len(panels)}</span><button type="button" id="next">下一模块</button></div></main></div>
<script>{script}</script></body></html>'''

(ROOT / '面试预判与追问.html').write_text(document, encoding='utf-8')
(ROOT / 'expected-text.json').write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding='utf-8')
# Verify generated text against the Markdown block content, excluding only presentation markup.
from html.parser import HTMLParser


class TextAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.blocks = {}
        self.active = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'data-source' in attrs:
            self.active = attrs['data-source']
            self.blocks[self.active] = ''
        self.stack.append((tag, self.active))

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()
        self.active = self.stack[-1][1] if self.stack else None

    def handle_data(self, data):
        if self.active is not None:
            self.blocks[self.active] += data


parser = TextAudit()
parser.feed(document)
for i, original in enumerate(expected):
    assert parser.blocks[str(i)] == original, (i, original, parser.blocks.get(str(i)))
assert '/Users/' not in document
report = {
    'original_source_characters': len(original_source),
    'original_source_sha256': hashlib.sha256(original_source.encode()).hexdigest(),
    'source_characters': len(source),
    'source_sha256': hashlib.sha256(source.encode()).hexdigest(),
    'text_blocks': len(expected),
    'preserved_blocks': len(parser.blocks),
    'question_count': document.count('class="question '),
    'source_sections': len(panels),
    'text_match': True,
    'privacy_note': 'Citation metadata replaced with a neutral label; source filename and local path are not embedded.',
}
(ROOT / 'content-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
