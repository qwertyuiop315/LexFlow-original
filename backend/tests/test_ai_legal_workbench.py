import hashlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api import cases as cases_api
from app.api import documents as documents_api
from app.api.ai_legal_workbench import router
from app.database import Base, get_db
from app.services import ai_legal_workbench as workbench
from app.services.material_scope import case_material_text
from app.services.source_snapshots import snapshot_digest


@pytest.fixture
def legal_client(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db
    db.close()
    engine.dispose()


def test_catalog_has_traceable_sources_and_no_fabricated_case_numbers(legal_client):
    client, db = legal_client
    data = client.get("/legal-workbench/catalog").json()
    assert len(data["cases"]) == 7
    assert len(data["templates"]) == 6
    assert any("2026年9月7日" in item["version"] for item in data["laws"])
    ids = {item["id"] for item in data["laws"]}
    for case in data["cases"]:
        assert set(case["law_ids"]) <= ids
        assert case["sources"] and all(source["sha256"] for source in case["sources"])
        for source in case["sources"]:
            assert (
                snapshot_digest(
                    (workbench.DATA / "ai-law-sources" / source["snapshot"]).read_bytes()
                )
                == source["sha256"]
            )
        if case["sources"] == [source for source in case["sources"] if source["id"] == "analysis"]:
            assert case["case_number"] == ""


def test_public_case_open_is_idempotent_and_preserves_source_metadata(legal_client):
    client, db = legal_client
    path = "/legal-workbench/cases/cn-shanghai-ai-face-copyright/open"
    first = client.post(path)
    assert first.status_code == 200, first.text
    assert client.post(path).json()["case_id"] == first.json()["case_id"]
    case = db.get(models.Case, first.json()["case_id"])
    assert "1326" in case.case_no and "7500" in case.raw_facts
    document = db.query(models.Document).filter_by(case_id=case.id).first()
    assert json.loads(document.parsed_json)["reference_case_id"] == "cn-shanghai-ai-face-copyright"
    assert db.query(models.Case).count() == 1


def test_generated_document_contains_case_law_evidence_and_persists_to_matter(legal_client):
    client, db = legal_client
    case_id = client.post("/legal-workbench/cases/cn-ai-voice-yin/open").json()["case_id"]
    original_version = db.get(models.Case, case_id).material_version
    response = client.post(
        "/legal-workbench/documents",
        json={
            "reference_case_id": "cn-ai-voice-yin",
            "template_id": "risk-analysis",
            "matter_case_id": case_id,
            "facts": "委托人提交录音合同，但AI化使用授权尚未提供。",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    report = body["report"]
    replay = client.get(f"/legal-workbench/documents/{report['id']}").json()
    assert replay == report
    downloaded = client.get(f"/legal-workbench/documents/{report['id']}/download?format=md")
    assert downloaded.status_code == 200
    assert "E01" in downloaded.text and "1023" in downloaded.text and "12142" in downloaded.text
    assert "AI化使用授权尚未提供" in downloaded.text
    assert "SHA-256" in downloaded.text
    stored = db.get(models.Document, body["attachment"]["document_id"])
    assert (
        stored.case_id == case_id
        and hashlib.sha256(stored.raw_text.encode()).hexdigest() == stored.checksum
    )
    assert stored.processing_status == "derived"
    assert db.query(models.RedactionRecord).filter_by(document_id=stored.id).count() == 0
    assert db.get(models.Case, case_id).material_version == original_version
    assert "AI化使用授权尚未提供" not in case_material_text(db, db.get(models.Case, case_id))


def test_untrusted_reference_and_changed_report_are_rejected(legal_client, tmp_path):
    client, db = legal_client
    assert client.post("/legal-workbench/cases/not-a-case/open").status_code == 404
    assert (
        client.post(
            "/legal-workbench/documents",
            json={"reference_case_id": "cn-ai-voice-yin", "template_id": "unknown"},
        ).status_code
        == 422
    )
    assert client.get("/legal-workbench/documents/../../secret").status_code == 404
    report = client.post(
        "/legal-workbench/documents",
        json={"reference_case_id": "cn-ai-voice-yin", "template_id": "case-analysis"},
    ).json()["report"]
    path = tmp_path / "uploads/legal-reports" / report["id"] / "report.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["sections"][0]["items"][0] = "changed"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert client.get(f"/legal-workbench/documents/{report['id']}").status_code == 409


def test_archiving_and_unlinking_derived_reports_preserves_confirmed_source_workflow(legal_client):
    from app.clock import utc_now
    from app.services.redaction_gateway import confirmed_redacted_material
    from app.services.workflow.steps.checkers import check_materials

    client, db = legal_client
    case_id = client.post("/legal-workbench/cases/cn-ai-voice-yin/open").json()["case_id"]
    case = db.get(models.Case, case_id)
    original = db.query(models.Document).filter_by(case_id=case_id).one()
    redaction = db.query(models.RedactionRecord).filter_by(document_id=original.id).one()
    redaction.status = "confirmed"
    redaction.analysis_mode = "redacted"
    redaction.redacted_text = original.raw_text
    redaction.confirmed_at = utc_now()
    db.commit()
    before = confirmed_redacted_material(db, case)
    version = case.material_version
    overview_before = cases_api.list_case_overviews(db)[0]
    assert overview_before.stage_code == "fact_review" and overview_before.legal_document_count == 0
    response = client.post(
        "/legal-workbench/documents",
        json={
            "reference_case_id": "cn-ai-voice-yin",
            "template_id": "evidence-plan",
            "matter_case_id": case_id,
            "facts": "此内容属于独立法律研判，不能回灌为案件原始事实。",
        },
    )
    assert response.status_code == 201, response.text
    assert confirmed_redacted_material(db, case) == before
    assert check_materials(db, case) == []
    assert case.material_version == version
    overview_after = cases_api.list_case_overviews(db)[0]
    assert overview_after.stage_code == overview_before.stage_code
    assert overview_after.legal_document_count == 1
    doc_id = response.json()["attachment"]["document_id"]
    assert documents_api.delete_document(case_id, doc_id, db, operation_id=None) == {"ok": True}
    assert case.material_version == version and confirmed_redacted_material(db, case) == before
    assert (
        client.get(f"/legal-workbench/documents/{response.json()['report']['id']}").status_code
        == 200
    )


@pytest.mark.parametrize("reviewed", [False, True])
def test_legacy_public_reading_workspace_upgrade_preserves_human_work(legal_client, reviewed):
    from app import schemas

    client, db = legal_client
    reference = workbench.reference_case("cn-shanghai-ai-face-copyright")
    item = cases_api.create_case(
        schemas.CaseCreate(
            title="案例研读 · " + reference["title"],
            claimant="公开案例研读",
            employer="公开案例研读",
            raw_facts=workbench.case_digest(reference),
        ),
        db,
    )
    original = db.query(models.Document).filter_by(case_id=item.id).one()
    checksum = original.checksum
    original.parsed_json = json.dumps(
        {"source_type": "published_case_digest", "reference_case_id": reference["id"]}
    )
    unit = db.query(models.WorkUnit).filter_by(case_id=item.id).first()
    if reviewed:
        unit.reviewer = "承办人"
        unit.status = "已确认"
    db.commit()
    response = client.post("/legal-workbench/cases/" + reference["id"] + "/open")
    assert response.status_code == 200, response.text
    db.refresh(item)
    assert item.workflow_mode == ("standard" if reviewed else "ai_case")
    assert db.get(models.Document, original.id).checksum == checksum
    if reviewed:
        assert db.get(models.WorkUnit, unit.id).reviewer == "承办人"
    else:
        assert [unit.code for unit in db.query(models.WorkUnit).filter_by(case_id=item.id)] == [
            "fact_extraction"
        ]


@pytest.mark.parametrize(
    "reference,required,excluded",
    [
        ("cn-ai-voice-yin", "录音制品权利与自然人声音权益", "匹配画面的场景"),
        ("cn-ai-companion-he", "虚拟角色", "局部换脸后整体表达"),
        ("cn-ai-hallucination-liang", "损害及因果关系", "著作权基础"),
    ],
)
def test_document_proof_tasks_match_reference_dispute(
    legal_client, monkeypatch, reference, required, excluded
):
    from app.services import forensic_runs

    monkeypatch.setattr(
        forensic_runs,
        "get_run",
        lambda run_id, verify: {
            "id": run_id,
            "state": "complete",
            "result_sha256": "a" * 64,
            "filename": "record.wav",
            "source_sha256": "b" * 64,
            "model": {"name": "AASIST"},
            "summary": {"title": "未检出稳定的语音合成信号"},
        },
    )
    client, db = legal_client
    for template in ("risk-analysis", "evidence-plan"):
        response = client.post(
            "/legal-workbench/documents",
            json={
                "reference_case_id": reference,
                "template_id": template,
                "forensic_run_id": "6187b969-d0fc-481d-86ab-f40c56a8c883",
            },
        )
        assert response.status_code == 201, response.text
        text = json.dumps(response.json()["report"]["sections"], ensure_ascii=False)
        assert required in text and excluded not in text
        assert "结合参考判例核查局部换脸" not in text
