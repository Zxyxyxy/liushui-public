"""JD 拆解与面试准备：原文分条 → 受约束的结构化分析 → 逐条引用校验 → Markdown 输出。

这是「先看 JD 再准备面试」的工具，不评估候选人与岗位的匹配度。模型可以解释
原文，但每条任务、要求、待确认项和准备动作都必须回链到一条完整的 JD 原文，避免
把行业常识或猜测包装成岗位事实。
"""

import json
import os
import re
import unicodedata
from typing import Any, Callable, Dict, List

from grounding import parse
import jd as jd_rules


SKILL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "jd-decode")
MIN_ITEMS = 2

_HEADINGS = {
    "职位描述", "岗位描述", "岗位职责", "工作职责", "职位职责", "工作内容",
    "任职要求", "岗位要求", "任职资格", "职位要求", "职位资格", "职位亮点",
    "我们希望你", "我们期待你", "requirements", "responsibilities", "qualifications",
    "whatyouwilldo", "whatyouneed",
}
_WS = re.compile(r"\s+")

# 招聘网站常把「职位描述：1、… 2、…」压在同一行。只按换行切会把三条职责
# 合成一条巨大的引用，使分类、来源索引和可读性同时变差。这里的数字判断不会把
# 3.5 年、5,000 万等数字正文误切开。
_INLINE_NUMBERED_ITEM = re.compile(
    r"(?<!\d)(?=(?:[（(]\d{1,2}[)）]|\d{1,2}[)）、]|\d{1,2}\.(?!\d)))"
)
_SECTION_HEADING_WITH_COLON = re.compile(
    r"(?:职位描述|岗位描述|岗位职责|工作职责|职位职责|工作内容|"
    r"任职要求|岗位要求|任职资格|职位要求|职位资格|职位亮点|"
    r"我们希望你|我们期待你|requirements|responsibilities|qualifications|"
    r"what\s*you\s*will\s*do|what\s*you\s*need)\s*[:：]\s*",
    re.IGNORECASE,
)


class JdDecodeError(Exception):
    """可以直接展示给用户的输入或准确性错误。"""


def _norm(text: str) -> str:
    return _WS.sub("", unicodedata.normalize("NFKC", str(text or "")))


def _is_heading(text: str) -> bool:
    compact = _norm(text).strip("：:")
    return compact.lower() in _HEADINGS


def _clean_source_item(text: str) -> str:
    """去掉列表符和围绕条目的尾部标点，正文保持原始输入字形。"""
    source = jd_rules._BULLET.sub("", text).strip()
    return source.strip(" \t；;，,。.、")


def _segments_from_line(raw_line: str) -> List[str]:
    """从单行 JD 中识别行内连续编号，同时过滤带冒号的章节前缀。"""
    line = raw_line.strip()
    if not line or _is_heading(line):
        return []
    return [part for part in _INLINE_NUMBERED_ITEM.split(line) if part.strip()]


def split_jd_items(raw: str) -> List[str]:
    """保留可引用的完整 JD 条目，支持换行和行内编号两种输入。

    返回值使用用户输入的原始文字；只移除项目符号和包围条目的尾部标点。这样
    ``jdQuote`` 可以与用户粘贴的原文逐字回链。
    """
    candidates: List[str] = []
    # 同一行出现的「岗位职责：… 任职要求：…」先断成两个段落，避免标题尾巴
    # 落进上一个职责的来源句子。
    raw_text = _SECTION_HEADING_WITH_COLON.sub("\n", str(raw or ""))
    for raw_line in raw_text.splitlines() or [raw_text]:
        candidates.extend(_segments_from_line(raw_line))

    # 无编号、无换行的「要求 A；要求 B」是少数格式。只有尚未拆出多项时，才将
    # 分号作为分隔符，避免误拆一条复杂职责内部的普通分句。
    if len(candidates) <= 1 and candidates:
        candidates = [part for part in re.split(r"[；;]", candidates[0]) if part.strip()]

    restored: List[str] = []
    seen = set()
    for candidate in candidates:
        source = _clean_source_item(candidate)
        normalized = unicodedata.normalize("NFKC", source)
        if len(normalized) < 4 or jd_rules._NOISE.match(normalized) or _is_heading(normalized):
            continue
        key = _norm(source)
        if key not in seen:
            seen.add(key)
            restored.append(source)
    return restored


def _system_prompt() -> str:
    with open(os.path.join(SKILL_DIR, "prompt.md"), encoding="utf-8") as f:
        return f.read()


def build_user_msg(items: List[str], feedback: str = "") -> str:
    tagged = "\n".join(f'<jd_item id="{index}">{item}</jd_item>'
                       for index, item in enumerate(items, start=1))
    prompt = (
        f"<jd>\n{tagged}\n</jd>\n\n"
        f"JD 已拆为 {len(items)} 条原文。所有引用字段必须逐字复制一整条 <jd_item> 内容。"
    )
    if feedback:
        prompt += "\n\n上一次输出未通过准确性检查：\n- " + "\n- ".join(feedback[:8]) \
                  + "\n请修正后重新输出完整 JSON。"
    return prompt


