"""岗位分类和行业标准表的测试 —— 不调模型，秒级。

期望值都是人工判断写下的，不是照着代码算出来的。

用法:
    python3 test_resume_playbook.py
"""
import sys

import resume_playbook as rp

GREEN, RED, DIM, RESET = "\033[32m", "\033[31m", "\033[2m", "\033[0m"
CASES = []


def case(name):
    def wrap(fn):
        CASES.append((name, fn))
        return fn
    return wrap


def expect_all(pairs):
    wrong = [(role, want, rp.classify(role, "")) for role, want in pairs if rp.classify(role, "") != want]
    assert not wrong, "；".join(f"「{r}」应为 {w}，实际 {g}" for r, w, g in wrong)


@case("岗位名末尾的中心词决定类别")
def _():
    expect_all([
        ("后端开发实习", "tech"),
        ("算法工程师", "tech"),
        ("AI 产品经理", "product"),
        ("数据产品经理", "product"),
        ("产品运营", "ops"),
        ("用户运营实习生", "ops"),
        ("数据分析师", "data"),
        ("品牌策划", "marketing"),
        ("战略咨询顾问", "consulting"),
        ("UI/UX 设计师", "design"),
    ])


@case("机构和行业比岗位名更决定写法：金融机构、国企央企、快消管培优先")
def _():
    expect_all([
        ("中信证券 投行分析师", "finance"),
        ("行业研究员", "finance"),
        ("招商银行 管培生", "finance"),
        ("基金公司 研究助理", "finance"),
        ("国家电网 信息技术岗", "soe"),
        ("中海油 财务岗", "soe"),
        ("央企 管培生", "soe"),
        ("宝洁 管培生", "fmcg"),
        ("快消管培生", "fmcg"),
        ("联合利华 市场管培", "fmcg"),
    ])


OPS_RESUME = "实习经历\n某校园公众号 运营\n  负责公众号运营，策划社群活动，粉丝从 8000 涨到 2.4 万\n"


@case("岗位认不出就返回 general，不拿简历去猜；只有没填岗位时才参考简历")
def _():
    assert rp.classify("律师助理", OPS_RESUME) == "general", rp.classify("律师助理", OPS_RESUME)
    assert rp.classify("", OPS_RESUME) == "ops", rp.classify("", OPS_RESUME)
    assert rp.classify("（未提供）", OPS_RESUME) == "ops", rp.classify("（未提供）", OPS_RESUME)
    assert rp.classify("", "") == "general"


@case("岗位栏后面附了联网整理的岗位画像时，只按第一行的岗位名分类")
def _():
    role = ("用户运营实习\n\n【岗位画像：联网整理的公开招聘信息，仅供参考】\n核心职责：\n"
            "- 配合产品经理推进需求\n- 用 SQL 做数据分析")
    assert rp.classify(role, "") == "ops", rp.classify(role, "")


TEN = {"tech", "product", "ops", "data", "marketing", "finance", "consulting", "fmcg", "soe", "design"}


@case("10 类加通用，每一类都写齐：看重什么、关键词、常见坑、改写示例")
def _():
    assert set(rp.PLAYBOOK) == TEN | {"general"}, sorted(set(rp.PLAYBOOK) ^ (TEN | {"general"}))
    for cat, p in rp.PLAYBOOK.items():
        assert p["name"], cat
        assert len(p["focus"]) >= 3, f"{cat} 看重什么不到 3 条"
        assert len(p["keywords"]) >= 5, f"{cat} 关键词不到 5 个"
        assert len(p["pitfalls"]) >= 3, f"{cat} 常见坑不到 3 条"
        ex = p["example"]
        assert ex["before"] and ex["data"] and ex["after"], f"{cat} 示例不完整"


@case("示例自己也得遵守不编数字：改后的每个数字都要在改前或补充数据里出现")
def _():
    import resume_fix
    bad = []
    for cat, p in rp.PLAYBOOK.items():
        ex = p["example"]
        _, flagged = resume_fix.guard_numbers(ex["after"], ex["before"], ex["data"])
        if flagged:
            bad.append(f"{cat}：{flagged}")
    assert not bad, "；".join(bad)


def main():
    bad = 0
    for name, fn in CASES:
        try:
            fn()
            print("  %s✓%s %s" % (GREEN, RESET, name))
        except AssertionError as e:
            bad += 1
            print("  %s✗ %s%s" % (RED, name, RESET))
            print("    %s%s%s" % (DIM, str(e)[:400], RESET))
    print()
    if bad:
        print("%s%d / %d 个 case 失败%s" % (RED, bad, len(CASES), RESET))
        return 1
    print("%s全部 %d 个 case 通过。%s" % (GREEN, len(CASES), RESET))
    return 0


if __name__ == "__main__":
    sys.exit(main())
