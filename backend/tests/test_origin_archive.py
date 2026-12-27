import json
from pathlib import Path
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import models
from app.database import get_db
from app.api import ai_origin, counsel, evidence

ROOT = "/v1/ai-origin"
CASE = "?case_id=1"
EXAMPLES = Path(__file__).resolve().parents[2] / "services/ai-origin/examples"


@pytest.fixture
def setup(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for name in ("甲案", "乙案"):
        db.add(models.Case(title=name, claimant="甲", employer="乙"))
    db.commit()
    app = FastAPI()
    for router in (ai_origin.router, counsel.router, evidence.router):
        app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    samples = {
        i: json.loads((EXAMPLES / name).read_text(encoding="utf8"))
        for i, name in enumerate(("hybrid-review.local.json", "hybrid-review.json"), 1)
    }

    async def bridge(request, path):
        assert request.state.case_id == 1
        return samples[int(path[-1])]

    monkeypatch.setattr(ai_origin, "bridge", bridge)
    with TestClient(app) as c:
        yield c, db, samples
    db.close()
    engine.dispose()


def store(c, r):
    path = f"{ROOT}/runs/{r['run_id']}/archive"
    body = dict(revision=r.get("revision", 1), result_sha256=r["result_sha256"])
    assert c.post(path, json=body).status_code == 422
    assert c.post(path + CASE, json=dict(body, report=r)).status_code == 422
    response = c.post(path + CASE, json=body)
    assert response.status_code == 200, response.text
    return ROOT + "/archives/" + str(response.json()["id"])


def test_versions_and_counsel(setup):
    c, db, samples = setup
    local = store(c, samples[1])
    url = store(c, samples[2])
    assert local != url == store(c, samples[2])
    assert c.get(url + "?case_id=2").status_code == 404
    assert c.get(url + "/report" + CASE).status_code == 200
    assert not c.get("/counsel/cases/1").json()["records"]
    detail = c.get(url + CASE).json()
    v = detail["versions"]["source"]
    body = dict(
        reviewer="复核人",
        decision="confirmed",
        note="内部备注",
        tip="source",
        version=v["sha256"],
        previous=0,
    )
    post = url + "/reviews" + CASE
    assert c.post(post, json=dict(body, version="0" * 64)).status_code == 409
    assert c.post(post, json=body).status_code == 200
    assert c.post(post, json=body).status_code == 409
    (row,) = c.get("/counsel/cases/1").json()["records"]
    assert row["version"] == v["sha256"]
    brief = dict(
        case_id=1,
        side="claimant",
        template="memo",
        client="甲",
        opponent="乙",
        facts="取得文本。",
        goal="复核创作过程",
        selections=[{k: row[k] for k in ("id", "review_id", "version")}],
    )
    plan = c.post("/counsel/advice", json=brief).json()
    draft = dict(brief=brief, approved=True, version=plan["version"])
    text = c.post("/counsel/draft", json=draft).json()["text"]
    assert "A4" in text and v["sha256"] in text and "内部备注" not in text
    check = c.post("/counsel/review", json=dict(draft, text=text, export=True)).json()
    assert check.get("docx")
    changed = text.replace("A4  ", "A4  改写")
    assert changed != text
    assert (
        "docx"
        not in c.post(
            "/counsel/review", json=dict(draft, text=changed, export=True)
        ).json()
    )
    for decision in ("needs_more", "rejected"):
        prev = c.get(url + CASE).json()["history"][0]["id"]
        assert (
            c.post(post, json=dict(body, previous=prev, decision=decision)).status_code
            == 200
        )
        assert c.post("/counsel/draft", json=draft).status_code == 409
        assert not c.get("/counsel/cases/1").json()["records"]
    assert len(c.get(url + CASE).json()["history"]) == 3
    assert (
        c.post(
            "/evidence-artifacts/2/reviews", json={"decision": "confirmed"}
        ).status_code
        == 409
    )


def test_corruption_and_disable(setup, monkeypatch):
    c, db, samples = setup
    url = store(c, samples[1])
    a = db.query(models.EvidenceArtifact).one()
    payload = json.loads(a.payload)
    payload["origin_report"]["level"] = "changed"
    a.payload = json.dumps(payload)
    db.commit()
    assert c.get(url + CASE).status_code == 409
    monkeypatch.setenv("LEXFLOW_ORIGIN_REVIEW_DISABLED", "1")
    assert c.get(ROOT + "/archives" + CASE).status_code == 503