def _as_list(report: Dict[str, Any], key: str, errors: List[str]) -> List[Dict[str, Any]]:
    value = report.get(key)
    if not isinstance(value, list):
        errors.append(f"{key} 必须是数组")
        return []
    if not all(isinstance(item, dict) for item in value):
        errors.append(f"{key} 的每一项必须是对象")
        return []
    return value


def _quote_ok(value: Any, source_items: set[str]) -> bool:
    return isinstance(value, str) and _norm(value) in source_items


def _source_lookup(items: List[str]) -> Dict[str, str]:
    """用归一化键索引用户原句，最终渲染时恢复成用户粘贴的版本。"""
    return {_norm(item): item for item in items}


def _restore_source_quotes(report: Dict[str, Any], items: List[str]) -> None:
    """把通过校验的引用替换回输入中的原始文字和标点。

    校验层允许全半角等 NFKC 等价形式，防止模型无意义地重试；但用户看到的来源
    索引仍应使用粘贴的原句，而不是模型重新输入的近似版本。
    """
    lookup = _source_lookup(items)

    def restore(value: str) -> str:
        return lookup.get(_norm(value), value)

    overview = report.get("overview", {})
    if isinstance(overview.get("basisQuotes"), list):
        overview["basisQuotes"] = [restore(quote) for quote in overview["basisQuotes"]]
    for section, quote_key in (
        ("tasks", "jdQuote"),
        ("requirements", "jdQuote"),
        ("bonusItems", "jdQuote"),
        ("questionsToConfirm", "basisQuote"),
    ):
        for row in report.get(section, []):
            if isinstance(row, dict) and isinstance(row.get(quote_key), str):
                row[quote_key] = restore(row[quote_key])
    for row in report.get("preparationChecklist", []):
        if isinstance(row, dict) and isinstance(row.get("basisQuotes"), list):
            row["basisQuotes"] = [restore(quote) for quote in row["basisQuotes"]]


def validate(report: Dict[str, Any], items: List[str]) -> List[str]:
    """验证结构、完整 JD 引用与可执行清单；不让模型自证其引用。"""
    errors: List[str] = []
    source_items = {_norm(item) for item in items}
    overview = report.get("overview")
    if not isinstance(overview, dict):
        errors.append("overview 必须是对象")
    else:
        for key in ("roleSummary", "interpretationNote"):
            if not isinstance(overview.get(key), str) or not overview[key].strip():
                errors.append(f"overview.{key} 不能为空")
        overview_quotes = overview.get("basisQuotes")
        if not isinstance(overview_quotes, list) or not overview_quotes:
            errors.append("overview.basisQuotes 必须是非空数组")
        elif not all(_quote_ok(quote, source_items) for quote in overview_quotes):
            errors.append("overview.basisQuotes 含非 JD 原文")

    field_specs = {
        "tasks": (("task", "interpretation", "certainty"), "jdQuote"),
        "requirements": (("requirement", "whyItMatters"), "jdQuote"),
        "bonusItems": (("item", "whyItHelps"), "jdQuote"),
        "questionsToConfirm": (("question", "why"), "basisQuote"),
    }
    for section, (required, quote_key) in field_specs.items():
        rows = _as_list(report, section, errors)
        for index, row in enumerate(rows, start=1):
            for key in required:
                if not isinstance(row.get(key), str) or not row[key].strip():
                    errors.append(f"{section} 第 {index} 项 {key} 不能为空")
            if not _quote_ok(row.get(quote_key), source_items):
                errors.append(f"{section} 第 {index} 项 {quote_key} 不是完整 JD 原文")
        if section == "tasks":
            for index, row in enumerate(rows, start=1):
                if row.get("certainty") not in ("明确", "推断"):
                    errors.append(f"tasks 第 {index} 项 certainty 必须是‘明确’或‘推断’")

    checklist = _as_list(report, "preparationChecklist", errors)
    if len(checklist) < 3:
        errors.append("preparationChecklist 至少需要 3 项")
    if checklist and not any(row.get("priority") == "P0" for row in checklist):
        errors.append("preparationChecklist 至少需要 1 项 P0")
    for index, row in enumerate(checklist, start=1):
        if row.get("priority") not in ("P0", "P1", "P2"):
            errors.append(f"preparationChecklist 第 {index} 项 priority 必须是 P0、P1 或 P2")
        for key in ("action", "deliverable"):
            if not isinstance(row.get(key), str) or not row[key].strip():
                errors.append(f"preparationChecklist 第 {index} 项 {key} 不能为空")
        quotes = row.get("basisQuotes")
        if not isinstance(quotes, list) or not quotes:
            errors.append(f"preparationChecklist 第 {index} 项 basisQuotes 必须是非空数组")
        elif not all(_quote_ok(quote, source_items) for quote in quotes):
            errors.append(f"preparationChecklist 第 {index} 项 basisQuotes 含非 JD 原文")
    return errors


