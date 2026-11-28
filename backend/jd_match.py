"""简历 × JD 匹配的上线管线：分条 → 模型逐条判定 → 机械校验 → 规则算分 → 结果卡片。

和 skills/resume-jd-match 的离线评测用同一套零件（jd.py 分条、prompt.md、validate.py、verdict.py），
所以线上跑的就是评测过的那一版，不是另写的一段提示词。

为什么这么拆：
    条数在调模型之前由代码算出（模型不能自己报条数）；模型只做逐条判定，每条「满足」都要引用简历原话；
    校验不过就重试一次，还不过就如实报错——宁可不给结果，也不把编造的引用交给用户。
    分数由规则算（verdict.derive），模型自己给的分不用。
"""

import os
import re
from datetime import date
from typing import Any, Callable, Dict, List, Optional

import validate
import verdict
from jd import dedupe_keep_order, split_requirements

SKILL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "resume-jd-match")


MIN_REQUIREMENTS = 2   # 少于 2 条多半只贴了岗位名，逐条比对没有意义

_EDUCATION_HEADINGS = {"教育经历", "教育背景", "教育", "学历", "education"}
_NEXT_SECTION_HEADINGS = {
    "实习经历", "工作经历", "项目经历", "实践经历", "科研经历", "技能特长",
    "专业技能", "荣誉奖项", "自我评价", "个人总结", "work experience",
    "internship", "projects", "skills",
}
_DATE_RANGE = re.compile(
    r"(?P<start>20\d{2})(?:[./年-](?P<start_month>\d{1,2})月?)?\s*"
    r"[-–—~至到]\s*(?P<end>20\d{2})(?:[./年-](?P<end_month>\d{1,2})月?)?(?:年)?"
)


def _education_status(resume_text: str, as_of: date) -> tuple[str, str]:
    """Return (active|ended|unknown, evidence) from explicit education facts only."""
    lines = (resume_text or "").splitlines()
    in_education = False
    section: List[str] = []
    for raw in lines:
        line = re.sub(r"[*#`_：:]", "", raw).strip().lower()
        heading = re.sub(r"\s+", "", line)
        if heading in _EDUCATION_HEADINGS:
            in_education = True
            continue
        if in_education and heading in _NEXT_SECTION_HEADINGS:
            break
        if in_education:
            section.append(raw)

    education = "\n".join(section)
    if not education:
        return "unknown", ""
    if re.search(r"在读|在校生|目前就读|正在就读|就读中", education):
        return "active", "明确标注当前在读"

    ranges = list(_DATE_RANGE.finditer(education))
    if not ranges:
        return "unknown", ""

    parsed = []
    for match in ranges:
        sy, sm = int(match.group("start")), int(match.group("start_month") or 1)
        ey, em = int(match.group("end")), match.group("end_month")
        if sm > 12 or (em and int(em) > 12):
            continue
        parsed.append((sy, sm, ey, int(em) if em else None, match.group(0)))
    if not parsed:
        return "unknown", ""

    # Use the latest-listed education end date. A year-only end date in the current
    # year is ambiguous, so do not turn it into a false positive or false negative.
    sy, sm, ey, em, shown = max(parsed, key=lambda x: (x[2], x[3] or 0, x[0], x[1]))
    if (sy, sm) > (as_of.year, as_of.month):
        return "unknown", shown
    if ey < as_of.year or (ey == as_of.year and em is not None and em < as_of.month):
        return "ended", shown
    if ey > as_of.year or (ey == as_of.year and em is not None and em >= as_of.month):
        return "active", shown
    return "unknown", shown


def apply_temporal_guards(report: Dict[str, Any], jd_items: List[str], resume_text: str,
                          as_of: Optional[date] = None) -> List[str]:
    """Correct current-enrollment matches when the resume provides explicit contrary dates."""
    as_of = as_of or date.today()
    state, evidence = _education_status(resume_text, as_of)
    changed = []
    reqs = report.get("requirements") or []
    for requirement, item in zip(jd_items, reqs):
        clauses = re.split(r"[,，;；。]", requirement)
        enrollment_clause = next((x for x in clauses if "在读" in x), "")
        if not enrollment_clause or re.search(r"在读.{0,4}(?:优先|为佳|加分)|(?:优先|为佳|加分).{0,4}在读", enrollment_clause):
            continue
        status = item.get("status")
        if status not in {"matched", "unknown"}:
            continue
        item.pop("evidence", None)
        if state == "ended":
            item.pop("whyUnclear", None)
            item.update({
                "status": "gap",
                "severity": "blocking",
                "suggestion": (f"简历教育经历记载的结束时间为 {evidence}，早于评估日期 {as_of.isoformat()}。"
                               "如果之后有继续就读经历，请补充最新教育信息；否则当前在读条件不满足。"),
            })
        elif status == "matched":
            item.pop("severity", None)
            item.pop("suggestion", None)
            item.update({
                "status": "unknown",
                "whyUnclear": "简历没有足够的当前在读信息；学历或专业本身不能证明目前仍在读，请补充最新教育状态。",
            })
        changed.append(requirement)
    if changed:
        overall = report.setdefault("overall", {})
        if any(item.get("status") == "gap" for item in reqs if item.get("requirement") in changed):
            overall["oneLine"] = "当前在读是硬性条件，简历记载的教育结束时间早于评估日；如已继续就读，请更新教育经历。"
        else:
            overall["oneLine"] = "当前在读是硬性条件，简历信息不足以证明满足；请先核实并更新教育状态。"
    return changed


class JdMatchError(Exception):
    """给用户看的失败原因。"""


