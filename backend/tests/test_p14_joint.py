"""Joint reasoning must support both the proposed dates and every cited role."""

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import URL, add_doc, ok, post
from test_p8_dossier import local as local

from app import models
from app.services import p14_joint

CONTRACT = "合同约定A项目甲方付款日期为2024年2月28日。"
CHANGE = "补充协议将A项目甲方付款日期由2024年2月28日顺延至2024年2月29日。"
ACTUAL = "付款凭证显示A项目甲方已于2024年3月2日付款。"


def select(*docs):
    return {
        f"E{i}": {"document_id": i, "id": i, "start": 10, "text": text}
        for i, text in enumerate(docs, 1)
    }


def test_proof_order_and_timeline_are_separate():
    docs = select(
        ACTUAL + "2024年3月2日对方记载违约。2024年6月12日申请执行。",
        CHANGE + "2024年5月4日起诉。",
        "2024年1月1日签约。" + CONTRACT,
    )
    result = p14_joint.analyze(docs, "付款")
    assert result["status"] == "review_required" and result["delta_days"] == 2
    assert result["support"] == [2, 3, 4]
    assert [n["kind"] for n in result["nodes"]] == [
        "签约",
        "原约定",
        "变更后约定",
        "履行记载",
        "违约记载",
        "诉讼",
        "执行",
    ]
    assert [edge["relation"] for edge in result["edges"]] == [
        "早于",
        "早于",
        "早于",
        "同日",
        "早于",
        "早于",
        "变更记载",
        "对照履行",
    ]
    for node in result["nodes"]:
        span = node["span"]
        doc = docs[span["key"]]
        assert doc["text"][span["start"] - 10 : span["end"] - 10] == span["quote"]
    assert "[E3]" in result["reason"] and "晚 2 天" in result["answer"]
    assert "违约" not in result["answer"]


@pytest.mark.parametrize(("day", "delta"), [(20, -1), (21, 0), (22, 1)])
def test_delivery(day, delta):
    result = p14_joint.analyze(
        select(
            "原合同约定甲合同乙方应于2025-09-21交付。",
            f"甲合同乙方实际交付日期为2025/09/{day}。",
        ),
        "交付",
    )
    assert result["delta_days"] == delta
    assert result["support"] == ([2, 1] if delta < 0 else [1, 2])
    assert result["edges"][-1]["relation"] == "对照履行"


@pytest.mark.parametrize(
    "docs",
    [
        [CONTRACT, CHANGE],
        [CHANGE, ACTUAL],
        [CONTRACT, ACTUAL, "乙方不同意延期。"],
        [CONTRACT, ACTUAL, "该补充协议已撤销。"],
        [CONTRACT, ACTUAL, "另有补充协议延期。"],
        [CONTRACT, ACTUAL, CHANGE, CHANGE.replace("2月29", "3月1")],
        [CONTRACT, ACTUAL, CHANGE.replace("28日", "27日")],
        [CONTRACT, ACTUAL, CHANGE.replace("29日", "26日")],
        [CONTRACT, ACTUAL, CHANGE.replace("顺延至", "提前至")],
        [CONTRACT.replace("合同约定", ""), ACTUAL],
        [CONTRACT, ACTUAL, CHANGE.replace("2024年2月29日", "2025年2月29日")],
        [CONTRACT, ACTUAL, CONTRACT.replace("28日", "27日")],
        [CONTRACT, ACTUAL, ACTUAL.replace("2日", "1日")],
        [CONTRACT, ACTUAL.replace("甲方", "乙方")],
        [CONTRACT, ACTUAL.replace("A项目", "B项目")],
        [CONTRACT, ACTUAL.replace("A项目", "")],
        [CONTRACT, ACTUAL.replace("已于", "拟于")],
        [CONTRACT, ACTUAL.replace("已于", "未于")],
        [CONTRACT, ACTUAL.replace("已于", "于")],
        [CONTRACT, ACTUAL.replace("已于", "已于2024年1月1日或")],
        [CONTRACT, ACTUAL.replace("日付款", "日支付首付款")],
        [CONTRACT, "如果验收通过，" + ACTUAL],
        [CONTRACT.replace("甲方", "【企业_1】"), ACTUAL.replace("甲方", "【企业_1】")],
        [CONTRACT, ACTUAL, "2024年1月1日签署。" * 39],
    ],
)
def test_refuse_unresolved_or_mismatched_terms(docs):
    result = p14_joint.analyze(select(*docs), "付款")
    assert result["status"] == "withheld" and not result["support"]
    assert "delta_days" not in result and result["answer"] == "材料不足"
    assert len(result["nodes"]) <= 40


def test_cut_or_duplicate_document():
    docs = select(CONTRACT, ACTUAL)
    docs["E1"]["cut_left"] = True
    assert p14_joint.analyze(docs, "付款")["status"] == "withheld"
    docs["E1"].update(cut_left=False, document_id=2)
    assert p14_joint.analyze(docs, "付款")["status"] == "withheld"


def test_select_only_authorized_documents_and_recheck(local, monkeypatch):
    client, engine = local
    with Session(engine) as db:
        for text in ["材料📎。" + CONTRACT, CHANGE, ACTUAL]:
            add_doc(db, 1, text)
        db.commit()
    revision = ok(post(client, "build"))["revision"]

    def run(**kwargs):
        return post(
            client, "evidence/joint", revision, **{"passages": [4, 5, 6], "topic": "付款", **kwargs}
        )

    result = ok(run())
    assert result["delta_days"] == 2
    first = result["nodes"][0]["span"]
    assert first["start"] == 4 and first["quote"] == CONTRACT[:-1] and first["version"] >= 0
    assert ok(client.get(URL))["revision"] == revision
    assert ok(client.get(URL))["feedback_count"] == 0
    for passages in [[4], [4, 4], [1, 2, 3, 4, 5], [True, 4]]:
        assert run(passages=passages).status_code == 422
    assert run(passages=[4, 999]).status_code == 404
    assert run(topic="判决").status_code == 422
    assert run(answer="自行注入").status_code == 422
    analyze = p14_joint.analyze

    def withdraw(selected, topic):
        result = analyze(selected, topic)
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return result

    monkeypatch.setattr(p14_joint, "analyze", withdraw)
    blocked = run()
    assert blocked.status_code == 409 and ACTUAL[:-1] not in blocked.text
