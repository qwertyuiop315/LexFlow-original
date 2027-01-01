import pytest

from scripts import p14_calculate as calc
from scripts.p14_compare import consensus


def row(question, a, b):
    return {
        "question": question,
        "evidence": {"E1": a, "E2": b},
        "documents": {"E1": "a", "E2": "a"},
    }


@pytest.mark.parametrize(
    ("q", "a", "b", "expected"),
    [
        ("成本与运费合计多少元？", "成本1.2万元", "运费2,000.33元", "14000.33元"),
        ("收入扣除成本还剩多少万元？", "收入2亿元", "支出10000元", "19999万元"),
        ("登记到交付相差几天？", "2024年2月28日登记", "2024年3月1日交付", "2天"),
        ("登记与交付相差几个月？", "2023年12月登记", "2024年2月交付", "2个月"),
    ],
)
def test_recompute_exact_units_and_spans(q, a, b, expected):
    r = row(q, a, b)
    result = calc.compute(r, [1, 2])
    assert result["answer"] == expected + "[E1][E2]"
    for span in result["spans"]:
        assert r["evidence"][span["key"]][span["start"] : span["end"]] == span["text"]
    r["documents"]["E2"] = "b"
    assert calc.compute(r, [1, 2]) is None


@pytest.mark.parametrize("indices", [[1, 1], [True, 2], [1, 3], [0, 1], [2, 1]])
def test_bad_reference_and_direction(indices):
    assert calc.compute(row("收入扣除支出剩多少元？", "收入80元", "支出20元"), indices) is None


def test_no_approximation_or_invalid_date():
    assert calc.compute(row("成本和运费合计多少元？", "成本约为900元", "运费100元"), [1, 2]) is None
    assert calc.compute(row("时间相差几天？", "2023年2月29日", "2023年3月2日"), [1, 2]) is None
    assert calc.operation("公司合计罚款多少元？") is None
    r = row("土壤污染损害与噪声损害合计多少元？", "土壤污染损害800元", "噪声损害100元")
    assert calc.shortlist(r)["answer"] == "900元[E1][E2]"


def test_consensus_requires_literal_amount_and_matching_citation():
    r = row("损失多少元？", "损失180元", "支出80元")
    assert consensus(r, "80元[E1]", "80元[E1]") == "材料不足"
    assert consensus(r, "80元[E2]", "80元[E1]") == "材料不足"
    assert consensus(r, "180元[E1]", "180元[E1]。") == "180元[E1]"
