import json
import unittest

import jd_decode


JD = """岗位职责：
1. 支持增长实验设计、上线和效果复盘。
2. 与产品、运营团队协作，推动实验结论落地。
任职要求：
1. 熟悉 SQL，能够独立完成数据提取和分析。
2. 具备结构化分析能力和跨团队沟通能力。
3. 有互联网增长相关实习经历者优先。"""

ITEMS = [
    "支持增长实验设计、上线和效果复盘",
    "与产品、运营团队协作，推动实验结论落地",
    "熟悉 SQL，能够独立完成数据提取和分析",
    "具备结构化分析能力和跨团队沟通能力",
    "有互联网增长相关实习经历者优先",
]

INLINE_JD = """职位描述：1、支持 3.5 年以上用户增长项目的实验设计；2、与产品、运营团队协作推动实验结论落地。
职位要求：1、本科及以上学历；2、熟悉 SQL 数据分析，5,000 万级数据需能说明口径；3、有增长实习经历者优先。"""

INLINE_ITEMS = [
    "支持 3.5 年以上用户增长项目的实验设计",
    "与产品、运营团队协作推动实验结论落地",
    "本科及以上学历",
    "熟悉 SQL 数据分析，5,000 万级数据需能说明口径",
    "有增长实习经历者优先",
]

ONE_LINE_JD = "岗位职责：1. 设计增长实验方案 2. 推动实验结论落地。任职要求：1. 熟悉 SQL 数据分析 2. 本科及以上学历"

ONE_LINE_ITEMS = [
    "设计增长实验方案",
    "推动实验结论落地",
    "熟悉 SQL 数据分析",
    "本科及以上学历",
]


def report(quote_override=None):
    quote = quote_override or ITEMS[0]
    return {
        "overview": {
            "roleSummary": "岗位围绕增长实验的数据分析、协作推进和复盘开展工作。",
            "interpretationNote": "岗位定位由职责和任职要求原文概括，不补充 JD 未写的业务目标。",
            "basisQuotes": [ITEMS[0], ITEMS[1]],
        },
        "tasks": [
            {"task": "推动增长实验从设计到复盘", "jdQuote": quote,
             "interpretation": "准备一段能讲清假设、指标、上线和复盘的项目案例。", "certainty": "明确"},
            {"task": "协作推动结论落地", "jdQuote": ITEMS[1],
             "interpretation": "准备说明如何与产品和运营对齐结论并推动后续动作。", "certainty": "明确"},
        ],
        "requirements": [
            {"requirement": "SQL 数据提取与分析", "jdQuote": ITEMS[2],
             "whyItMatters": "面试可能要求说明分析过程和数据口径。"},
            {"requirement": "结构化分析与跨团队沟通", "jdQuote": ITEMS[3],
             "whyItMatters": "需要用案例说明分析和协作方式。"},
        ],
        "bonusItems": [
            {"item": "互联网增长实习经历", "jdQuote": ITEMS[4],
             "whyItHelps": "这是 JD 明确标注的优先条件。"},
        ],
        "questionsToConfirm": [
            {"question": "这个岗位当前最关注哪些增长环节和指标？", "why": "会影响项目案例和指标准备的侧重。", "basisQuote": ITEMS[0]},
        ],
        "preparationChecklist": [
            {"priority": "P0", "action": "整理一个增长实验项目", "deliverable": "一页包含假设、指标、行动和复盘的案例提纲", "basisQuotes": [ITEMS[0]]},
            {"priority": "P0", "action": "复习 SQL 常用查询和口径", "deliverable": "能口头解释一次数据提取和分析过程", "basisQuotes": [ITEMS[2]]},
            {"priority": "P1", "action": "准备一次跨团队协作案例", "deliverable": "说明协作对象、分歧、个人动作和落地结果", "basisQuotes": [ITEMS[1], ITEMS[3]]},
        ],
    }


