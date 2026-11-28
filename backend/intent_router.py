"""对话意图路由：每一轮先用通用模型判断这句话该走哪条路，再交给对话主流程。

11/5 对齐会定的处理顺序：通用模型只做意图识别，用分支把三类需求隔开——
  skill  垂类任务，平台有对应工具能办 → 直接给出那个工具的表单（或带上该工具让模型问清必填信息）
  search 要查会变的外部信息（具体年份的日期、招录要求、新闻）→ 只开联网搜索
  chat   以上都不是 → 通用模型直接回答，不带工具
原来的做法是把所有工具一次塞给模型，让它边写回答边自己决定要不要调工具，常常先写一大段再推工具，
产出不如直接用工具。

判断用一次短调用（关思维链，实测 3–5 秒），只回一个 JSON。判断失败、超时、模型不可用一律返回 None，
调用方退回原来的做法，不会比原来更差。发给模型前先脱敏。
"""

import json
import re
from typing import Any, Dict, List, Optional

from pii import mask_pii

TIMEOUT = 12.0
ROUTES = ("skill", "search", "chat")

PROMPT = """你是流水平台的请求分流器。根据用户这句话（结合前面几句对话），判断这一轮该怎么处理，只回一个 JSON。

可选路线：
- "skill"：用户要办一件平台工具能办的具体任务（改简历、生成面试题、写文书、做复习计划、PPT 大纲等），
  或者是在回答上一轮为了用某个工具而问他的信息。这时必须在 skill_id 里给出最合适的一个工具 id。
- "search"：用户要查会随时间变化的外部事实：某年某校的申请截止日期、某公司今年校招时间、考试报名时间、
  分数线、新闻动态。常识性的、不随年份变化的问题不算。
- "chat"：其他所有情况：闲聊、咨询建议、让你解释概念、问平台怎么用、需求太模糊还看不出要办什么。

平台工具（id：名称，说明）：
{catalog}

另外判断 progress：用户这一句里，有没有说**自己已经发生或已经确定**的求职 / 留学进展
（投了某家、某轮面试过了或挂了、约了面试或笔试时间、拿到 offer、递交了申请、被录取或被拒、交了押金）。
说的是别人的事、假设、打算、提问，都算 false。

回复格式：{{"route": "skill|search|chat", "skill_id": "工具 id，只有 route 是 skill 时填，否则留空", "progress": true 或 false}}
只回 JSON，不要解释。拿不准时 route 选 "chat"。"""


def build_catalog(skills: Dict[str, Any], allowed: List[str]) -> str:
    lines = []
    for sid in allowed:
        s = skills.get(sid)
        if s:
            lines.append(f"- {sid}：{s.name}，{s.promise}")
    return "\n".join(lines)


def route(client: Any, model: str, catalog: str, history: List[Dict[str, Any]], text: str,
          valid_ids: List[str], extra_body: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """返回 {"route", "skill_id", "progress"}；判断不了返回 None（调用方退回原流程）。
    progress 顺带判断这句话有没有在说自己的求职 / 留学进展，给后台的进度识别做守门，省一次调用。"""
    if client is None or not (text or "").strip():
        return None
    # 只带最近几句纯文本对话做上下文：够判断「是不是在回答上一轮的追问」，又不至于太长
    ctx = []
    for m in history[-6:]:
        if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip():
            ctx.append(f"{'用户' if m['role'] == 'user' else '助手'}：{m['content'][:300]}")
    body = ("前面的对话：\n" + "\n".join(ctx) + "\n\n" if ctx else "") + f"用户这一句：{text[:1500]}"
    masked, _ = mask_pii(body)
    try:
        resp = client.with_options(timeout=TIMEOUT, max_retries=0).chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": PROMPT.format(catalog=catalog)},
                      {"role": "user", "content": masked}],
            temperature=0,
            max_tokens=80,
            extra_body=extra_body,
        )
        raw = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        print(f"⚠️  意图路由失败，退回原流程：{type(e).__name__}: {e}")
        return None
    return parse(raw, valid_ids)


def parse(raw: str, valid_ids: List[str]) -> Optional[Dict[str, Any]]:
    m = re.search(r"\{.*?\}", raw, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    r = str(d.get("route") or "").strip().lower()
    if r not in ROUTES:
        return None
    sid = str(d.get("skill_id") or "").strip()
    if r == "skill" and sid not in valid_ids:
        # 说要用工具但给的 id 不在清单里：当成没判断出来，退回原流程让主模型自己挑
        return None
    # 进度守门：模型没给这个字段就是 None，后面退回关键词判断
    pg = d.get("progress")
    return {"route": r, "skill_id": sid if r == "skill" else "", "progress": pg if isinstance(pg, bool) else None}
