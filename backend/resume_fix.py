"""简历修改两步走：第一步诊断 + 追问（免费），第二步按真实数据重写（扣积分）。

为什么要两步：
    一次性重写时，模型为了把经历写得「可量化」，会自己补数字（实测出现过「提升 300%」）。
    用户不核对就投出去，面试一问就露馅。所以先问清楚真实数据，再重写；
    重写结果里每个数字都要能在简历或用户的回答里找到来源，找不到的换成【待补充】。
"""

import re
import unicodedata
from typing import Any, Callable, Dict, List, Tuple

MAX_QUESTIONS = 8   # 追问太多用户就不答了

# 一个「数字」：可带小数、千分位、单位（万、k、%、倍、人、元……）
_NUM = re.compile(
    r"\d+(?:[.,]\d+)*\s*(?:%|％|万|千|百|亿|k|K|w|W|倍|x|X|人|元|个|篇|次|天|周|月|年|小时|分钟)?"
)
# 数字本体（不带单位）：比对来源时按完整的数比，8000 里不能「找到」800
_CORE = re.compile(r"\d+(?:[.,]\d+)*")


def _norm(s: str) -> str:
    """比对前统一：全角半角、去空白。「2.4 万」和「2.4万」算同一个数。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))


def _number_cores(s: str) -> set[str]:
    """Extract numeric sources without joining adjacent tokens across whitespace.

    ``_norm`` intentionally removes whitespace for quote matching.  It is not
    safe for numeric provenance, though: ``CET-6 509`` would become
    ``CET-6509`` and make the valid score look unknown.
    """
    return set(_CORE.findall(unicodedata.normalize("NFKC", s or "")))


def guard_numbers(text: str, resume_text: str, answers: str) -> Tuple[str, List[str]]:
    """把重写结果里来源不明的数字换成【待补充】。

    来源 = 简历原文 + 用户在第二步补充的回答。返回（处理后的文本，被替换掉的数字列表）。
    """
    known = _number_cores(resume_text + "\n" + answers)
    flagged: List[str] = []

    def sub(m: "re.Match[str]") -> str:
        raw = m.group(0).strip()
        if _is_ordinal(m):
            return m.group(0)
        if _CORE.match(_norm(raw)).group(0) in known:
            return m.group(0)
        flagged.append(raw)
        return "【待补充】"

    return _NUM.sub(sub, text), flagged


def _is_ordinal(m: "re.Match[str]") -> bool:
    """序号不是数据：行首的编号列表（「1.」「2、」「3)」）和「第 N 条 / 段 / 点」。"""
    s, start, end = m.string, m.start(), m.end()
    line_head = s[s.rfind("\n", 0, start) + 1:start]
    if not line_head.strip(" \t>-*") and re.match(r"\s*[.、)）]", s[end:end + 2]):
        return True
    return bool(re.search(r"第\s*$", s[max(0, start - 3):start]))


def verify_questions(raw: Any, resume_text: str) -> List[Dict[str, str]]:
    """第一步模型给的追问 → 清洗后的清单。每个追问都要带它针对的简历原句（quote），
    原句在简历里找不到的丢掉：那是模型针对不存在的经历在提问。"""
    items = raw.get("questions") if isinstance(raw, dict) else None
    resume = _norm(resume_text)
    out: List[Dict[str, str]] = []
    seen = set()
    for q in items if isinstance(items, list) else []:
        if not isinstance(q, dict):
            continue
        quote, ask = str(q.get("quote") or "").strip(), str(q.get("ask") or "").strip()
        if not (quote and ask and _norm(quote) in resume) or _norm(ask) in seen:
            continue
        seen.add(_norm(ask))
        out.append({"quote": quote, "ask": ask})
        if len(out) >= MAX_QUESTIONS:
            break
    return out


# ── 第一步：诊断 + 追问（免费） ───────────────────────────────────────────

class ResumeFixError(Exception):
    """给用户看的失败原因。"""


def _standard(p: Dict) -> str:
    """这一类岗位的标准，拼进提示词。只带这一类，不把十个行业全塞给模型。"""
    ex = p["example"]
    return (f"【{p['name']}岗位的简历标准】\n"
            f"看重：{'；'.join(p['focus'])}\n"
            f"该自然出现的关键词：{'、'.join(p['keywords'])}\n"
            f"常见坑：{'；'.join(p['pitfalls'])}\n"
            f"优先追问的数据：{'；'.join(p['ask'])}\n"
            f"改写示例——改前：{ex['before']}｜用户补充：{ex['data']}｜改后：{ex['after']}")


_DIAGNOSE_SYSTEM = "你是校招简历顾问。只输出 JSON，不要任何解释或代码块标记。"


def diagnose(resume_text: str, target_role: str, call_json: Callable[[List[Dict[str, str]]], str]) -> Dict[str, Any]:
    """第一步：按目标岗位所属类别的标准诊断简历，并针对每条经历问出重写需要的真实数据。

    返回 {category, category_name, summary, problems, questions, answers_template, markdown}。
    类别由代码判定（resume_playbook.classify），不由模型自己说。
    """
    import resume_playbook as rp
    from grounding import parse
    cat = rp.classify(target_role, resume_text)
    p = rp.get(cat)
    user = f"""目标岗位：{target_role or '（未提供）'}

