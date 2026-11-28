"""JD 匹配上线管线的测试 —— 用假模型，不调真模型，秒级。

判定质量（判得对不对）不在这里测，那是 run_eval.py + eval.jsonl 用真模型跑的事。
这里只管接线：分条、校验、算分、重试、出错时不把坏结果交给用户。

用法:
    python3 test_jd_match.py
"""
import json
import sys
from datetime import date

import jd_match

GREEN, RED, DIM, RESET = "\033[32m", "\033[31m", "\033[2m", "\033[0m"
CASES = []


def case(name):
    def wrap(fn):
        CASES.append((name, fn))
        return fn
    return wrap


RESUME = (
    "教育经历\n"
    "某大学 计算机科学 本科 2021-2025\n"
    "实习经历\n"
    "某公司 后端开发实习 2024.06-2024.09\n"
    "  使用 Python 和 MySQL 开发订单查询接口\n"
)
JD = "任职要求：\n1、本科及以上学历，计算机相关专业；\n2、熟悉 Go 语言者优先；\n3、良好的沟通能力。"
REQS = ["本科及以上学历，计算机相关专业", "熟悉 Go 语言者优先", "良好的沟通能力"]


class FakeModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent = []

    def __call__(self, messages):
        self.sent.append(messages)
        return self.replies.pop(0)


def good_report(score=95):
    return json.dumps({
        "overall": {"score": score, "verdict": "strong", "oneLine": "学历专业对口，缺 Go 经验"},
        "requirements": [
            {"requirement": REQS[0], "status": "matched",
             "evidence": {"quote": "某大学 计算机科学 本科 2021-2025", "section": "教育经历"}},
            {"requirement": REQS[1], "status": "gap", "severity": "minor", "suggestion": "简历里没有 Go 的经历"},
            {"requirement": REQS[2], "status": "unknown", "whyUnclear": "沟通能力无法从简历文本判断"},
        ],
        "meta": {"jdRequirementCount": 3},
    }, ensure_ascii=False)


@case("分数和结论由规则从逐条判定算出，不用模型自己报的分")
def _():
    r = jd_match.run(RESUME, JD, FakeModel(good_report(score=95)))
    assert r["derived"] == {"score": 67, "verdict": "fit"}, r["derived"]


def fake_quote_report():
    """引用了简历里没有的话：最典型的幻觉。"""
    d = json.loads(good_report())
    d["requirements"][0]["evidence"]["quote"] = "985 计算机硕士"
    return json.dumps(d, ensure_ascii=False)


@case("模型引用了简历里没有的话：重试一次，重试合格就用重试的结果")
def _():
    model = FakeModel(fake_quote_report(), good_report())
    r = jd_match.run(RESUME, JD, model)
    assert len(model.sent) == 2, f"调了 {len(model.sent)} 次"
    assert r["report"]["requirements"][0]["evidence"]["quote"] == "某大学 计算机科学 本科 2021-2025"


def missing_one_report():
    """漏了一条要求：覆盖不变量挂掉。"""
    d = json.loads(good_report())
    d["requirements"] = d["requirements"][:2]
    return json.dumps(d, ensure_ascii=False)


@case("重试后还不合格：报错，不把坏结果交给用户")
def _():
    model = FakeModel(missing_one_report(), missing_one_report())
    try:
        jd_match.run(RESUME, JD, model)
    except jd_match.JdMatchError as e:
        assert len(model.sent) == 2, f"调了 {len(model.sent)} 次"
        assert "不扣积分" in str(e) or "没有扣积分" in str(e), e
        return
    raise AssertionError("没有报错")


@case("JD 只有一个岗位名、拆不出至少 2 条要求：不调模型，直接提示贴完整 JD")
def _():
    model = FakeModel()
    try:
        jd_match.run(RESUME, "字节 产品岗", model)
    except jd_match.JdMatchError as e:
        assert model.sent == [], "不该调模型"
        assert "任职要求" in str(e), e
        return
    raise AssertionError("没有报错")


@case("用户消息注入评测日期，供判断‘在读/目前/仍在职’等时效条件")
def _():
    message = jd_match.build_user_msg(RESUME, REQS)
    assert f"<as_of_date>{date.today().isoformat()}</as_of_date>" in message, message


@case("匹配提示词要求复合硬条件全部满足，并按评测日期核验当前状态")
def _():
    prompt = jd_match._system_prompt()
    assert "所有必需部分都满足才能判 `matched`" in prompt
    assert "毕业或离职日期早于 `<as_of_date>`" in prompt
    assert "不能只引用本科专业就判满足" in prompt


