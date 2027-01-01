"""Local-only fact feedback. No user DB or model is involved."""

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.api.improvement import router
from app.clock import utc_now
from app.database import get_db
from app.improvement_models import FactFeedback, ImprovementConsent

BASE = "/cases/1/improvement"
CONSENT = BASE + "/consent"
FEEDBACK = BASE + "/feedback"


@pytest.fixture
def local(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'feedback.db'}")
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)
    app = FastAPI()
    app.include_router(router)

    def dependencies():
        with session() as db:
            yield db

    app.dependency_overrides[get_db] = dependencies
    with TestClient(app) as client, session() as db:
        for i in [1, 2]:
            case = models.Case(
                id=i, workflow_mode="ai_case", title="模拟案件", claimant="X", employer="Y"
            )
            case.facts.append(
                models.CaseFact(id=i, ai_fact="敏感正文", human_fact="私密修订", status="已确认")
            )
            db.add(case)
        db.commit()
        yield client, db
    engine.dispose()


def grant(revision="off", enabled=True):
    return {
        "enabled": enabled,
        "confirmed": True,
        "revision": revision,
        "scope": "case_fact_feedback",
    }


def feedback(db, revision, fact_id=1):
    fact = db.get(models.CaseFact, fact_id)
    return {
        "revision": revision,
        "fact_id": fact.id,
        "fact_version": fact.fact_version,
        "material_version": fact.material_version,
        "fact_updated_at": fact.updated_at.isoformat(),
        "reason": "incorrect_fact",
    }


def ok(response):
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "敏感正文" not in response.text and "私密修订" not in response.text
    return response.json()


def test_reads_and_unapproved_submissions_collect_nothing(local):
    client, db = local
    assert ok(client.get(BASE)) == {"case_id": 1, "enabled": False, "revision": "off", "items": []}
    assert client.post(FEEDBACK, json=feedback(db, "off")).status_code == 403
    for extra in ({"confirmed": False}, {"scope": "training"}, {"enabled": "yes"}):
        assert client.post(CONSENT, json=grant() | extra).status_code == 422
    assert db.query(ImprovementConsent).count() == db.query(FactFeedback).count() == 0


def test_one_label_per_fact_with_retraction_and_no_replay(local):
    client, db = local
    rev = ok(client.post(CONSENT, json=grant()))["revision"]
    body = feedback(db, rev)
    assert client.post(FEEDBACK, json=body | {"note": "禁止记录原文"}).status_code == 422
    assert client.post(FEEDBACK, json=body | {"reason": "approve"}).status_code == 422
    for label in ["incorrect_fact", "incorrect_fact", "wording", "evidence_changed"]:
        response = ok(client.post(FEEDBACK, json=body | {"reason": label}))
        assert response["items"] == [{"fact_id": 1, "reason": label}]
    assert db.query(FactFeedback).count() == 1
    assert ok(client.get(BASE)) == response
    assert client.post(CONSENT, json=grant()).status_code == 409
    revoked = ok(client.post(CONSENT, json=grant(rev, False)))
    assert not revoked["enabled"] and not revoked["items"]
    assert db.query(FactFeedback).count() == 0
    assert db.get(models.CaseFact, 1).human_fact == "私密修订"
    assert client.post(FEEDBACK, json=body).status_code == 403
    assert client.post(CONSENT, json=grant()).status_code == 409
    renewed = ok(client.post(CONSENT, json=grant(revoked["revision"])))
    assert renewed["revision"] != rev
    assert client.post(FEEDBACK, json=body).status_code == 409
    assert not ok(client.get(BASE))["items"]


@pytest.mark.parametrize("change", ["fact", "material", "version", "pending"])
def test_stale_feedback_is_hidden_and_not_reused(local, change):
    client, db = local
    rev = ok(client.post(CONSENT, json=grant()))["revision"]
    body = feedback(db, rev)
    ok(client.post(FEEDBACK, json=body))
    fact = db.get(models.CaseFact, 1)
    if change == "fact":
        fact.human_fact = "更新后的内容"
        fact.updated_at += timedelta(seconds=1)
    elif change == "pending":
        fact.status = "待确认"
    elif change == "material":
        fact.case.material_version += 1
    else:
        fact.case.fact_version += 1
    db.commit()
    assert not ok(client.get(BASE))["items"]
    assert client.post(FEEDBACK, json=body).status_code == 409
    assert client.post(FEEDBACK, json=feedback(db, rev)).status_code == (
        200 if change == "fact" else 409
    )
    ok(client.post(CONSENT, json=grant(rev, False)))
    assert db.query(FactFeedback).count() == 0


def test_case_isolation_archive_and_permanent_deletion(local):
    client, db = local
    rev = ok(client.post(CONSENT, json=grant()))["revision"]
    assert client.post(FEEDBACK, json=feedback(db, rev, 2)).status_code == 404
    other = BASE.replace("/1/", "/2/")
    assert not ok(client.get(other))["enabled"]
    other_rev = ok(client.post(other + "/consent", json=grant()))["revision"]
    assert client.post(other + "/feedback", json=feedback(db, rev, 2)).status_code == 409
    ok(client.post(other + "/feedback", json=feedback(db, other_rev, 2)))
    ok(client.post(FEEDBACK, json=feedback(db, rev)))
    case = db.get(models.Case, 1)
    case.deleted_at = utc_now()
    db.commit()
    assert client.get(BASE).status_code == 404
    assert client.post(FEEDBACK, json=feedback(db, rev)).status_code == 404
    assert client.post(CONSENT, json=grant(rev, False)).status_code == 404
    db.delete(case)
    db.commit()
    assert db.query(ImprovementConsent).one().case_id == 2
    assert db.query(FactFeedback).one().case_id == 2
    assert len(ok(client.get(other))["items"]) == 1
    db.delete(db.get(models.CaseFact, 2))
    db.commit()
    assert db.query(FactFeedback).count() == 0