{_standard(p)}

<resume>
{resume_text}
</resume>

按上面这一类岗位的标准诊断这份简历，并列出重写前需要用户补充的真实数据。输出 JSON：
{{"summary": "一句话说清最大的问题", "problems": ["具体问题，指出是哪段经历"],
  "questions": [{{"quote": "简历里的原句，逐字照抄", "ask": "针对这一句要问的具体问题"}}]}}

规则：
1. quote 必须是 <resume> 里连续的一段，逐字照抄，不改字
2. 只问简历里有、但缺数据或缺细节的经历；问具体的数（规模、前后变化、你负责的部分），一句只问一件事
3. 最多 {MAX_QUESTIONS} 个问题，挑对这个岗位最重要的经历问
4. problems 最多 5 条，不说「整体不错」这类空话"""
    data = parse(call_json([{"role": "system", "content": _DIAGNOSE_SYSTEM},
                            {"role": "user", "content": user}]))
    if not data:
        raise ResumeFixError("诊断没有生成成功，稍后再试一次（这一步不扣积分）")
    questions = verify_questions(data, resume_text)
    problems = [str(x).strip() for x in (data.get("problems") or []) if str(x).strip()][:5]
    summary = str(data.get("summary") or "").strip()
    template = "\n\n".join(f"{i}. 【{q['quote']}】{q['ask']}\n答：" for i, q in enumerate(questions, 1))
    return {"category": cat, "category_name": p["name"], "summary": summary, "problems": problems,
            "questions": questions, "answers_template": template,
            "markdown": _diagnosis_markdown(p, summary, problems, questions)}


def _diagnosis_markdown(p: Dict, summary: str, problems: List[str], questions: List[Dict[str, str]]) -> str:
    lines = [f"## 按「{p['name']}」岗位的标准看", ""]
    if summary:
        lines += [f"**最大的问题**：{summary}", ""]
    if problems:
        lines += ["## 主要问题", *[f"- {x}" for x in problems], ""]
    if questions:
        lines += ["## 重写前需要你补充的信息",
                  "下面这些数据只有你知道。答得越具体，重写出来越有说服力；答不上来的空着就行，不会编数字。", ""]
        lines += [f"{i}. **{q['ask']}**\n   > {q['quote']}" for i, q in enumerate(questions, 1)]
    else:
        lines += ["## 下一步", "简历里的信息已经够用，可以直接重写。"]
    lines += ["", f"这一类岗位看重：{'；'.join(p['focus'])}。"]
    return "\n".join(lines)


# ── 第二步：按真实数据重写（扣积分） ───────────────────────────────────────

_REWRITE_SYSTEM = "你是校招简历顾问，帮学生按目标岗位重写简历。只用学生给的事实，绝不编造数字、经历、个人贡献或实现细节。不得把行业常见做法当成该用户实际做过的事。"


def rewrite(resume_text: str, target_role: str, answers: str,
            call_text: Callable[[List[Dict[str, str]]], str]) -> Dict[str, Any]:
    """第二步：带用户补充的真实数据，按这一类岗位的标准重写。

    重写结果过一遍 guard_numbers：找不到来源的数字换成【待补充】，并在结尾说明。
    返回 {category, markdown, flagged}。
    """
    import resume_playbook as rp
    cat = rp.classify(target_role, resume_text)
    p = rp.get(cat)
    user = f"""目标岗位：{target_role or '（未提供）'}

