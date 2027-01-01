"""A fourth-ranked hit, review, source custody, lawyer handoff and revision guards."""

import json
from base64 import b64decode
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from test_p2_api import LEFT, RIGHT, wait
from test_p2_api import api as api
from test_software_comparison import client_db as client_db

from app import models
from app.api import case_evidence, counsel, repository_matches
from app.services.cases import lifecycle

ROOT = "/software-comparisons/cases/1/matches"
GAPS = "/cases/1/evidence-gaps"


@pytest.fixture
def task(api):
    client, db, url = api
    for mod in (case_evidence, counsel, repository_matches):
        client.app.include_router(mod.router)
    db.add(models.CaseIssue(case_id=1, title="是否独立开发该软件", status="人工确认"))
    for name in ("差旅报销单", "水电费发票"):
        db.add(
            models.Evidence(
                case_id=1, name=name, category="费用", fact_to_prove="支付费用", strength="high"
            )
        )
    db.commit()
    return client, db, url


def test_no_unrelated_evidence_and_binding(task):
    client, db, _ = task
    data = client.get(GAPS).json()[0]
    assert (
        data["strong_count"] == 0 and data["missing_evidence"] and "完整" not in data["suggestion"]
    )
    issue = data["issue_id"]
    link = data["positions"][0]
    url = f"{GAPS}/{issue}/{link['evidence_id']}"
    body = {"basis": link["basis"], "direction": "refutes", "note": "这张凭证时间早于所述行程"}
    assert client.put(url, json=body).is_success
    info = client.get(GAPS).json()[0]
    assert info["refutes"] == 1 and info["supports"] == 0 and info["strong_count"] == 0
    assert client.put(url, json=body | {"direction": "supports"}).is_success
    assert client.get(GAPS).json()[0]["strong_count"] == 1
    db.get(models.CaseIssue, issue).title = "是否自行编写计费模块"
    db.commit()
    assert client.get(GAPS).json()[0]["pending"] == 1
    assert client.put(url, json=body).status_code == 409
    assert client.get(GAPS).json()[0]["strong_count"] == 0


def test_same_timestamp_and_changed_strength(task):
    client, db, _ = task
    ev = db.query(models.Evidence).first()
    db.add(
        models.WorkflowEvent(
            case_id=1,
            event_type="evidence_updated",
            message="旧条目",
            created_at=ev.created_at,
            payload_json=json.dumps({"evidence_id": ev.id}),
        )
    )
    db.commit()
    from app.services import case_evidence as service

    assert service._edited_by_lawyer(db, 1) == []
    gap = client.get(GAPS).json()[0]
    link = next(p for p in gap["positions"] if p["evidence_id"] == ev.id)
    assert client.patch(f"/evidences/{ev.id}", json={"strength": "low"}).is_success
    assert service._edited_by_lawyer(db, 1) == [ev]
    result = client.put(
        f"{GAPS}/{gap['issue_id']}/{ev.id}",
        json={"basis": link["basis"], "direction": "supports", "note": "更新前的判断"},
    )
    assert result.status_code == 409


def fourth(task, retained=True):
    client, db, url = task
    for side, files in (("A", {"x.py": LEFT}), ("B", {f"v{i}/y.py": RIGHT for i in range(4)})):
        r = client.post(
            url + "/stage",
            data={"side": side, "batch": "01", "paths": json.dumps(list(files))},
            files=[("files", (k, v)) for k, v in files.items()],
        )
        assert r.is_success, r.text
    assert client.post(url + "/run").is_success
    wait(client, url, "ready")
    row = client.get(url + "/results").json()["items"][0]
    assert len(row["candidates"]) == 4 and not row["candidates"][3]["checked"]
    data = {"index_id": url.split("/")[-1], "query": row["id"], "position": 3, "retained": retained}
    assert client.post(ROOT, json=data).status_code == 409
    initial = client.get(url + "/report").json()
    proof = client.get(url + f"/preview/{row['id']}/3").json()["verification"]
    assert proof
    report = client.get(url + "/report").json()
    hit = report["results"][0]["candidates"][3]
    assert hit["check_mode"] == "on_demand" and hit["verification"] == proof
    assert report["summary"]["stats"]["on_demand"] == 1
    assert report["summary"]["stats"]["automatic_checks"] == 1
    assert report["summary"]["stats"]["candidates"] == 4
    assert initial == client.get(url + "/report?automatic=true").json()
    r = client.post(ROOT, json=data)
    assert r.is_success, r.text
    item = r.json()
    assert client.post(ROOT, json=data).json()["id"] == item["id"]
    assert item["report"]["position"] == 3 and item["report"]["verification"] == proof
    assert item["report"]["right"]["digest"] == sha256(RIGHT).hexdigest()
    assert client.get("/counsel/cases/1").json()["records"] == []
    issue = client.get(ROOT).json()["issues"][0]
    artifact = ROOT + "/" + str(item["id"])
    review = {
        "previous": 0,
        "sha256": item["card"]["sha256"],
        "reason": "expression",
        "reviewer": "复核人甲",
        "note": "只采纳相应区间，其他部分未核验",
        "decision": "confirmed",
        "issue_id": issue["id"],
        "issue_key": issue["key"],
        "direction": "refutes",
    }
    assert client.post(artifact + "/reviews", json=review | {"issue_key": "x"}).status_code == 409
    r = client.post(artifact + "/reviews", json=review)
    assert r.status_code == 200, r.text
    assert client.post(artifact + "/reviews", json=review).status_code == 409
    review["previous"] = r.json()["reviews"][0]["id"]
    assert client.get(GAPS).json()[0]["refutes"] == 1
    assert "net = gross" not in client.get(artifact + "/report").text
    assert (
        client.post(
            f"/evidence-artifacts/{item['id']}/reviews", json={"decision": "confirmed"}
        ).status_code
        == 409
    )
    assert db.query(models.RepositoryMatchSource).count() == (2 if retained else 0)
    return artifact, review


