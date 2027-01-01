"""Reference cases for the dossier's local extraction and retrieval paths."""

import pytest

from app.services.dossier_analysis import analyze, search


def parts(*texts):
    return [
        {"id": i, "document_id": 10 + i, "version": 1, "start": 103, "end": 103 + len(t), "text": t}
        for i, t in enumerate(texts, 1)
    ]


def test_amendment_opposition_and_order():
    passages = parts(
        "  补充协议约定A项目交付日期顺延至2026年4月15日。",
        "乙方明确不同意A项目延期交付。",
        "📄 甲方与乙方约定A项目交付日期为2026年3月10日。",
    )
    result = analyze(passages)
    events = result["events"]
    assert [e["date"] for e in events] == ["2026-03-10", "2026-04-15", ""]
    assert [e["stance"] for e in events] == ["陈述", "变更", "否定或异议"]
    assert events[0]["subject"] == "甲方、乙方"
    assert not result["limited"]
    assert {"name": "乙方", "passage_ids": [2, 3]} in result["entities"]
    assert {"name": "A项目", "passage_ids": [1, 2, 3]} in result["entities"]
    for e in events:
        p = passages[e["passage_id"] - 1]
        assert p["text"][e["start"] - p["start"] : e["end"] - p["start"]] == e["quote"]
    pairs = {(pair["left"], pair["right"]) for pair in result["conflicts"]}
    assert (0, 1) in pairs and (1, 2) in pairs


@pytest.mark.parametrize(
    "a,b",
    [
        ("甲方支付1.20万元。", "甲方支付12,000.00元。"),
        ("甲方支付100元。", "乙方支付200元。"),
        ("甲方支付首款100元。", "甲方支付尾款200元。"),
        ("A项目约定3万元合同总价。", "B项目约定4万元合同总价。"),
        ("甲方2026-01-03支付100元。", "甲方2026-02-01支付200元。"),
        ("甲方应于2026-01-03交付。", "甲方实际于2026-02-01交付。"),
        ("乙方是否同意延期交付？", "乙方不同意延期交付。"),
        ("乙方交付V1.0。", "乙方未交付V2.0。"),
        ("【自然人_001】支付100元。", "【自然人_001】支付200元。"),
        ("合同额为200元。", "2025-02-29期间款项为100元。"),
    ],
)
def test_unrelated_or_equivalent_values_are_not_discrepancies(a, b):
    assert not analyze(parts(a, b))["conflicts"]


def test_money_dates_and_scoped_pseudonyms():
    result = analyze(
        parts(
            "甲方支付1.2万元。",
            "甲方支付2万元。",
            "【企业_001】于2026年02月29日表示同意。",
            "【企业_001】于2024年02月29日签署。",
        )
    )
    assert [e["amount"] for e in result["events"] if e["amount"]] == ["12000元", "20000元"]
    assert "金额" in result["conflicts"][0]["reason"]
    assert [e["date"] for e in result["events"] if e["date"]] == ["2024-02-29"]
    masked = [e for e in result["entities"] if "企业" in e["name"]]
    assert len(masked) == 2 and all(len(e["passage_ids"]) == 1 for e in masked)


def test_same_document_is_not_a_cross_document_conflict():
    p = parts("甲方支付100元。", "甲方支付200元。")
    p[1]["document_id"] = p[0]["document_id"]
    assert not analyze(p)["conflicts"]


def test_search_literal_synonym_number_and_negation():
    passages = parts(
        "乙方确认支付12000元。",
        "乙方未付款。",
        "甲方汇款1万元。",
        "补充协议将项目交付日期顺延到2026年4月15日。",
        "乙方明确反对延期交付。",
    )
    assert search(passages, "甲方打款")[0]["passage_id"] == 3
    assert [r["passage_id"] for r in search(passages, "支付1.2万元")] == [1]
    assert [r["passage_id"] for r in search(passages, "2026-04-15")] == [4]
    assert search(passages, "谁对延期有异议")[0]["passage_id"] == 5
    assert search(passages, "补充协议交货日期")[0]["passage_id"] == 4
    for q in [
        "",
        "？",
        "请问甲方身份证号码是多少",
        "乙方付款9000元",
        "股权过户",
        "违约金",
        "2026/04/12",
    ]:
        assert search(passages, q) == []


def test_subset_limits_and_no_shared_cache():
    a = parts("交货日期", "交货日期", "交货日期")
    results = search(a, "交货日期")
    assert len(results) == 3 and results == search(a, "交货日期")
    assert [r["passage_id"] for r in results] == [1, 2, 3]
    assert [r["score"] for r in results] == [1.0, 1.0, 1.0]
    assert search(a, "交货日期", 1) == results[:1]
    assert search(a, "交货日期", 0) == []
    assert not search(parts("定金"), "交货日期")
    assert analyze([]) == {"events": [], "entities": [], "conflicts": [], "limited": False}


def test_projection_has_explicit_limits_and_search_reads_omitted_middle():
    passages = parts(*["甲方交付系统。" for _ in range(600)])
    passages[300].update(text="甲方交付核心代码。")
    result = analyze(passages)
    assert result["limited"] and len(result["events"]) == 400
    assert result["events"][-1]["passage_id"] == 600
    assert not any(e["passage_id"] == 301 for e in result["events"])
    assert search(passages, "核心代码")[0]["passage_id"] == 301


def test_ranking_provides_exact_anchor_words_to_reader():
    p = parts("前文" * 280 + "乙方汇款1.2万元，交货期限为2026年4月15日。")
    queries = {
        "支付": "汇款",
        "12000元": "1.2万元",
        "交付日": "交货",
        "2026-04-15": "2026年4月15日",
    }
    for query, source in queries.items():
        terms = search(p, query)[0]["terms"]
        assert source in terms
        assert all(t in p[0]["text"] for t in terms)
    assert search(parts("编号为ＡＢＣ１２３。"), "ABC123")[0]["terms"] == ["ＡＢＣ１２３"]


@pytest.mark.parametrize(
    "query", ["交付违约金", "付款账号是多少", "乙方付款9000", "2029年交付时间"]
)
def test_missing_specific_attribute_abstains(query):
    assert search(parts("乙方付款100元，交付期限为2026年4月15日。"), query) == []


def test_preamble_does_not_change_action_topic():
    result = analyze(
        parts("双方签订合同约定交付日期为2026年4月15日。", "补充协议调整交付日期至2026-04-20。")
    )
    assert len(result["conflicts"]) == 1