{_standard(p)}

<resume>
{resume_text}
</resume>

<answers>
{answers.strip() or '（用户没有补充）'}
</answers>

按上面的标准重写这份简历。规则：
1. 只用 <resume> 和 <answers> 里的事实。数字只能来自这两处；缺数据的地方写【待补充：缺什么】，不要自己估一个数
2. 每条经历写成「做了什么 + 怎么做 + 结果」，动词开头，去掉「负责」「参与」这类空词
3. 关键词要自然融入，不堆砌；和目标岗位无关的经历压缩或删掉
4. 不改学校、公司、时间、职位名称这些事实
5. **不得从技术名词推断实现细节或结果。**例如：写了 Redis，不能推断缓存策略、批量落库或故障兜底；写了 JWT，不能推断无状态会话或水平扩展；写了 Nginx，不能推断部署、联调或性能。原文没写“独立负责”，不得改成“独立完成”；没写上线、用户量、并发量、代码评审等，不得补写。
6. 改写后的每个事实性短语都必须能在原文或用户回答中找到直接依据。只能改善句式和结构，不能把“可能如此”写成“确实如此”。没有证据支撑的内容删掉，或改为【待补充：需要确认的事实】。
7. 对原文已有的职责和结果，保留其事实边界。若不确定一个技术动作是否真的产生了某个效果，不要补上因果解释。

输出 Markdown，依次三节：
## 修改说明
（3-5 条，说明按这类岗位的标准改了什么、为什么）

## 完整优化版简历
（可以直接用的完整简历）

## 还需要你补充的信息
（列出所有【待补充】的位置和该补什么；没有就写「无」）"""
    out = (call_text([{"role": "system", "content": _REWRITE_SYSTEM},
                      {"role": "user", "content": user}]) or "").strip()
    if not out:
        raise ResumeFixError("重写没有生成成功，没有扣积分，稍后再试一次")
    text, flagged = guard_numbers(out, resume_text, _user_answers(answers))
    if flagged:
        # 单独成一节：「只导出修改后的简历」按标题取段落，这段提醒不能混进导出的简历里
        text += ("\n\n## 数字核对\n以下数字在你的简历和补充信息里都找不到来源，已替换为【待补充】，"
                 "请按真实情况填写：" + "、".join(flagged))
    return {"category": cat, "markdown": text, "flagged": flagged}


def _user_answers(answers: str) -> str:
    """回答模板里只有「答：」后面是用户写的；问题文字是模型写的，里面的数字不能当来源。
    用户没按模板、自己写了一段话时，整段都算。"""
    if not re.search(r"答[:：]", answers or ""):
        return answers or ""
    parts = re.findall(r"答[:：](.*?)(?=\n\s*\d+[.、]\s|\Z)", answers, re.S)
    return "\n".join(parts)


# ── 第几步、扣多少：服务端按这两个函数决定，不在路由里各写一份判断 ─────────────

ANSWERS_KEY = "answers"


def stage(fields: Dict[str, str]) -> str:
    """表单里填了「补充的数据」就是第二步（重写），否则是第一步（诊断）。
    答案都空着、只留模板也算第二步：用户就是想直接重写，没写的地方用【待补充】。"""
    v = str(fields.get(ANSWERS_KEY) or "").strip()
    return "rewrite" if v and v != "（未提供）" else "diagnose"


def price(step: str, list_price: int) -> int:
    """第一步免费，第二步按工具标价扣。"""
    return list_price if step == "rewrite" else 0
