import base64
import io
import json

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.counsel import router
from app.database import get_db
from app.services import forensic_runs
from app.services.evidence_cards import cards_for, edition


@pytest.fixture
def case(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for title in ("作品核验", "其他案件"):
        db.add(models.Case(title=title, claimant="甲", employer="乙"))
    result = {
        "state": "complete",
        "kind": "audio",
        "id": "run",
        "result_sha256": "a" * 64,
        "source_sha256": "b" * 64,
        "summary": {"band": "insufficient", "coverage": 0, "excluded": 3},
        "segments": [],
    }
    monkeypatch.setattr(
        forensic_runs,
        "get_run",
        lambda run_id, verify_original: result if verify_original else None,
    )
    base = cards_for(result)
    version = edition(base)
    artifact = models.EvidenceArtifact(
        case_id=1,
        artifact_type="detection",
        title="音频报告",
        status="confirmed",
        source_sha256=result["source_sha256"],
        derived_sha256=result["result_sha256"],
        payload=json.dumps(
            {
                "run_id": "run",
                "evidence_cards": base,
                "explanation_reviews": {"1": {"tip": version["tip"], "sha256": version["sha256"]}},
            }
        ),
    )
    db.add(artifact)
    db.flush()
    db.add(models.EvidenceReview(artifact_id=artifact.id, decision="confirmed"))
    db.commit()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    brief = {
        "case_id": 1,
        "side": "claimant",
        "template": "memo",
        "client": "甲",
        "opponent": "乙",
        "facts": "收到一份录音。",
        "goal": "核查授权及损失",
        "selections": [{"id": 1, "review_id": 1, "version": version["sha256"]}],
    }
    with TestClient(app) as client:
        yield client, db, brief, result
    db.close()
    engine.dispose()


@pytest.mark.parametrize(
    "template,side",
    [
        ("claim", "claimant"),
        ("memo", "claimant"),
        ("letter", "respondent"),
        ("defense", "respondent"),
    ],
)
def test_read_only_draft_and_word(case, template, side):
    client, db, brief, _ = case
    statements = []
    event.listen(
        db.get_bind(),
        "before_cursor_execute",
        lambda conn, cursor, statement, *args: statements.append(statement.strip()),
    )
    brief.update(template=template, side=side)
    assert client.get("/counsel/cases/1").json()["records"][0]["kind"] == "audio"
    plan = client.post("/counsel/advice", json=brief).json()
    assert any(gap["issue"] == "适用样本不足" for gap in plan["gaps"])
    request = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=request).json()["text"]
    assert brief["facts"] in draft and "劳动仲裁" not in draft
    response = client.post(
        "/counsel/review", json=dict(request, text=draft + "\n律师修改", export=True)
    ).json()
    document = Document(io.BytesIO(base64.b64decode(response["docx"])))
    output = "\n".join(p.text for p in document.paragraphs)
    assert (
        "律师修改" in output
        and brief["selections"][0]["version"] in output
        and "内部核验附页" in output
    )
    assert all(statement.upper().startswith("SELECT") for statement in statements)


def test_version_and_case_isolation(case):
    client, db, brief, result = case
    assert client.post("/counsel/advice", json=dict(brief, case_id=2)).status_code == 409
    assert client.post("/counsel/advice", json=dict(brief, template="defense")).status_code == 422
    plan = client.post("/counsel/advice", json=brief).json()
    request = {"brief": brief, "version": plan["version"], "approved": True}
    assert client.post("/counsel/draft", json=dict(request, approved=False)).status_code == 422
    assert (
        client.post(
            "/counsel/draft", json=dict(request, brief=dict(brief, goal="变更请求"))
        ).status_code
        == 409
    )
    result["source_sha256"] = "d" * 64
    assert client.get("/counsel/cases/1").json()["unavailable"] == 1
    result["source_sha256"] = "b" * 64
    db.add(models.EvidenceReview(artifact_id=1, decision="rejected"))
    db.commit()
    assert (
        client.post("/counsel/review", json=dict(request, text="正文", export=True)).status_code
        == 409
    )


def test_preflight_and_manual_mode(case):
    client, _, brief, _ = case
    brief["selections"] = []
    plan = client.post("/counsel/advice", json=brief).json()
    assert not plan["records"]
    body = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=body).json()["text"]
    assert (
        client.post("/counsel/review", json=dict(body, text=draft)).json()["status"]
        == "NEEDS_MATERIAL"
    )
    check = client.post(
        "/counsel/review", json=dict(body, text=draft + "证据 #99 保证胜诉", export=True)
    ).json()
    assert check["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in check


def test_memo_observation_and_empty_section(case):
    client, _, brief, _ = case
    plan = client.post("/counsel/advice", json=brief).json()
    request = {"brief": brief, "version": plan["version"], "approved": True}
    text = client.post("/counsel/draft", json=request).json()["text"]
    card = plan["records"][0]["cards"][0]
    assert all(card[key] in text for key in ("observation", "support", "limit"))
    check = client.post(
        "/counsel/review", json=dict(request, text=text.replace(brief["facts"], ""), export=True)
    ).json()
    assert check["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in check
    assert any("章节缺少正文" in action for action in check["actions"])


@pytest.mark.parametrize(
    "edit,blocked",
    [
        ("fullwidth", True),
        ("card", True),
        ("windows", False),
        ("numbered", False),
        ("empty_last", True),
    ],
)
def test_edited_claim_preflight(case, edit, blocked):
    client, _, brief, _ = case
    brief.update(
        template="claim", goal="一、停止使用\n二、说明来源" if edit == "numbered" else "核查授权"
    )
    plan = client.post("/counsel/advice", json=brief).json()
    body = {"brief": brief, "version": plan["version"], "approved": True}
    text = client.post("/counsel/draft", json=body).json()["text"]
    if edit == "fullwidth":
        text += "\n证据 ＃ ９９"
    elif edit == "card":
        text += "\n证据 #1 · E999"
    elif edit == "windows":
        text = text.replace("\n", "\r\n")
    elif edit == "empty_last":
        text = text[: text.index("证据 #1")] + text[text.index("此致") :]
    response = client.post("/counsel/review", json=dict(body, text=text, export=True)).json()
    assert ("docx" not in response) == blocked, response["actions"]
    assert (response["status"] == "NEEDS_BUSINESS_REVISION") == blocked
