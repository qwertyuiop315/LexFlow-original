"""HTTP round trips from the authorized copy, no answer literals from the caller."""

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import URL, add_doc, ok, post
from test_p8_dossier import local as local

from app import models
from app.services import p15_facts

Q = "合同约定与二审判决的违约金相差多少万元？"


@pytest.fixture
def review(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "附记📎。合同约定违约金为30万元。")
        add_doc(db, 1, "二审判决违约金为20万元。")
        add_doc(db, 1, "申请暂计约90万元。另有3笔利息。")
        db.commit()
    rev = ok(post(client, "build"))["revision"]

    def run(action="facts", **kwargs):
        return post(client, "evidence/" + action, rev, **{"passages": [4, 5], "query": Q, **kwargs})

    return run, client, engine, rev


def operands(run):
    facts = ok(run())["facts"]
    ids = {f["text"]: f["id"] for f in facts}
    return {
        "left": ids["30万元"],
        "right": ids["20万元"],
        "operation": "subtract",
        "unit": "万元",
        "confirmed": True,
    }


def test_roundtrip_and_units(review):
    run, client, _, rev = review
    hits = ok(post(client, "evidence/search", rev, query=Q))
    assert {4, 5}.issubset({h["passage_id"] for h in hits})
    params = operands(run)
    for op, unit, expected in [
        ("subtract", "万元", "10万元"),
        ("difference", "元", "100000元"),
        ("sum", "亿元", "0.005亿元"),
    ]:
        result = ok(run("calculate", **{**params, "operation": op, "unit": unit}))
        assert result["calculation"]["value"] == expected
        assert not result["truncated"]
        item = next(f for f in result["facts"] if f["text"] == "30万元")
        assert item["span"]["start"] == 4 and item["span"]["key"] == "E1"
        assert item["span"]["quote"] == "合同约定违约金为30万元"
        assert item["span"]["document_id"] == 5
        assert item["span"]["quote"][item["start"] - 4 : item["end"] - 4] == "30万元"
    assert ok(client.get(URL))["revision"] == rev
    assert ok(client.get(URL))["feedback_count"] == 0


def test_date_difference(review):
    run, *_ = review
    data = {"passages": [1, 2], "query": "交付日期相差几天？"}
    items = ok(run(**data))["facts"]
    values = {f["text"]: f["id"] for f in items}
    choices = {"left": values["2026年3月10日"], "right": values["2026年4月15日"], "confirmed": True}
    for unit, expected in [("天", "36天"), ("个月", "1个月")]:
        assert (
            ok(run("calculate", **data, **choices, operation="difference", unit=unit))[
                "calculation"
            ]["value"]
            == expected
        )
    assert run("calculate", **data, **choices, operation="sum", unit="天").status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"confirmed": False},
        {"confirmed": 1},
        {"left": "0" * 64},
        {"unit": "天"},
        {"operation": "execute"},
        {"query": "违约金如何计算？"},
        {"passages": [5, 4]},
        {"passages": [4, 4]},
        {"passages": [True]},
        {"amount": 10},
        {"evidence": {"E1": "合同违约金10元。"}},
        {"query": "联系13800138000"},
    ],
)
def test_invalid_calculations(review, change):
    run, *_ = review
    assert run("calculate", **{**operands(run), **change}).status_code == 422


def test_invalid_operands(review):
    run, *_ = review
    params = operands(run)
    params["right"] = params["left"]
    assert run("calculate", **params).status_code == 422
    assert run(passages=[999]).status_code == 404
    assert run(passages=[4], answer="30万元").status_code == 422
    facts = ok(run(passages=[6]))["facts"]
    assert facts and not any(f["units"] for f in facts)


def test_rehydration_failure_and_withdrawal(review, monkeypatch):
    run, _, engine, _ = review
    params = operands(run)
    rank = p15_facts.rank

    def altered(*args):
        facts = rank(*args)
        facts[0]["text"] = "伪造数值"
        return facts

    monkeypatch.setattr(p15_facts, "rank", altered)
    assert run().status_code == 409

    def withdraw(*args):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return rank(*args)

    monkeypatch.setattr(p15_facts, "rank", withdraw)
    response = run("calculate", **params)
    assert (
        response.status_code == 409
        and "30万元" not in response.text
        and "10万元" not in response.text
    )


def test_long_boundary_and_candidate_limit(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "罚款30万元" + "字" * 850 + "付款20万元。")
        add_doc(db, 1, "每次收取40元。" * 42)
        db.commit()
    rev = ok(post(client, "build"))["revision"]
    rows = ok(post(client, "evidence/facts", rev, query=Q, passages=[4, 5]))["facts"]
    assert len(rows) == 2 and all(r["cut"] and not r["units"] for r in rows)
    data = ok(post(client, "evidence/facts", rev, query=Q, passages=[6]))
    assert data["truncated"] and len(data["facts"]) == 40
    assert len({r["id"] for r in data["facts"]}) == 40


def test_seam_cannot_double_count_same_document_offset(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "甲" * 800 + "附。违约金10万元。违约金10万元。" + "乙" * 300)
        db.commit()
    rev = ok(post(client, "build"))["revision"]
    inputs = {"query": Q, "passages": [5, 6]}
    facts = ok(post(client, "evidence/facts", rev, **inputs))["facts"]
    assert len(facts) == 2 and facts[0]["start"] != facts[1]["start"]
    result = ok(
        post(
            client,
            "evidence/calculate",
            rev,
            **inputs,
            left=facts[0]["id"],
            right=facts[1]["id"],
            confirmed=True,
            operation="sum",
            unit="万元",
        )
    )
    assert result["calculation"]["value"] == "20万元"


def test_inexact_or_signed_amounts_are_not_exact_operands(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(
            db,
            1,
            "违约金10万元至20万元。余额为负30万元。余额为−40万元。余额为- 50万元。合计60万元。",
        )
        db.commit()
    rev = ok(post(client, "build"))["revision"]
    inputs = {"query": Q, "passages": [4]}
    facts = ok(post(client, "evidence/facts", rev, **inputs))["facts"]
    assert [f["text"] for f in facts if f["units"]] == ["60万元"]
    ids = {f["text"]: f["id"] for f in facts}
    assert (
        post(
            client,
            "evidence/calculate",
            rev,
            **inputs,
            left=ids["10万元"],
            right=ids["60万元"],
            confirmed=True,
            operation="sum",
            unit="万元",
        ).status_code
        == 422
    )
