"""Cross-material comparison must be explicit, scoped, and ephemeral."""

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import add_doc, ok, post
from test_p8_dossier import local as local

from app import models
from app.services import p17_graph

A = "《设备采购合同》2025年3月4日甲方已向乙方支付第一期货款30万元。"
B = A.replace("已向", "未向")
Q = "设备采购合同第一期货款是否已经支付？"


@pytest.fixture
def prepare(local):
    client, engine = local

    def run(*texts):
        with Session(engine) as db:
            for text in texts:
                add_doc(db, 1, text, raw="未脱敏标识" + text)
            db.commit()
        rev = ok(post(client, "build"))["revision"]

        def invoke(**opts):
            return post(
                client,
                "evidence/graph",
                rev,
                **{"passages": list(range(4, 4 + len(texts))), "query": Q, **opts},
            )

        return invoke

    return run


def test_scope_and_replay(prepare):
    invoke = prepare(A, B)
    result = ok(invoke())
    assert not result["edges"] and result["cross_review"] is None
    (choice,) = result["cross_candidates"]
    assert choice["days"] == ["2025-03-04"] * 2
    cross = {"pair": choice["pair"], "confirmed": True}
    confirmed = ok(invoke(cross=cross))
    assert confirmed["cross_review"]["conflict"]
    assert confirmed["cross_review"]["label"] == "履行表述相反"
    assert confirmed["cross_review"]["pair"] == choice["pair"]
    assert ok(invoke()) == result
    for opts in ({"query": Q + "请核实"}, {"passages": [5, 4]}, {"passages": [4]}):
        assert invoke(cross=cross, **opts).status_code == 422
    for edit in ({"pair": "0" * 64}, {"confirmed": False}, {"confirmed": 1}, {"quote": A}):
        assert invoke(cross={**cross, **edit}).status_code == 422


@pytest.mark.parametrize(
    "other",
    [
        B.replace("设备", "材料"),
        B.replace("甲方未向乙方", "乙方未向甲方"),
        B.replace("第一期", "第二期"),
        B.replace("货款", "违约金"),
        B.replace("甲方", "丁方"),
        B.replace("30万元", "约30万元"),
        B.replace("甲方", "甲方、乙方"),
        B.replace("第一期", ""),
    ],
)
def test_no_bridge(prepare, other):
    assert ok(prepare(A, other)())["cross_candidates"] == []


@pytest.mark.parametrize(
    "other,note",
    [
        (B.replace("4日", "25日"), "21 个日历日"),
        (B.replace("3月4日", "2月30日"), "缺少可比日期"),
        (B.replace("2025年3月4日", ""), "缺少可比日期"),
    ],
)
def test_temporal_guard(prepare, other, note):
    invoke = prepare(A, other)
    (choice,) = ok(invoke())["cross_candidates"]
    confirmed = ok(invoke(cross={"pair": choice["pair"], "confirmed": True}))["cross_review"]
    assert note in confirmed["timing"]
    assert not confirmed["conflict"] and "时点待核" in confirmed["label"]


def test_alias_comparison_is_not_global(prepare):
    def redact(s, n):
        return (
            s.replace("《设备采购合同》", f"【合同编号_{n}】")
            .replace("甲方", f"【企业_{n}】")
            .replace("乙方", f"【自然人_{n}】")
        )

    invoke = prepare(redact(A, 1), redact(B, 2), redact(B, 3))
    data = ok(invoke())
    first, second = data["cross_candidates"]
    assert first["pair"] != second["pair"]
    result = ok(invoke(cross={"pair": second["pair"], "confirmed": True}))
    assert not result["edges"]
    assert result["cross_review"]["right"] == second["right"]
    assert result["cross_review"]["right"] != first["right"]


def test_revocation(prepare, local, monkeypatch):
    _, engine = local
    invoke = prepare(A, B)
    (choice,) = ok(invoke())["cross_candidates"]
    original = p17_graph.cross_review

    def withdraw(*args):
        output = original(*args)
        with Session(engine) as db:
            db.get(models.RedactionRecord, 6).status = "cancelled"
            db.commit()
        return output

    monkeypatch.setattr(p17_graph, "cross_review", withdraw)
    result = invoke(cross={"pair": choice["pair"], "confirmed": True})
    assert result.status_code == 409 and "货款" not in result.text


def test_bound_and_same_doc_separation(prepare):
    text = A.replace("2025年3月4日", "")
    invoke = prepare(text * 10, text * 10)
    result = ok(invoke())
    assert len(result["cross_candidates"]) == 80 and result["cross_truncated"]
    assert len({c["pair"] for c in result["cross_candidates"]}) == 80
    index = {n["id"]: n["span"]["document_id"] for n in result["events"]}
    assert all(index[c["left"]] != index[c["right"]] for c in result["cross_candidates"])
    assert all(index[c["left"]] == index[c["right"]] for c in result["edges"])
    pair = result["cross_candidates"][-1]["pair"]
    reviewed = ok(invoke(cross={"pair": pair, "confirmed": True}))
    assert reviewed["cross_review"]["label"] == "多笔或重复记载"
    assert reviewed["cross_review"]["pair"] == pair