class JdDecodeTests(unittest.TestCase):
    def test_split_items_removes_section_headings_and_keeps_source_lines(self):
        self.assertEqual(jd_decode.split_jd_items(JD), ITEMS)

    def test_split_items_preserves_inline_numbered_items_and_decimal_numbers(self):
        self.assertEqual(jd_decode.split_jd_items(INLINE_JD), INLINE_ITEMS)

    def test_split_items_removes_inline_section_headings(self):
        self.assertEqual(jd_decode.split_jd_items(ONE_LINE_JD), ONE_LINE_ITEMS)

    def test_run_renders_all_ep01_sections_from_grounded_json(self):
        calls = []

        def call_json(messages):
            calls.append(messages)
            return json.dumps(report(), ensure_ascii=False)

        result = jd_decode.run(JD, call_json)
        self.assertEqual(len(calls), 1)
        self.assertIn("### 先准备什么", result["markdown"])
        self.assertIn("### 岗位主要在做什么", result["markdown"])
        self.assertIn("### 面试需要证明什么", result["markdown"])
        self.assertIn("### 可选加分", result["markdown"])
        self.assertIn("### 面试时值得确认", result["markdown"])
        self.assertIn("### JD 原文依据", result["markdown"])
        self.assertIn("[S1]", result["markdown"])
        self.assertIn("「熟悉 SQL，能够独立完成数据提取和分析」", result["markdown"])

    def test_unquoted_source_line_is_retried_then_rejected(self):
        invalid = json.dumps(report("精通 SQL 和 Python"), ensure_ascii=False)
        with self.assertRaises(jd_decode.JdDecodeError):
            jd_decode.run(JD, lambda _: invalid)

    def test_missing_p0_is_retried_then_rejected(self):
        invalid = report()
        for item in invalid["preparationChecklist"]:
            item["priority"] = "P1"
        raw = json.dumps(invalid, ensure_ascii=False)
        with self.assertRaises(jd_decode.JdDecodeError):
            jd_decode.run(JD, lambda _: raw)

    def test_empty_confirmation_section_does_not_invent_a_question(self):
        decoded = report()
        decoded["questionsToConfirm"] = []
        markdown = jd_decode.render(decoded)
        self.assertIn("JD 中未明确写出需要单独确认的边界", markdown)
        self.assertNotIn("可确认团队业务目标和岗位成功标准", markdown)

    def test_normalized_quote_is_rendered_with_the_user_source_text(self):
        source = "岗位职责：\n1. 熟悉 ＳＱＬ 数据分析。\n2. 推动实验结论落地。"
        items = jd_decode.split_jd_items(source)
        decoded = report()
        decoded["overview"]["basisQuotes"] = [items[0], items[1]]
        decoded["tasks"][0]["jdQuote"] = "熟悉 SQL 数据分析"
        decoded["tasks"][1]["jdQuote"] = items[1]
        decoded["requirements"][0]["jdQuote"] = items[0]
        decoded["requirements"][1]["jdQuote"] = items[1]
        decoded["bonusItems"] = []
        decoded["questionsToConfirm"][0]["basisQuote"] = items[0]
        decoded["preparationChecklist"] = [
            {"priority": "P0", "action": "整理 SQL 案例", "deliverable": "一段分析过程", "basisQuotes": [items[0]]},
            {"priority": "P1", "action": "整理协作案例", "deliverable": "一段推进经历", "basisQuotes": [items[1]]},
            {"priority": "P2", "action": "复盘职责", "deliverable": "一份准备清单", "basisQuotes": [items[1]]},
        ]
        raw = json.dumps(decoded, ensure_ascii=False)
        result = jd_decode.run(source, lambda _: raw)
        self.assertIn("「熟悉 ＳＱＬ 数据分析」", result["markdown"])
        self.assertNotIn("「熟悉 SQL 数据分析」", result["markdown"])


if __name__ == "__main__":
    unittest.main()