def _quote(text: str) -> str:
    return f"「{text}」"


class _Sources:
    """将长 JD 原文放在文末，正文只保留紧凑的可追溯引用。"""

    def __init__(self):
        self._numbers: Dict[str, int] = {}
        self.items: List[str] = []

    def ref(self, quote: str) -> str:
        normalized = _norm(quote)
        if normalized not in self._numbers:
            self._numbers[normalized] = len(self.items) + 1
            self.items.append(quote)
        return f"[S{self._numbers[normalized]}]"

    def refs(self, quotes: List[str]) -> str:
        return " ".join(self.ref(quote) for quote in quotes)


def _render_rows(rows: List[Dict[str, Any]], label: str, quote_key: str,
                 detail_key: str, sources: _Sources) -> List[str]:
    if not rows:
        return ["- JD 未明确写出。"]
    out: List[str] = []
    for row in rows:
        certainty = f"（{row['certainty']}）" if "certainty" in row else ""
        out.append(f"- **{row[label]}**{certainty} — {row[detail_key]} {sources.ref(row[quote_key])}")
    return out


def render(report: Dict[str, Any]) -> str:
    overview = report["overview"]
    sources = _Sources()
    p0_rows = [row for row in report["preparationChecklist"] if row["priority"] == "P0"]
    lines = [
        "## JD 拆解与面试准备",
        "",
        "### 岗位定位",
        f"**{overview['roleSummary']}** {sources.refs(overview['basisQuotes'])}",
        "",
        f"> {overview['interpretationNote']}",
        "",
        "### 先准备什么",
    ]
    for row in p0_rows:
        lines.append(
            f"- **{row['action']}**：{row['deliverable']} {sources.refs(row['basisQuotes'])}"
        )
    lines.extend([
        "",
        "### 岗位主要在做什么",
        *_render_rows(report["tasks"], "task", "jdQuote", "interpretation", sources),
        "",
        "### 面试需要证明什么",
        *_render_rows(report["requirements"], "requirement", "jdQuote", "whyItMatters", sources),
        "",
        "### 可选加分",
        *_render_rows(report["bonusItems"], "item", "jdQuote", "whyItHelps", sources),
        "",
        "### 面试时值得确认",
    ])
    questions = report["questionsToConfirm"]
    if not questions:
        lines.append("- JD 中未明确写出需要单独确认的边界。")
    else:
        for row in questions:
            lines.append(f"- **{row['question']}** — {row['why']} {sources.ref(row['basisQuote'])}")
    remaining = [row for row in report["preparationChecklist"] if row["priority"] != "P0"]
    if remaining:
        lines.extend(["", "### 再补强"])
        for row in remaining:
            lines.append(
                f"- **{row['priority']}｜{row['action']}**：{row['deliverable']} "
                f"{sources.refs(row['basisQuotes'])}"
            )
    lines.extend(["", "### JD 原文依据"])
    lines.extend(f"- **[S{index}]** {_quote(quote)}" for index, quote in enumerate(sources.items, start=1))
    return "\n".join(lines)


def run(jd_text: str, call_json: Callable[[List[Dict[str, str]]], str]) -> Dict[str, Any]:
    items = split_jd_items(jd_text)
    if len(items) < MIN_ITEMS:
        raise JdDecodeError(
            "JD 里没有拆出足够的职责或要求。请粘贴完整的「岗位职责」和「任职要求」原文，"
            "只写岗位名称无法生成可靠的面试准备清单（这次没有扣积分）。"
        )

    messages = [
        {"role": "system", "content": _system_prompt()},
        {"role": "user", "content": build_user_msg(items)},
    ]
    raw = call_json(messages)
    report = parse(raw) or {}
    errors = validate(report, items) if report else ["输出不是合法 JSON"]
    if errors:
        print(f"↻ JD 拆解第一次没通过校验，重试：{errors[:3]}", flush=True)
        raw = call_json(messages + [{"role": "assistant", "content": raw or ""}, {
            "role": "user", "content": build_user_msg(items, errors),
        }])
        report = parse(raw) or {}
        errors = validate(report, items) if report else ["输出不是合法 JSON"]
    if errors:
        print(f"⚠️ JD 拆解两次都没通过校验：{errors[:3]}", flush=True)
        raise JdDecodeError(
            "这次 JD 拆解没有通过原文依据检查，未生成可能失真的准备建议，也没有扣积分。请再试一次。"
        )
    _restore_source_quotes(report, items)
    return {"report": report, "markdown": render(report)}
