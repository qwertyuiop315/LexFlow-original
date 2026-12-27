import hashlib
import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.content_matters import comparison_summary, router
from app.clock import utc_now
from app.database import get_db
from app.services import forensic_runs


def test_comparison_counts_are_summed_across_suspect_videos():
    assert (
        comparison_summary(
            {
                "comparisons": [
                    {"compared_samples": 96, "matched_samples": 66},
                    {"compared_samples": 24, "matched_samples": 0},
                ]
            }
        )
        == "2 份比对视频 · 120 个采样点中 66 个匹配"
    )
    assert comparison_summary({}) == "片段比对已完成"


@pytest.fixture
def matter_client(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    from app.api.ai_legal_workbench import router as legal_router

    app.include_router(legal_router)
    with TestClient(app) as client:
        yield client, db
    db.close()
    engine.dispose()


def create(client, scenario="voice-misuse", **extra):
    r = client.post(
        "/content-matters", json={"scenario_id": scenario, "title": "用户的核验事项", **extra}
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_scenario_references_exist_and_keep_personality_and_copyright_distinct(matter_client):
    from app.services.ai_legal_workbench import catalog

    client, _ = matter_client
    references = {case["id"] for case in catalog()["cases"]}
    scenarios = {item["id"]: item for item in client.get("/content-matters/scenarios").json()}
    assert all(item["reference"] in references for item in scenarios.values())
    assert scenarios["face-misuse"]["reference"] == "cn-ai-portrait-peng"
    assert scenarios["video-reuse"]["reference"] == "cn-shanghai-ai-face-copyright"


@pytest.mark.parametrize("scenario", ["video-reuse", "voice-misuse", "face-misuse"])
def test_scenario_intake_preserves_empty_facts_and_controlled_case(matter_client, scenario):
    client, db = matter_client
    value = create(client, scenario)
    case = db.get(models.Case, value["case_id"])
    assert case.workflow_mode == "ai_case"
    assert not case.raw_facts
    assert db.query(models.CaseFact).count() == 0
    assert db.query(models.AIOutput).count() == 0
    assert db.query(models.Document).count() == 0
    assert not any(m["done"] for m in value["milestones"])
    assert value["next_step"]["title"] == "整理原件"
    assert f"matter={case.id}" in value["tool_href"]
    assert client.get("/content-matters").json()[0]["case_id"] == case.id


def test_user_intake_text_does_not_count_as_media_original(matter_client):
    client, db = matter_client
    value = create(client, facts="我发现一段疑似未经授权使用本人声音的录音，尚待核验。")
    assert value["facts"].startswith("我发现")
    assert value["metrics"]["originals"] == 0
    assert not value["milestones"][0]["done"]
    assert db.query(models.Document).count() == 1


def test_editing_case_label_keeps_registered_task_and_progress(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    db.get(models.Case, case_id).case_type = "承办人自定义分类"
    db.commit()
    assert client.get(f"/content-matters/{case_id}").json()["scenario"]["id"] == "voice-misuse"
    assert client.get("/content-matters").json()[0]["case_id"] == case_id


def retain_record(db, case_id, kind="audio", status="pending_review"):
    # Storage/integrity fixture, not a simulated inference test.
    run_id = str(uuid.uuid4())
    original = b"retained test audio"
    directory = forensic_runs.run_dir(run_id)
    directory.mkdir(parents=True)
    (directory / "original.media").write_bytes(original)
    value = {
        "id": run_id,
        "kind": kind,
        "state": "complete",
        "source_sha256": hashlib.sha256(original).hexdigest(),
        "summary": {"title": "本次模型线索"},
    }
    result_sha = hashlib.sha256(forensic_runs.canonical(value)).hexdigest()
    forensic_runs.atomic_json(
        directory / "result.json", {"result": value, "result_sha256": result_sha}
    )
    artifact = models.EvidenceArtifact(
        case_id=case_id,
        artifact_type="detection",
        title="本案技术记录",
        source_sha256=value["source_sha256"],
        derived_sha256=result_sha,
        storage_policy="local_case_store",
        status=status,
        payload=json.dumps({"run_id": run_id}),
    )
    db.add(artifact)
    db.commit()
    return directory, artifact


def test_progress_requires_valid_original_applicable_model_review_and_document(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    value = client.get(f"/content-matters/{case_id}").json()
    assert [m["done"] for m in value["milestones"]] == [True, True, False, False]
    assert value["next_step"]["title"] == "人工复核"
    assert f"forensic={directory.name}" in value["legal_href"]
    artifact.status = "confirmed"
    db.commit()
    assert client.get(f"/content-matters/{case_id}").json()["next_step"]["title"] == "形成文书"
    db.add(
        models.Document(
            case_id=case_id,
            filename="研判文书.md",
            file_type="txt",
            processing_status="derived",
            parsed_json=json.dumps(
                {"source_type": "verified_legal_document", "report_id": "fixture"}
            ),
        )
    )
    db.commit()
    value = client.get(f"/content-matters/{case_id}").json()
    assert value["state"] == "ready" and value["next_step"] is None
    assert value["metrics"] == {"originals": 1, "analyses": 1, "confirmed": 1, "documents": 1}
    # Tampering invalidates progress even though the case artifact was confirmed.
    (directory / "original.media").write_bytes(b"changed")
    value = client.get(f"/content-matters/{case_id}").json()
    assert value["state"] == "in_progress" and value["metrics"]["analyses"] == 0
    assert value["unavailable_artifact_ids"] == [artifact.id]


def test_unrelated_deleted_or_metadata_only_records_cannot_complete_analysis(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    retain_record(db, case_id, kind="video", status="confirmed")
    _, deleted = retain_record(db, case_id, status="confirmed")
    deleted.deleted_at = utc_now()
    db.add(
        models.EvidenceArtifact(
            case_id=case_id,
            artifact_type="detection",
            title="仅浏览器元数据",
            status="confirmed",
            payload="{}",
        )
    )
    db.commit()
    value = client.get(f"/content-matters/{case_id}").json()
    assert value["metrics"]["analyses"] == 0
    assert not value["milestones"][1]["done"]


def test_one_confirmation_cannot_hide_another_pending_record(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    directory, confirmed = retain_record(db, case_id, status="confirmed")
    _, pending = retain_record(db, case_id)
    db.add_all(
        [
            models.EvidenceReview(artifact_id=confirmed.id, reviewer="甲", decision="needs_more"),
            models.EvidenceReview(
                artifact_id=confirmed.id, reviewer="乙", decision="confirmed", note="确认片段"
            ),
        ]
    )
    db.commit()
    value = client.get(f"/content-matters/{case_id}").json()
    assert f"forensic={directory.name}" in value["legal_href"]
    assert value["records"][0]["latest_review"]["note"] == "确认片段"
    assert value["records"][1]["latest_review"] is None
    assert value["metrics"]["confirmed"] == 1 and value["metrics"]["analyses"] == 2
    assert not value["milestones"][2]["done"]
    assert value["next_step"]["title"] == "人工复核"
    pending.status = "confirmed"
    db.commit()
    assert client.get(f"/content-matters/{case_id}").json()["milestones"][2]["done"]


def test_brief_uses_actual_records_without_inventing_findings(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    empty = client.get(f"/content-matters/{case_id}/brief")
    assert empty.status_code == 200
    assert "尚无可校验的技术记录" in empty.text
    assert "[ ] 技术核验" in empty.text
    directory, _ = retain_record(db, case_id)
    brief = client.get(f"/content-matters/{case_id}/brief").text
    assert "本次模型线索" in brief and "pending_review" in brief
    assert "原件 SHA-256" in brief
    exported = client.get(f"/content-matters/{case_id}/brief?format=json").json()
    assert exported["records"][0]["run_id"] == directory.name
    assert client.get(f"/content-matters/{case_id}/brief?format=exe").status_code == 422


def test_invalid_intake_and_deleted_cases_do_not_create_or_leak_tasks(matter_client):
    client, db = matter_client
    for body in [
        {"scenario_id": "unknown", "title": "事项"},
        {"scenario_id": "voice-misuse", "title": "  "},
    ]:
        assert client.post("/content-matters", json=body).status_code == 422
    assert db.query(models.Case).count() == 0
    case_id = create(client)["case_id"]
    db.get(models.Case, case_id).deleted_at = utc_now()
    db.commit()
    assert client.get("/content-matters").json() == []
    assert client.get(f"/content-matters/{case_id}").status_code == 404
    assert client.get(f"/content-matters/{case_id}/brief").status_code == 404


def test_task_documents_require_this_case_confirmed_record_and_user_facts(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    body = {
        "matter_case_id": case_id,
        "reference_case_id": "cn-ai-voice-yin",
        "template_id": "evidence-list",
        "forensic_run_id": directory.name,
        "facts": "仅核对公开演示录音，不主张侵权。",
    }
    assert client.post("/legal-workbench/documents", json=body).status_code == 409
    artifact.status = "confirmed"
    db.commit()
    assert (
        client.post(
            "/legal-workbench/documents", json={**body, "forensic_run_id": str(uuid.uuid4())}
        ).status_code
        == 409
    )
    assert (
        client.post("/legal-workbench/documents", json={**body, "facts": "  "}).status_code == 422
    )
    assert db.query(models.Document).count() == 0


def test_explanation_version_rejection_and_document_snapshot(matter_client):
    from app.api.evidence import router as evidence_router
    from app.services.evidence_cards import cards_for, edition

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    run = forensic_runs.get_run(directory.name)
    # Populate the same immutable envelope fields used by document generation.
    run = {
        k: v
        for k, v in run.items()
        if k not in ("reviews", "result_sha256", "review_history_sha256")
    }
    run.update(
        filename="fixture.wav",
        model={"name": "fixture", "sha256": "00"},
        summary={"title": "测试信号", "band": "uncertain", "coverage": 0.55},
    )
    sha = hashlib.sha256(forensic_runs.canonical(run)).hexdigest()
    forensic_runs.atomic_json(directory / "result.json", {"result": run, "result_sha256": sha})
    base = cards_for({**run, "result_sha256": sha})
    artifact.derived_sha256 = sha
    artifact.payload = json.dumps({"run_id": directory.name, "evidence_cards": base})
    db.commit()
    path = f"/evidence-artifacts/{artifact.id}/reviews"
    doc = {
        "matter_case_id": case_id,
        "reference_case_id": "cn-ai-voice-yin",
        "template_id": "evidence-list",
        "forensic_run_id": directory.name,
        "facts": "测试客户陈述。",
    }
    selected = edition(base, "limits")
    review = {
        "reviewer": "复核员",
        "decision": "confirmed",
        "note": "已比对原件",
        "explanation_tip": "limits",
        "explanation_sha256": selected["sha256"],
    }
    assert client.post(path, json={**review, "explanation_sha256": "0" * 64}).status_code == 409
    assert client.post("/legal-workbench/documents", json=doc).status_code == 409
    assert client.post(path, json=review).status_code == 200
    response = client.post("/legal-workbench/documents", json=doc)
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["adopted_explanations"] == [selected]
    assert selected["sha256"] in db.query(models.Document).one().raw_text
    assert client.post(path, json={**review, "decision": "rejected"}).status_code == 200
    assert client.post("/legal-workbench/documents", json=doc).status_code == 409
    assert db.query(models.Document).count() == 1
    assert client.post(path, json=review).status_code == 200
    assert (
        client.post(
            "/legal-workbench/documents", json={**doc, "comparison_run_id": directory.name}
        ).status_code
        == 409
    )
    assert client.post("/legal-workbench/documents", json=doc).status_code == 201
    db.refresh(artifact)
    assert len(json.loads(artifact.payload)["explanation_reviews"]) == 3
    assert db.query(models.Document).count() == 2


def test_opt_in_advice_only_transmits_categories(matter_client, monkeypatch):
    from app.api.evidence import router as evidence_router
    from app.services.evidence_cards import cards_for
    from app.services.llm.gateway import LLMGateway, LLMGatewayError

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    base = cards_for(forensic_runs.get_run(directory.name, True))
    artifact.payload = json.dumps({"run_id": directory.name, "evidence_cards": base})
    db.commit()
    url = f"/evidence-artifacts/{artifact.id}/explanation-suggestion"

    def select(self, **request):
        assert set(json.loads(request["messages"][1]["content"])) == {"comparison", "inconclusive"}
        assert all(type(v) is bool for v in json.loads(request["messages"][1]["content"]).values())
        return '{"tip":"limits"}', {}

    monkeypatch.setattr(LLMGateway, "generate", select)
    result = client.post(url).json()
    assert result["mode"] == "llm_selected" and result["explanation"]["cards"] == base["cards"]

    def unavailable(self, **request):
        raise LLMGatewayError("unavailable")

    monkeypatch.setattr(LLMGateway, "generate", unavailable)
    result = client.post(url).json()
    assert result["mode"] == "rule_fallback" and result["explanation"]["tip"] == "locate"
    assert not db.query(models.EvidenceReview).count()


@pytest.mark.parametrize("reason", ["missing_hash", "changed_original", "altered_cards"])
def test_card_review_and_advice_require_intact_record(matter_client, reason):
    from app.api.evidence import router as evidence_router
    from app.services.evidence_cards import cards_for, edition

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    base = cards_for(forensic_runs.get_run(directory.name, True))
    if reason == "altered_cards":
        base["cards"][0]["observation"] = "changed"
    artifact.payload = json.dumps({"run_id": directory.name, "evidence_cards": base})
    db.commit()
    path = f"/evidence-artifacts/{artifact.id}"
    review = {"decision": "confirmed", "reviewer": "审阅人"}
    if reason == "changed_original":
        (directory / "original.media").write_bytes(b"changed test fixture")
    if reason != "missing_hash":
        review["explanation_sha256"] = edition(base)["sha256"]
        assert client.post("/v1" + path + "/advice", json={"strategy": "rules"}).status_code == 409
    assert client.post(path + "/reviews", json=review).status_code == 409
    assert db.get(models.EvidenceArtifact, artifact.id).status == "pending_review"
    assert db.query(models.EvidenceReview).count() == 0


def test_legacy_artifact_still_supports_unversioned_review(matter_client):
    from app.api.evidence import router as evidence_router

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    _, artifact = retain_record(db, case_id)
    path = f"/evidence-artifacts/{artifact.id}/reviews"
    for decision in ("confirmed", "needs_more"):
        assert client.post(path, json={"decision": decision}).status_code == 200
    assert db.get(models.EvidenceArtifact, artifact.id).status == "confirmed"


def test_advice_v1_rules_version_guard_and_strict_input(matter_client, monkeypatch):
    from app.api.evidence import router as evidence_router
    from app.services.evidence_advice import GatewayAdviceProvider
    from app.services.evidence_cards import cards_for, edition

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    base = cards_for(forensic_runs.get_run(directory.name, True))
    artifact.payload = json.dumps({"run_id": directory.name, "evidence_cards": base})
    db.commit()
    url = f"/v1/evidence-artifacts/{artifact.id}/advice"

    def unexpected(*args):
        pytest.fail("Provider must not be called for rules, invalid data or stale hashes")

    monkeypatch.setattr(GatewayAdviceProvider, "select", unexpected)
    response = client.post(
        url, json={"strategy": "rules", "expected_result_sha256": base["result_sha256"]}
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"api_version": "v1", "mode": "rules", "explanation": edition(base)}
    assert (
        client.post(url, json={"strategy": "ai", "expected_result_sha256": "f" * 64}).status_code
        == 409
    )
    assert client.post(url, json={"prompt": "free text"}).status_code == 422
    assert not db.query(models.EvidenceReview).count()


def test_incorrect_provider_configuration_keeps_rule_edition(matter_client, monkeypatch):
    from app.api.evidence import router as evidence_router
    from app.services.evidence_cards import cards_for, edition

    client, db = matter_client
    client.app.include_router(evidence_router)
    case_id = create(client)["case_id"]
    directory, artifact = retain_record(db, case_id)
    base = cards_for(forensic_runs.get_run(directory.name, True))
    artifact.payload = json.dumps({"run_id": directory.name, "evidence_cards": base})
    db.commit()
    monkeypatch.setenv("LLM_PROVIDER", "invalid-provider-for-test")
    result = client.post(f"/v1/evidence-artifacts/{artifact.id}/advice", json={"strategy": "ai"})
    assert result.json() == {
        "api_version": "v1",
        "mode": "rule_fallback",
        "explanation": edition(base),
    }


def test_mirrored_video_cards_match_archived_document(matter_client, tmp_path, monkeypatch):
    import cv2
    import numpy as np

    from app.api.evidence import router as evidence_router
    from app.api.video_comparison import router as comparison_router

    client, db = matter_client
    client.app.include_router(evidence_router)
    client.app.include_router(comparison_router)
    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    case_id = create(client, scenario="video-reuse")["case_id"]
    background = np.random.default_rng(157).integers(0, 255, (180, 320, 3), dtype=np.uint8)
    uploads = []
    for field in ("source", "suspects"):
        path = tmp_path / (field + ".avi")
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 12, (320, 180))
        try:
            assert writer.isOpened()
            for index in range(36):
                frame = np.roll(background, index * 2, axis=1)
                writer.write(frame if field == "source" else cv2.flip(frame, 1))
        finally:
            writer.release()
        uploads.append((field, (path.name, path.read_bytes(), "video/x-msvideo")))
    response = client.post("/vision/comparisons/runs", files=uploads, data={"samples": "96"})
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    path = f"/vision/comparisons/runs/{run_id}"
    result = client.get(path).json()
    assert result["state"] == "complete", result.get("error")
    comparison = result["comparisons"][0]
    assert 0 < comparison["matched_samples"] <= comparison["compared_samples"]
    cards = client.get(path + "/explanation").json()
    assert cards["result_sha256"] == result["result_sha256"]
    assert f"匹配 {comparison['matched_samples']} 点" in cards["cards"][0]["observation"]
    artifact_id = client.post(path + "/archive", json={"case_id": case_id}).json()["id"]
    advice = client.post(
        f"/v1/evidence-artifacts/{artifact_id}/advice",
        json={"strategy": "rules", "expected_result_sha256": result["result_sha256"]},
    )
    assert advice.json()["explanation"] == cards
    review = client.post(
        f"/evidence-artifacts/{artifact_id}/reviews",
        json={
            "decision": "confirmed",
            "explanation_sha256": cards["sha256"],
            "explanation_tip": cards["tip"],
        },
    )
    assert review.status_code == 200, review.text
    document = client.post(
        "/legal-workbench/documents",
        json={
            "matter_case_id": case_id,
            "comparison_run_id": run_id,
            "template_id": "evidence-list",
            "reference_case_id": "cn-shanghai-ai-face-copyright",
            "facts": "测试生成的镜像视频。",
        },
    )
    assert document.status_code == 201, document.text
    assert document.json()["report"]["adopted_explanations"] == [cards]
    assert cards["sha256"] in db.query(models.Document).one().raw_text


def test_media_overview_ignores_other_modules(matter_client):
    client, db = matter_client
    case_id = create(client)["case_id"]
    for engine, kind in [("lexflow-origin-v1", "detection"), ("os-compare-v1", "comparison")]:
        db.add(
            models.EvidenceArtifact(
                case_id=case_id,
                artifact_type=kind,
                engine=engine,
                payload=json.dumps({"run_id": str(uuid.uuid4())}),
            )
        )
    db.commit()
    overview = client.get(f"/content-matters/{case_id}").json()
    assert overview["unavailable_artifact_ids"] == []
    assert overview["records"] == []
