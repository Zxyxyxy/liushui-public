"""简历修改两步走的测试 —— 不调模型，不花钱，秒级。

每个 case 都对应一个真实出现过或预计会出现的失败模式：
最典型的是模型自己补了一个「提升 300%」，用户没核对就投出去了。

用法:
    python3 test_resume_fix.py
"""
import sys

import resume_fix

GREEN, RED, DIM, RESET = "\033[32m", "\033[31m", "\033[2m", "\033[0m"

RESUME = (
    "教育经历\n"
    "某大学 新闻传播 本科 2021-2025\n"
    "实习经历\n"
    "某校园公众号 运营 2023.03-2024.06\n"
    "  负责公众号运营，撰写推文，维护粉丝群\n"
    "  粉丝从 8000 涨到 2.4 万\n"
)

CASES = []


def case(name):
    def wrap(fn):
        CASES.append((name, fn))
        return fn
    return wrap


# ── 第 3 个边界：重写结果里的数字必须有来源 ─────────────────────────────

@case("简历里有的数字保留，模型编的数字换成【待补充】并报出来")
def _():
    out = "独立运营 2.4 万粉校园公众号，单篇平均阅读提升 300%"
    text, flagged = resume_fix.guard_numbers(out, RESUME, "")
    assert "2.4 万" in text, text
    assert "300%" not in text, text
    assert "【待补充" in text, text
    assert flagged == ["300%"], flagged


@case("用户在第二步补充的数字算有来源，不替换")
def _():
    out = "单篇平均阅读从 800 提升至 2600"
    text, flagged = resume_fix.guard_numbers(out, RESUME, "1. 改版前后阅读量：改版前平均 800，改版后 2600")
    assert text == out, text
    assert flagged == [], flagged


@case("只是另一个数字的一部分不算有来源：简历写 8000，模型写 800 要被抓出来")
def _():
    out = "单篇平均阅读 800"
    text, flagged = resume_fix.guard_numbers(out, RESUME, "")
    assert flagged == ["800"], flagged


@case("编号列表和「第 N 条」这类序号不是数据，不替换")
def _():
    out = "1. 独立运营校园公众号\n2. 搭建粉丝群\n见第 3 条"
    text, flagged = resume_fix.guard_numbers(out, RESUME, "")
    assert text == out, text
    assert flagged == [], flagged


# ── 第 2 个边界：追问只能针对简历里真有的经历 ─────────────────────────

@case("追问引用的经历在简历里找不到就丢掉，找得到的保留")
def _():
    raw = {"questions": [
        {"quote": "负责公众号运营，撰写推文，维护粉丝群", "ask": "改版前后单篇平均阅读量分别是多少？"},
        {"quote": "负责抖音账号运营", "ask": "抖音账号有多少粉丝？"},
    ]}
    qs = resume_fix.verify_questions(raw, RESUME)
    assert [q["ask"] for q in qs] == ["改版前后单篇平均阅读量分别是多少？"], qs


@case("重复的追问去掉，最多留 8 个，免得用户面对一长串问卷")
def _():
    q = {"quote": "负责公众号运营，撰写推文，维护粉丝群", "ask": "改版前后单篇平均阅读量分别是多少？"}
    raw = {"questions": [q, dict(q)] + [
        {"quote": "粉丝从 8000 涨到 2.4 万", "ask": f"第 {i} 个问题"} for i in range(1, 12)]}
    qs = resume_fix.verify_questions(raw, RESUME)
    assert len(qs) == 8, len(qs)
    assert [x["ask"] for x in qs].count(q["ask"]) == 1, qs


# ── 第 4 个边界：两步流程，用假模型跑通 ────────────────────────────────

class FakeModel:
    """代替真模型：记下发过去的消息，按顺序返回预先写好的回复。"""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent = []

    def __call__(self, messages):
        self.sent.append(messages)
        return self.replies.pop(0)

    def prompt(self):
        return "\n".join(m["content"] for m in self.sent[-1])


