"""Workstation evidence preview, authorization and withdrawal with actual dossier copies."""

import json

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import URL, ok, post
from test_p8_dossier import local as local

from app import models
from app.dossier_models import CaseDossier
from app.services import p13_local

QUERY = "A项目交付日期约定为何时？"
GOOD = "2026年3月10日[E1]"


@pytest.fixture
def flow(local, monkeypatch):
    monkeypatch.delenv("LEXFLOW_P13_MODEL", raising=False)
    client, engine = local
    revision = ok(post(client, "build"))["revision"]

    def run(action="check", **kwargs):
        data = {"query": QUERY, "passages": [1], **kwargs}
        if action == "search":
            del data["passages"]
        return post(client, "evidence/" + action, revision, **data)

    return client, engine, revision, run


def test_read_only_preview_and_rehydration(flow):
    client, engine, revision, run = flow
    hits = ok(run("search"))
    assert hits and all("另案" not in h["quote"] for h in hits)
    result = ok(run())
    assert result["mode"] == "extract" and result["status"] == "review_required"
    (item,) = result["spans"]
    assert item["start"] == 5 and item["quote"].endswith("3月10日")
    assert ok(run(answer="2026年4月15日[E1]"))["status"] == "withheld"
    assert ok(run(answer="材料不足"))["status"] == "abstained"
    assert ok(run(answer=GOOD))["mode"] == "manual"
    assert ok(client.get(URL))["revision"] == revision
    with Session(engine) as db:
        assert QUERY not in db.get(CaseDossier, 1).payload


def test_model_receives_only_selected_copy_and_no_failure_fallback(flow, monkeypatch):
    _, _, _, run = flow

    def model(question, evidence):
        assert question == QUERY and list(evidence) == ["E1"]
        assert "补充协议" not in evidence["E1"] and "未脱敏" not in evidence["E1"]
        return GOOD

    monkeypatch.setattr(p13_local, "generate_candidate", model)
    result = ok(run())
    assert result["mode"] == "local" and result["answer"] == GOOD

    def fail(*args):
        raise ValueError("不得返回给用户")

    monkeypatch.setattr(p13_local, "generate_candidate", fail)
    error = run()
    assert error.status_code == 503 and "不得返回" not in error.text
    assert ok(run(answer=GOOD))["mode"] == "manual"


def test_model_late_withdrawal(flow, monkeypatch):
    _, engine, _, run = flow

    def revoke(*args):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return GOOD

    monkeypatch.setattr(p13_local, "generate_candidate", revoke)
    result = run()
    assert result.status_code == 409 and GOOD not in result.text


@pytest.mark.parametrize(
    "options",
    [
        {"passages": []},
        {"passages": [1, 1]},
        {"passages": [1, 2, 3, 4, 5]},
        {"passages": [True]},
        {"query": "联系人13800138000"},
        {"answer": "住址 test@example.org"},
        {"evidence": {"E1": "替换文字"}},
    ],
)
def test_bad_preview(flow, options):
    assert flow[3](**options).status_code == 422


def test_feedback_rechecked_and_revoked_even_when_stale(flow):
    client, engine, revision, run = flow
    assert run("feedback", answer=GOOD, confirmed=False).status_code == 422
    assert run("feedback", answer="另案陈述[E1]", confirmed=True).status_code == 422
    assert run("feedback", answer=GOOD).status_code == 422
    assert run(passages=[888]).status_code == 404
    saved = ok(run("feedback", answer=GOOD, confirmed=True))
    assert saved["feedback_count"] == 1 and saved["revision"] != revision
    assert run().status_code == 409
    assert post(client, "evidence/revoke", revision).status_code == 409
    assert ok(client.get(URL))["evidence_feedback"][0]["spans"][0]["quote"].endswith("3月10日")
    assert ok(client.get("/cases/2/dossier"))["feedback_count"] == 0
    with Session(engine) as db:
        payload = json.loads(db.get(CaseDossier, 1).payload)
        assert not any(k in payload for k in ["learning", "transfer"])
        assert "quote" not in payload["evidence_feedback"][0]["spans"][0]
        db.get(models.RedactionRecord, 1).status = "cancelled"
        db.commit()
    stale = ok(client.get(URL))
    assert stale["feedback_count"] == 1 and "evidence_feedback" not in stale
    assert ok(post(client, "evidence/revoke", saved["revision"]))["feedback_count"] == 0
    with Session(engine) as db:
        assert QUERY not in db.get(CaseDossier, 1).payload


def test_schedule_questions_do_not_bypass_name_detection(flow):
    run = flow[3]
    for query in [
        "项目名称为银杉工程的交付日期约定为何时？",
        "A项目交付日期约定为何时？联系电话13800138000",
        "项目：银杉工程",
    ]:
        assert run("search", query=query).status_code == 422
    assert ok(run("search", query="本项目的交付日期是哪一天？"))