@case("当前在读条件：毕业结束日期早于评测日时，阻止错误的 matched")
def _():
    resume = "教育经历\n某大学 计算机科学 本科 2022.09-2026.06\n实习经历\n后端实习"
    report = {
        "overall": {"score": 100, "verdict": "strong", "oneLine": "学历专业对口"},
        "requirements": [{
            "requirement": "本科及以上学历在读,计算机相关专业优先",
            "status": "matched",
            "evidence": {"quote": "某大学 计算机科学 本科 2022.09-2026.06", "section": "教育经历"},
        }],
    }
    changed = jd_match.apply_temporal_guards(
        report, [report["requirements"][0]["requirement"]], resume, date(2026, 11, 16))
    assert len(changed) == 1, changed
    item = report["requirements"][0]
    assert item["status"] == "gap", item
    assert item["severity"] == "blocking", item
    assert "2026.06" in item["suggestion"], item
    assert "evidence" not in item, item
    assert jd_match.verdict.derive(report["requirements"])["verdict"] == "stretch"


@case("当前在读条件：明确毕业日期也覆盖模型返回的 unknown")
def _():
    resume = "教育经历\n某大学 计算机科学 本科 2022.09-2026.06\n实习经历\n后端实习"
    requirement = "本科及以上学历在读,计算机相关专业优先"
    report = {"overall": {}, "requirements": [{
        "requirement": requirement,
        "status": "unknown",
        "whyUnclear": "当前就读状态无法判断",
    }]}
    jd_match.apply_temporal_guards(report, [requirement], resume, date(2026, 11, 16))
    item = report["requirements"][0]
    assert item["status"] == "gap", item
    assert item["severity"] == "blocking", item
    assert "whyUnclear" not in item, item


@case("当前毕业年份缺少月份时保持 unknown，不猜测毕业是否早于评测日")
def _():
    resume = "教育经历\n某大学 本科 2022-2026\n实习经历\n后端实习"
    state, _ = jd_match._education_status(resume, date(2026, 11, 16))
    assert state == "unknown", state


@case("中文年月格式的已毕业时间可被读取")
def _():
    resume = "教育经历\n某大学 本科 2022年9月-2024年6月\n实习经历\n后端实习"
    state, evidence = jd_match._education_status(resume, date(2026, 11, 16))
    assert state == "ended", state
    assert evidence == "2022年9月-2024年6月", evidence


@case("JD 匹配主流程会把明确毕业时间对应的 unknown 改成 blocking gap")
def _():
    resume = "教育经历\n某大学 计算机科学 本科 2000.09-2004.06\n实习经历\n后端实习\n技能特长\nGo\nMySQL"
    jd = "本科及以上学历在读，计算机相关专业优先\n熟悉 Go 语言\n熟悉 MySQL"
    items = jd_match.dedupe_keep_order(jd_match.split_requirements(jd))
    model = FakeModel(json.dumps({
        "overall": {"score": 60, "verdict": "stretch", "oneLine": "当前状态不确定"},
        "requirements": [
            {"requirement": items[0], "status": "unknown", "whyUnclear": "无法判断当前在读"},
            {"requirement": items[1], "status": "matched", "evidence": {"quote": "Go", "section": "技能"}},
            {"requirement": items[2], "status": "matched", "evidence": {"quote": "MySQL", "section": "技能"}},
        ],
    }, ensure_ascii=False))
    result = jd_match.run(resume, jd, model)
    first = result["report"]["requirements"][0]
    assert first["status"] == "gap", first
    assert first["severity"] == "blocking", first
    assert result["derived"]["verdict"] == "stretch", result["derived"]


@case("明示当前在读时，学籍日期校验不阻断 matched")
def _():
    resume = "教育经历\n某大学 计算机科学 本科 2022.09-2027.06（在读）\n实习经历\n后端实习"
    state, _ = jd_match._education_status(resume, date(2026, 11, 16))
    assert state == "active", state


@case("结果卡片：显示规则算的分不显示模型报的分；每条要求都出现，附原话、缺口补法、无法判断的原因")
def _():
    report = json.loads(good_report(score=95))
    md = jd_match.render(report, {"score": 67, "verdict": "fit"})
    assert "67" in md and "95" not in md, md
    for req in ["本科及以上学历", "熟悉 Go 语言者优先", "良好的沟通能力"]:
        assert req in md, f"漏了要求：{req}"
    assert "某大学 计算机科学 本科 2021-2025" in md, "满足的要求没附简历原话"
    assert "简历里没有 Go 的经历" in md, "缺口没写补法"
    assert "沟通能力无法从简历文本判断" in md, "无法判断的没写原因"
    assert "学历专业对口，缺 Go 经验" in md, "没有一句话结论"
    r = jd_match.run(RESUME, JD, FakeModel(good_report()))
    assert r["markdown"] == jd_match.render(r["report"], r["derived"]), "run 没用 render 生成卡片"


def main():
    bad = 0
    for name, fn in CASES:
        try:
            fn()
            print("  %s✓%s %s" % (GREEN, RESET, name))
        except AssertionError as e:
            bad += 1
            print("  %s✗ %s%s" % (RED, name, RESET))
            print("    %s%s%s" % (DIM, str(e)[:300], RESET))
    print()
    if bad:
        print("%s%d / %d 个 case 失败%s" % (RED, bad, len(CASES), RESET))
        return 1
    print("%s全部 %d 个 case 通过。%s" % (GREEN, len(CASES), RESET))
    return 0


if __name__ == "__main__":
    sys.exit(main())