def draft_for(client):
    selected = client.get("/counsel/cases/1").json()["records"][0]
    assert selected["cards"][0]["id"] == "S27"
    brief = {
        "case_id": 1,
        "side": "claimant",
        "template": "claim",
        "client": "甲",
        "opponent": "乙",
        "facts": "材料待核",
        "goal": "核对对应情况",
        "trace_software": True,
        "selections": [{k: selected[k] for k in ("id", "review_id", "version")}],
    }
    plan = client.post("/counsel/advice", json=brief).json()
    fact = plan["facts"][0]
    assert fact["locations"][1]["path"] == "v3/y.py"
    body = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=body).json()["text"]
    assert "S27" in draft
    request = body | {"text": draft, "export": True}
    wrong = client.post(
        "/counsel/review", json=request | {"text": draft.replace("区间 1 段", "区间 9 段")}
    ).json()
    assert wrong["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in wrong
    check = client.post("/counsel/review", json=request).json()
    doc = Document(BytesIO(b64decode(check["docx"])))
    assert "S27" in "".join(p.text for p in doc.paragraphs)
    return request


def test_handoff_and_withdrawal(task):
    client, db, url = task
    link, review = fourth(task)
    request = draft_for(client)
    assert client.delete(url).is_success
    assert "def calc" in client.get(link + "/originals").json()["right"]
    assert client.post("/counsel/review", json=request).is_success
    assert client.post(link + "/reviews", json=review | {"decision": "rejected"}).is_success
    assert client.get(GAPS).json()[0]["refutes"] == 0
    assert client.post("/counsel/review", json=request).status_code == 409
    assert client.delete("/evidence-artifacts/" + link.split("/")[-1]).is_success
    assert not db.query(models.RepositoryMatchSource).count()


def test_replacement_blocks_old_citation(task):
    client, _, url = task
    link, _ = fourth(task)
    request = draft_for(client)
    assert client.post(url + "/remove", json={"side": "B", "batch": "01"}).is_success
    assert client.get(link + "/report").json()["status"] == "superseded"
    assert client.get(link + "/originals").is_success
    assert client.post("/counsel/review", json=request).status_code == 409


@pytest.mark.parametrize("retain", [True, False])
def test_missing_material_and_recovery(task, retain):
    client, db, url = task
    link, _ = fourth(task, retain)
    client.delete(url)
    db.query(models.RepositoryMatchSource).delete()
    db.commit()
    assert client.get(link + "/originals").status_code == 409
    files = {"left": ("a", LEFT), "right": ("b", RIGHT)}
    if retain:
        assert not client.get("/counsel/cases/1").json()["records"]
    for left in (b"", LEFT + b"!"):
        r = client.post(
            link + "/recheck", data={"restore": "true"}, files=files | {"left": ("a", left)}
        )
        assert r.status_code == 409
    assert client.post(link + "/recheck", files=files).is_success
    assert not db.query(models.RepositoryMatchSource).count()
    result = client.post(link + "/recheck", data={"restore": "true"}, files=files)
    assert result.status_code == (200 if retain else 409)
    assert db.query(models.RepositoryMatchSource).count() == (2 if retain else 0)
    assert client.get("/counsel/cases/1").json()["records"]
    db.add(models.Case(title="另一案件", claimant="甲", employer="丙"))
    db.commit()
    assert client.get(link.replace("/1/matches", "/2/matches") + "/originals").status_code == 404
    case = db.get(models.Case, 1)
    lifecycle.archive_case(db, case)
    assert client.get(link + "/originals").status_code == 404
    lifecycle.permanently_delete_case(db, case, case.title)
    assert not db.query(models.RepositoryMatchSource).count()
    assert not db.query(models.EvidenceReview).count()
