"""Synthetic regression examples, independent of any evaluation pack."""

import pytest

from app.services.p15_facts import answer, rank


def test_offsets_and_reranking():
    q = "二审判赔违约金多少元？"
    evidence = {
        "E2": "😀记录。\r\n  二审判赔违约金12,500.50元，限10日内支付。",
        "E1": "一审判赔违约金30万元。",
    }
    rows = rank(q, evidence)
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    assert {r["text"] for r in rows} == {"12,500.50元", "10日", "30万元"}
    for r in rows:
        s = evidence[r["key"]]
        assert 0 <= r["quote_start"] <= r["start"] < r["end"] <= r["quote_end"] <= len(s)
        assert s[r["quote_start"] : r["quote_end"]] == r["quote"]
        assert s[r["start"] : r["end"]] == r["text"]
        assert isinstance(r["score"], float)
    best = rows[0]
    assert (best["stage"], best["event"], best["actor"]) == ("二审", "裁判给付", "")
    assert best["quote"] == "二审判赔违约金12,500.50元，限10日内支付"
    assert answer(q, evidence) == "12,500.50元[E2]"


def test_value_types():
    rows = rank(
        "持股比例是多少？",
        {"E1": "2024年2月29日，甲方持股20.5％，共三万股。授权期限为12个月。出资额50万元。"},
    )
    assert {r["text"]: r["kind"] for r in rows} == {
        "2024年2月29日": "date",
        "20.5％": "ratio",
        "三万股": "count",
        "12个月": "duration",
        "50万元": "amount",
    }
    assert rows[0]["text"] == "20.5％"


@pytest.mark.parametrize(
    ("question", "doc", "expected"),
    [
        ("甲方已支付多少元？", "甲方已向乙方支付100元。", "100元[E1]"),
        ("买方应付多少元？", "买方已付50元，合同约定买方应付100元。", "100元[E1]"),
        ("乙公司支付多少元？", "甲公司支付60元，乙公司支付70元。", "70元[E1]"),
        ("二审判赔多少元？", "一审判赔50元，二审改判80元。", "80元[E1]"),
        ("实际支付多少元？", "合同应付100元，已付60元。", "60元[E1]"),
        ("甲方垫付的哪项费用折抵了部分租金？", "甲方垫付的维修费折抵了部分租金。", "维修费[E1]"),
        ("合同签署日期是哪天？", "合同于2024年2月29日签署。", "2024年2月29日[E1]"),
    ],
)
def test_extractive_answer(question, doc, expected):
    assert answer(question, {"E1": doc}) == expected


@pytest.mark.parametrize(
    ("question", "doc"),
    [
        ("甲方已支付多少元？", "乙方已向甲方支付100元。"),
        ("甲方已支付多少元？", "甲方尚未支付100元。"),
        ("甲方已支付多少元？", "甲方声称已支付100元。"),
        ("甲方已支付多少元？", "甲方已支付100元。乙方否认收到甲方支付的100元。"),
        ("甲方已支付多少元？", "甲方已支付100元。甲方已支付200元。"),
        ("甲方已支付多少元？", "甲方已支付约100元。"),
        ("第二笔货款多少元？", "第一笔货款为100元。"),
        ("二审判赔多少元？", "一审判赔30万元。"),
        ("二审判赔经济损失多少元？", "二审判令甲方赔偿违约金100元。"),
        ("甲方实际缴清罚款多少元？", "甲方应支付罚款1000元。"),
        ("合同签署日期是哪天？", "合同于2023年2月29日签署。"),
        ("合同签署日期是哪天？", "合同于2023年2月签署。"),
        ("甲方交付多少台？", "甲方交付30件。"),
        ("合同价款与已付款相差多少元？", "合同价款200元，已付款30元。"),
    ],
)
def test_abstention(question, doc):
    assert answer(question, {"E1": doc}) == "材料不足"


def test_stable_tie_and_empty():
    assert answer("甲方已支付多少元？", {}) == "材料不足"
    assert (
        answer("甲方已支付多少元？", dict.fromkeys(["E10", "E2"], "甲方已支付200元。"))
        == "200元[E2]"
    )


@pytest.mark.parametrize(
    ("question", "evidence"),
    [
        ("", {}),
        ("查询", {"E1]": "1元"}),
        ("查询", {"E0": "1元"}),
        ("查询", {"E1": None}),
        ("查询", {"E1": "a" * 2_000_001}),
    ],
)
def test_bad_input(question, evidence):
    with pytest.raises(ValueError):
        rank(question, evidence)


def test_ordinals_are_anchors_not_counts():
    q = "第二笔货款多少元？"
    evidence = {"E1": "第一笔货款200元，第二笔货款100元。"}
    rows = rank(q, evidence)
    assert [(r["text"], r["supported"]) for r in rows] == [("100元", True), ("200元", False)]


def test_scale_and_thousands():
    assert answer("判赔多少元？", {"E1": "判赔12百万元。"}) == "12百万元[E1]"
    assert rank("判赔多少元？", {"E1": "判赔1,23元。"}) == []


@pytest.mark.parametrize("amount", ["100至200元", "100元到200元", "100元～200元"])
def test_range_not_point(amount):
    assert answer("甲方已支付多少元？", {"E1": f"甲方已支付{amount}。"}) == "材料不足"


def test_date_event_outweighs_repeated_subject():
    evidence = {"E1": "甲方于2024年3月1日为光纤控制设备申请登记，并于2024年4月2日公告。"}
    q = "甲方的光纤控制设备何日公告？"
    assert rank(q, evidence)[0]["text"] == "2024年4月2日"
    assert answer(q, evidence) == "2024年4月2日[E1]"


def test_ordinal_and_deadline_in_separate_clauses():
    evidence = {"E1": "第二份许可于2024年3月1日出具，许可期限自2024年4月1日至2025年3月31日。"}
    assert answer("第二份许可的截止日期是哪天？", evidence) == "2025年3月31日[E1]"