def _system_prompt() -> str:
    with open(os.path.join(SKILL_DIR, "prompt.md"), encoding="utf-8") as f:
        return f.read()


def build_user_msg(resume_text: str, jd_items: List[str], focus: str = "") -> str:
    """JD 逐条包进 <req> 标签给模型：条数是外部真值，不让模型自己数。
    编号放在 id 属性里而不是行内前缀，免得模型把「1. 」一起抄进 requirement。"""
    tagged = "\n".join('<req id="%d">%s</req>' % (i + 1, x) for i, x in enumerate(jd_items))
    n = len(jd_items)
    return (
        "<as_of_date>%s</as_of_date>\n\n"
        "<resume>\n%s\n</resume>\n\n"
        '<jd requirement_count="%d">\n%s\n</jd>\n\n'
        "<focus>%s</focus>\n\n"
        "上面 JD 共 %d 条要求，requirements 数组必须正好 %d 项，顺序与 id 一致。\n"
        "requirement 字段 = <req> 标签内的文本，逐字照抄，"
        "**不要带上 id、不要加编号前缀、不要加标点**。\n"
        "只输出 JSON。" % (date.today().isoformat(), resume_text, n, tagged, focus, n, n)
    )


def run(resume_text: str, jd_text: str, call_json: Callable[[List[Dict[str, str]]], str],
        focus: str = "") -> Dict[str, Any]:
    """返回 {report, derived, markdown}。失败抛 JdMatchError。"""
    from grounding import parse
    items = dedupe_keep_order(split_requirements(jd_text))
    if len(items) < MIN_REQUIREMENTS:
        raise JdMatchError("JD 里没拆出任职要求。请把岗位的「任职要求」原文整段贴进来，"
                           "只写岗位名称没法逐条比对（这次没有扣积分）")
    msgs = [{"role": "system", "content": _system_prompt()},
            {"role": "user", "content": build_user_msg(resume_text, items, focus)}]
    raw = call_json(msgs)
    report = parse(raw) or {}
    errs = validate.validate(report, items, resume_text) if report else ["输出不是合法的 JSON"]
    if errs:
        print(f"↻  JD 匹配第一次没通过校验，重试：{errs[:3]}", flush=True)
        # 把哪里不合格告诉模型，让它整份重来一次
        retry = msgs + [{"role": "assistant", "content": raw or ""},
                        {"role": "user", "content": "上面的输出不合格：\n- " + "\n- ".join(errs[:8])
                         + "\n请修正后重新输出完整 JSON。"}]
        report = parse(call_json(retry)) or {}
        errs = validate.validate(report, items, resume_text) if report else ["输出不是合法的 JSON"]
    if errs:
        print(f"⚠️  JD 匹配两次都没通过校验：{errs[:3]}")
        raise JdMatchError("这次分析没有通过准确性检查（可能漏判了要求或引用了简历里没有的内容），"
                           "没有扣积分，请再试一次")
    apply_temporal_guards(report, items, resume_text)
    derived = verdict.derive(report.get("requirements") or [])
    return {"report": report, "derived": derived, "markdown": render(report, derived)}


VERDICT_LABEL = {"strong": "高度匹配，放心投", "fit": "匹配，可以投", "stretch": "有差距，补强后再投",
                 "mismatch": "不太匹配，建议换岗位"}
SEVERITY_LABEL = {"blocking": "硬性门槛", "major": "核心能力", "minor": "加分项"}


def render(report: Dict[str, Any], derived: Dict[str, Any]) -> str:
    """结果卡片。分数和结论用规则算的（derived），模型在 overall 里报的分不显示。"""
    reqs = [r for r in (report.get("requirements") or []) if isinstance(r, dict)]
    matched = [r for r in reqs if r.get("status") == "matched"]
    gaps = [r for r in reqs if r.get("status") == "gap"]
    unknown = [r for r in reqs if r.get("status") == "unknown"]
    order = {"blocking": 0, "major": 1, "minor": 2}
    gaps.sort(key=lambda r: order.get(r.get("severity"), 0))
    one = str((report.get("overall") or {}).get("oneLine") or "").strip()

    lines = [f"## 匹配度 {derived['score']} 分 · {VERDICT_LABEL.get(derived['verdict'], derived['verdict'])}"]
    if one:
        lines += ["", f"**一句话**：{one}"]
    lines += ["", f"JD 共 {len(reqs)} 条要求：满足 {len(matched)} 条，有缺口 {len(gaps)} 条，"
                  f"简历里看不出来 {len(unknown)} 条。"]
    if gaps:
        lines += ["", "## 有缺口的要求"]
        for r in gaps:
            sev = SEVERITY_LABEL.get(r.get("severity"), "")
            lines += [f"- **{r.get('requirement', '')}**" + (f"（{sev}）" if sev else ""),
                      f"  - 怎么补：{r.get('suggestion') or '—'}"]
    if matched:
        lines += ["", "## 已满足的要求"]
        for r in matched:
            ev = r.get("evidence") or {}
            lines += [f"- **{r.get('requirement', '')}**", f"  > {ev.get('quote', '')}"]
    if unknown:
        lines += ["", "## 简历里看不出来的要求",
                  "这些不算缺口，但面试很可能会问，建议在简历里写清楚或准备好例子。"]
        for r in unknown:
            lines += [f"- **{r.get('requirement', '')}**：{r.get('whyUnclear') or '—'}"]
    lines += ["", "> 分数按逐条判定用固定规则算出：硬性门槛不满足会直接压低结论，加分项缺失影响很小。"]
    return "\n".join(lines)
