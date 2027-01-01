"""Event-level relationship checks against selected, confirmed copies."""

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import URL, add_doc, ok, post
from test_p8_dossier import local as local

from app import models
from app.services import p16_graph

CONTRACT = "《设备采购合同》"
FIRST = CONTRACT + "一审判令甲方向乙方支付违约金30万元。"
SECOND = CONTRACT + "二审改判甲方向乙方支付违约金20万元。"
PAID = CONTRACT + "甲方已向乙方支付违约金10万元。"
REQUEST = CONTRACT + "乙方请求判令甲方向乙方支付违约金40万元。"
Q = "一审判令与二审改判支付的违约金相差多少万元？"


@pytest.fixture
def graph(local):
    client, engine = local

    def run(*texts, **opts):
        with Session(engine) as db:
            for text in texts:
                add_doc(db, 1, text, raw="未脱敏标识" + text)
            db.commit()
        rev = ok(post(client, "build"))["revision"]
        return post(
            client,
            "evidence/graph",
            rev,
            **{"query": Q, "passages": list(range(4, 4 + len(texts))), **opts},
        )

    return run


def test_roundtrip_and_anchors(graph, local):
    data = ok(graph("📎。" + REQUEST + FIRST + SECOND + PAID))
    nodes = data["events"]
    assert [n["event"] for n in nodes] == ["诉讼请求", "裁判给付", "裁判给付", "履行陈述"]
    assert nodes[0]["requester"] == "乙方" and nodes[0]["span"]["start"] == 2
    assert [n["stage"] for n in nodes] == ["", "一审", "二审", ""]
    assert all(
        (n["payer"], n["recipient"], n["topic"], n["contract"])
        == ("甲方", "乙方", "违约金", CONTRACT)
        for n in nodes
    )
    assert len(data["edges"]) == 6 and {edge["label"] for edge in data["edges"]} == {
        "审级对照",
        "不同环节",
    }
    assert not any(edge["conflict"] for edge in data["edges"])
    client, _ = local
    state = ok(client.get(URL))
    assert state["feedback_count"] == 0
    for node in nodes:
        span = node["span"]
        pid = span["passage_id"]
        copy = ok(client.get(f"{URL}/passages/{pid}", params={"revision": state["revision"]}))
        assert copy["text"][node["start"] : node["end"]] == node["text"]
        assert copy["text"][span["start"] : span["end"]] == span["quote"]


@pytest.mark.parametrize(
    "other",
    [
        SECOND.replace("设备", "材料"),
        SECOND.replace("甲方", "丙方"),
        SECOND.replace("乙方", "丙方"),
        SECOND.replace("甲方向乙方", "乙方向甲方"),
        SECOND.replace("违约金", "本金"),
        SECOND.replace("违约金", "第一期违约金"),
        SECOND.replace(CONTRACT, ""),
        SECOND.replace("甲方向乙方", "被告"),
        SECOND.replace("20万元", "约20万元"),
        SECOND.replace("20万元", "20万元以上"),
        SECOND.replace("二审", ""),
        SECOND.replace("改判", "撤销原判并改判"),
        SECOND.replace("支付", "连带支付"),
        SECOND.replace("甲方", "甲方、丙方"),
        SECOND.replace("二审", "一审二审"),
        SECOND.replace("违约金", "违约金和利息合计"),
        SECOND.replace("20万元", "20万元至30万元"),
        "乙方否认，" + SECOND,
        SECOND.replace("违约金", "违约金20万元和货款"),
        SECOND.replace(CONTRACT, CONTRACT + "《材料采购合同》"),
    ],
)
def test_separate_unrelated_or_ambiguous(graph, other):
    result = ok(graph(FIRST + other))
    assert len(result["events"]) >= 2 and result["edges"] == []


def test_separate_same_names_in_distinct_documents(graph):
    result = ok(graph(FIRST, SECOND))
    assert len(result["events"]) == 2 and result["edges"] == []


@pytest.mark.parametrize(
    ("left", "right", "label", "conflict"),
    [
        (FIRST, FIRST.replace("30万元", "300000元"), "金额相同", False),
        (FIRST, FIRST.replace("30万元", "300000.01元"), "同一口径金额不同", True),
        (PAID, PAID.replace("已向", "尚未向"), "履行表述相反", True),
        (PAID, PAID.replace("10万元", "20万元"), "多笔或重复记载", False),
        (REQUEST, PAID, "不同环节", False),
    ],
)
def test_conflict_and_contrast(graph, left, right, label, conflict):
    result = ok(graph(left + right))
    (edge,) = result["edges"]
    assert edge["label"] == label and edge["conflict"] is conflict
    assert len(result["events"]) == 2


def test_limit_and_cut(graph):
    result = ok(graph("字" * 850 + PAID + PAID * 42, passages=[1, 5, 6]))
    assert result["truncated"] and result["links_truncated"]
    assert len(result["events"]) == 40 and len(result["edges"]) == 80
    assert "原句截断" in result["events"][0]["blockers"]


def test_date_only(graph):
    result = ok(graph(CONTRACT + "甲方应于2026年3月8日向乙方交付货物。"))
    (node,) = result["events"]
    assert not result["edges"] and "日期仅定位" in node["blockers"]


@pytest.mark.parametrize(
    "options",
    [
        {"passages": []},
        {"passages": [4, 4]},
        {"passages": [True]},
        {"passages": [1, 2, 3, 4, 5]},
        {"query": "联系13800138000"},
        {"nodes": []},
        {"text": "未经确认"},
    ],
)
def test_forbid_untrusted_input(graph, options):
    assert graph(FIRST, **options).status_code == 422


def test_revoke_during_graph(graph, local, monkeypatch):
    _, engine = local
    original = p16_graph.build

    def withdraw(facts):
        result = original(facts)
        with Session(engine) as db:
            db.get(models.RedactionRecord, 5).status = "cancelled"
            db.commit()
        return result

    monkeypatch.setattr(p16_graph, "build", withdraw)
    response = graph(FIRST + SECOND)
    assert response.status_code == 409 and "违约金" not in response.text


def test_tampered_quote(graph, monkeypatch):
    original = p16_graph.build

    def tamper(facts):
        result = original(facts)
        result["events"][0]["span"]["quote"] = "其他原文"
        return result

    monkeypatch.setattr(p16_graph, "build", tamper)
    assert graph(FIRST).status_code == 409


def test_aliases_are_document_scoped(graph):
    template = "【合同编号_001】【企业_001】已向【自然人_002】支付货款100元。"
    data = ok(graph(template + template.replace("已向", "未向"), template))
    node = data["events"][0]
    assert (node["payer"], node["recipient"], node["contract"]) == (
        "【企业_001】",
        "【自然人_002】",
        "【合同编号_001】",
    )
    (edge,) = data["edges"]
    assert edge["conflict"] and edge["right"] == "F2"


def test_currency_and_indirect_claims(graph):
    data = ok(graph(PAID + PAID.replace("10万元", "港币10万元") + PAID.replace("甲方", "据称甲方")))
    assert not data["edges"] and "币种待核" in data["events"][1]["blockers"]
    assert "履行待核" in data["events"][2]["blockers"]