@case("第一步诊断：类别由代码判定、只带这一类的标准、追问清洗后生成回答模板")
def _():
    import json
    model = FakeModel(json.dumps({
        "summary": "经历只写了职责，看不出做得好不好",
        "problems": ["没有粉丝规模和阅读量的变化", "没写自己做了什么动作"],
        "questions": [
            {"quote": "负责公众号运营，撰写推文，维护粉丝群", "ask": "改版前后单篇平均阅读量分别是多少？"},
            {"quote": "负责抖音账号运营", "ask": "抖音有多少粉丝？"},
        ],
    }, ensure_ascii=False))
    d = resume_fix.diagnose(RESUME, "用户运营实习", model)
    assert d["category"] == "ops", d["category"]
    sent = model.prompt()
    assert "运营" in sent and "只写「负责公众号运营、撰写推文」" in sent, "没带上运营这一类的常见坑"
    assert "投行" not in sent and "DCF" not in sent, "把别的行业的标准也塞进去了"
    assert [q["ask"] for q in d["questions"]] == ["改版前后单篇平均阅读量分别是多少？"], d["questions"]
    assert "1. " in d["answers_template"] and "负责公众号运营" in d["answers_template"], d["answers_template"]
    assert "抖音" not in d["markdown"], "编造的追问出现在了卡片里"
    assert "没有粉丝规模" in d["markdown"], d["markdown"]


@case("第一步模型返回的不是 JSON：明确报失败，不给一张空卡片")
def _():
    try:
        resume_fix.diagnose(RESUME, "用户运营实习", FakeModel("好的，我来帮你看看这份简历……"))
    except resume_fix.ResumeFixError as e:
        assert "诊断" in str(e), e
        return
    raise AssertionError("没有报错")


ANSWERS = "1. 【负责公众号运营，撰写推文，维护粉丝群】改版前后单篇平均阅读量分别是多少？\n答：改版前 800，改版后 2600"


@case("第二步重写：用户补充的数字保留，编出来的换掉并在结尾说明")
def _():
    model = FakeModel(
        "## 完整优化版简历\n"
        "- 独立运营 2.4 万粉校园公众号，重构选题机制后单篇平均阅读从 800 提升至 2600，"
        "带动月度新增粉丝 1500 人\n")
    r = resume_fix.rewrite(RESUME, "用户运营实习", ANSWERS, model)
    assert "改版后 2600" in model.prompt(), "用户的回答没有发给模型"
    md = r["markdown"]
    assert "从 800 提升至 2600" in md, md
    assert "1500" not in md.split("## 完整优化版简历")[1].split("\n## ")[0], md
    assert r["flagged"] == ["1500 人"], r["flagged"]
    assert "1500 人" in md[md.index("【待补充】"):], "结尾没有说明哪些数字被换掉"


@case("问题文字里的数字是模型写的，不算来源；只有「答：」后面用户写的才算")
def _():
    answers = "1. 【粉丝从 8000 涨到 2.4 万】单篇阅读是否超过 5 万？\n答：\n\n2. 【负责公众号运营，撰写推文，维护粉丝群】建了几个群？\n答：6 个"
    r = resume_fix.rewrite(RESUME, "用户运营实习", answers,
                           FakeModel("## 完整优化版简历\n- 单篇阅读破 5 万，搭建 6 个分层粉丝群\n"))
    assert r["flagged"] == ["5 万"], r["flagged"]


@case("没填补充数据就是免费的第一步；填了（哪怕答案都空着）就是扣积分的第二步")
def _():
    assert resume_fix.stage({"resume": RESUME, "target_role": "运营"}) == "diagnose"
    assert resume_fix.stage({"resume": RESUME, "target_role": "运营", "answers": "（未提供）"}) == "diagnose"
    assert resume_fix.stage({"resume": RESUME, "target_role": "运营", "answers": "  "}) == "diagnose"
    assert resume_fix.stage({"resume": RESUME, "target_role": "运营", "answers": "1. 【x】建了几个群？\n答："}) == "rewrite"
    assert resume_fix.stage({"resume": RESUME, "target_role": "运营", "answers": "粉丝 2.4 万"}) == "rewrite"
    assert resume_fix.price("diagnose", 12) == 0
    assert resume_fix.price("rewrite", 12) == 12


def main():
    bad = 0
    for name, fn in CASES:
        try:
            fn()
            print("  %s✓%s %s" % (GREEN, RESET, name))
        except AssertionError as e:
            bad += 1
            print("  %s✗ %s%s" % (RED, name, RESET))
            print("    %s%s%s" % (DIM, str(e)[:200], RESET))
    print()
    if bad:
        print("%s%d / %d 个 case 失败%s" % (RED, bad, len(CASES), RESET))
        return 1
    print("%s全部 %d 个 case 通过。%s" % (GREEN, len(CASES), RESET))
    return 0


if __name__ == "__main__":
    sys.exit(main())
