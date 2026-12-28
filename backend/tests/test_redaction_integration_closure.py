from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models, schemas
from app.api import case_management as case_management_api
from app.api import redactions as redactions_api
from app.database import get_db
from app.presenters import serialize_redaction
from app.services.facts import extraction
from app.services.redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material
from app.services.redaction_records import create_redaction_record
from app.services.versioning import advance_material_version
from app.services.workflow import compute_workflow_state
from app.services.workflow.stale import fact_is_stale, issue_is_stale


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def add_ai_case(
    db: Session, text: str, *, title: str = "脱敏集成案件"
) -> tuple[models.Case, models.Document]:
    case = models.Case(
        title=title,
        claimant="张三",
        employer="上海远洋建设有限公司",
        raw_facts=text,
        workflow_mode="ai_case",
    )
    db.add(case)
    db.flush()
    document = models.Document(
        case_id=case.id,
        filename="案件事实.txt",
        original_filename="案件事实.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text=text,
        processing_status="ready",
    )
    db.add(document)
    db.commit()
    return case, document


def confirm_record(
    db: Session, case: models.Case, document: models.Document
) -> models.RedactionRecord:
    record = create_redaction_record(db, case, document)
    for item in record.items:
        item.review_status = "已接受"
    db.commit()
    payload = redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)
    return db.get(models.RedactionRecord, payload["id"])


def test_gateway_distinguishes_not_reviewed_stale_and_source_version_mismatch(db: Session) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    record = create_redaction_record(db, case, document)
    db.commit()

    with pytest.raises(RedactionInputRequiredError) as not_reviewed:
        confirmed_redacted_material(db, case)
    assert not_reviewed.value.code == "REDACTION_NOT_REVIEWED"

    document.raw_text = "张三电话13900139000。"
    db.commit()
    with pytest.raises(RedactionInputRequiredError) as stale:
        confirmed_redacted_material(db, case)
    assert stale.value.code == "REDACTION_STALE"

    document.raw_text = "张三电话13800138000。"
    record.status = "confirmed"
    record.source_material_version = case.material_version - 1
    db.commit()
    with pytest.raises(RedactionInputRequiredError) as mismatch:
        confirmed_redacted_material(db, case)
    assert mismatch.value.code == "REDACTION_SOURCE_VERSION_MISMATCH"


@pytest.mark.parametrize("invalid_kind", ["star", "plaintext", "offset", "failed", "stale"])
def test_confirmation_rejects_invalid_or_failed_records(db: Session, invalid_kind: str) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    record = create_redaction_record(db, case, document)
    for item in record.items:
        item.review_status = "已接受"
    target = record.items[0]
    if invalid_kind == "star":
        target.replacement = "张**"
    elif invalid_kind == "plaintext":
        target.replacement = document.raw_text[target.start_offset : target.end_offset]
    elif invalid_kind == "offset":
        target.end_offset = len(document.raw_text) + 10
    elif invalid_kind == "failed":
        record.status = "failed"
        record.error_code = "REDACTION_INPUT_INVALID"
        record.error_message = "测试识别失败"
    elif invalid_kind == "stale":
        document.raw_text += "原文发生变化"
    db.commit()

    with pytest.raises(HTTPException) as error:
        redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)
    assert error.value.status_code in {409, 422}


def test_confirmed_edit_creates_revision_and_preserves_confirmed_history(db: Session) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    confirmed = confirm_record(db, case, document)
    original_text = confirmed.redacted_text
    item = next(item for item in confirmed.items if item.entity_type == "手机号")

    revised = redactions_api.update_redaction_item(
        confirmed.id,
        item.id,
        schemas.RedactionItemUpdate(replacement="【手机号_099】"),
        db,
    )
    db.refresh(confirmed)

    assert revised["id"] != confirmed.id
    assert revised["version"] == confirmed.version + 1
    assert revised["status"] == "draft"
    assert confirmed.status == "confirmed"
    assert confirmed.redacted_text == original_text
    with pytest.raises(RedactionInputRequiredError) as blocked:
        confirmed_redacted_material(db, case)
    assert blocked.value.code == "REDACTION_NOT_REVIEWED"


@pytest.fixture()
def client(db: Session):
    main.app.dependency_overrides[get_db] = lambda: db
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


REVIEW_STATUS_CASES = [
    ("待确认", True),
    ("已确认", True),
    ("已接受", True),
    ("人工新增", True),
    ("已保留", True),
    ("已驳回", True),
    ("已移除", True),
    ("差不多了", False),
    ("", False),
    (None, False),
]


@pytest.mark.parametrize(("status", "accepted"), REVIEW_STATUS_CASES)
def test_changing_a_sensitive_item_only_takes_known_statuses(
    db: Session, client: TestClient, status: str | None, accepted: bool
) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    record = create_redaction_record(db, case, document)
    db.commit()
    item = record.items[0]

    response = client.patch(
        f"/redactions/{record.id}/items/{item.id}", json={"review_status": status}
    )

    db.refresh(item)
    assert response.status_code == (200 if accepted else 422)
    assert item.review_status == (status if accepted else "待确认")


@pytest.mark.parametrize(("status", "accepted"), REVIEW_STATUS_CASES)
def test_adding_a_sensitive_item_only_takes_known_statuses(
    db: Session, client: TestClient, status: str | None, accepted: bool
) -> None:
    case, document = add_ai_case(db, "代号甲乙丙参与了项目。")
    record = create_redaction_record(db, case, document)
    db.commit()

    response = client.post(
        f"/redactions/{record.id}/items",
        json={
            "start_offset": 2,
            "end_offset": 5,
            "entity_type": "自然人姓名",
            "review_status": status,
        },
    )

    db.refresh(record)
    assert response.status_code == (200 if accepted else 422)
    assert [item.review_status for item in record.items] == ([status] if accepted else [])


@pytest.mark.parametrize(
    ("body", "accepted"),
    [
        ({}, True),
        ({"review_status": "已接受"}, True),
        ({"review_status": "已驳回"}, False),
        ({"review_status": "差不多了"}, False),
    ],
)
def test_batch_accept_can_only_mark_items_as_accepted(
    db: Session, client: TestClient, body: dict[str, str], accepted: bool
) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    record = create_redaction_record(db, case, document)
    db.commit()

    response = client.post(f"/redactions/{record.id}/items/batch-accept", json=body)

    db.refresh(record)
    assert response.status_code == (200 if accepted else 422)
    statuses = {item.review_status for item in record.items}
    assert ("已接受" in statuses) is accepted
    assert statuses <= {"待确认", "已接受"}


def test_case_create_materializes_text_and_creates_review_record(db: Session) -> None:
    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        response = client.post(
            "/cases",
            json={
                "title": "粘贴事实案件",
                "claimant": "张三",
                "employer": "上海远洋建设有限公司",
                "raw_facts": "张三电话13800138000。",
            },
        )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    case_id = response.json()["id"]
    document = db.query(models.Document).filter_by(case_id=case_id).one()
    record = db.query(models.RedactionRecord).filter_by(case_id=case_id).one()
    assert document.storage_provider == "case_raw_facts"
    assert record.status == "detected"
    assert record.source_material_version == db.get(models.Case, case_id).material_version


def test_unchanged_detected_record_survives_an_unrelated_material_addition(db: Session) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    first = create_redaction_record(db, case, document)
    db.commit()
    second = models.Document(
        case_id=case.id,
        filename="补充材料.txt",
        original_filename="补充材料.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text="补充材料不改变第一份文本。",
        processing_status="ready",
    )
    db.add(second)
    db.flush()
    advance_material_version(
        db,
        case.id,
        reason="新增无关材料",
        source="test_material_add",
    )
    db.commit()
    db.refresh(first)
    db.refresh(case)

    assert first.status == "detected"
    assert first.source_material_version == case.material_version
    assert serialize_redaction(first)["source_current"] is True


def test_regex_and_llm_mode_is_now_enabled_with_llm_fallback(db: Session) -> None:
    """REGEX_AND_LLM mode is now the default and should succeed (with LLM as best-effort)."""
    case, document = add_ai_case(db, "张三电话13800138000。")
    result = redactions_api.detect_redaction(
        case.id,
        schemas.RedactionDetectRequest(
            document_id=document.id,
            detection_mode="REGEX_AND_LLM",
        ),
        db,
    )
    assert result is not None
    assert result["status"] in ("detected", "draft")


def test_local_fallback_is_marked_and_receives_confirmed_redacted_text(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, document = add_ai_case(db, "张三电话13800138000。")
    confirmed = confirm_record(db, case, document)
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    extraction.run_ai_fact_extraction(db, case, unit)
    output = (
        db.query(models.AIOutput).filter_by(case_id=case.id, output_type="fact_extraction").one()
    )
    snapshot = json.loads(output.input_snapshot_json)
    meta = json.loads(output.meta_json)

    assert snapshot["provider_mode"] == "LOCAL_FALLBACK"
    assert meta["llm"]["provider_mode"] == "LOCAL_FALLBACK"
    assert snapshot["redaction_versions"][0]["redaction_id"] == confirmed.id
    assert snapshot["input_hash"]


def test_full_redaction_fact_invalidation_and_rerun_loop(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = "张三电话13800138000。"
    case, document = add_ai_case(db, original)
    first_redaction = confirm_record(db, case, document)
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()

    def fake_fact_extraction(_case, material_text: str) -> dict:
        assert "13800138000" not in material_text
        assert "13900139000" not in material_text
        return {
            "case_summary": material_text,
            "parties": {"claimant": "【自然人_001】", "employer": "", "other_parties": []},
            "key_facts": [
                {
                    "category": "一般事实",
                    "content": material_text,
                    "confidence": "高",
                    "source": "脱敏材料",
                }
            ],
            "timeline": [],
            "pending_facts": [],
            "fact_confidence": "高",
            "_llm": {"provider": "test", "execution_mode": "llm", "provider_mode": "REAL_LLM"},
        }

    monkeypatch.setattr(extraction, "fact_extraction", fake_fact_extraction)
    extraction.run_ai_fact_extraction(db, case, unit)
    first_fact = db.query(models.CaseFact).filter_by(case_id=case.id).one()
    first_output = (
        db.query(models.AIOutput).filter_by(case_id=case.id, output_type="fact_extraction").one()
    )

    other_case, other_document = add_ai_case(db, "李四电话13700137000。", title="无关案件")
    other_redaction = confirm_record(db, other_case, other_document)
    other_version = other_case.material_version

    case_management_api.update_case_management(
        case.id,
        schemas.CaseManagementUpdate(raw_facts="张三电话13900139000。"),
        db,
    )
    db.refresh(case)
    db.refresh(first_redaction)
    db.refresh(other_case)
    assert first_redaction.status == "superseded"
    assert fact_is_stale(first_fact, case)
    assert first_output.material_version != case.material_version
    assert other_case.material_version == other_version
    assert other_redaction.status == "confirmed"

    latest = (
        db.query(models.RedactionRecord)
        .filter_by(case_id=case.id)
        .order_by(
            models.RedactionRecord.version.desc(),
        )
        .first()
    )
    assert latest.status == "detected"
    for item in latest.items:
        item.review_status = "已接受"
    db.commit()
    redactions_api.confirm_redaction(latest.id, schemas.RedactionConfirm(), db)
    extraction.run_ai_fact_extraction(db, case, unit)

    outputs = (
        db.query(models.AIOutput)
        .filter_by(
            case_id=case.id,
            output_type="fact_extraction",
        )
        .order_by(models.AIOutput.version)
        .all()
    )
    assert len(outputs) == 2
    new_snapshot = json.loads(outputs[-1].input_snapshot_json)
    assert new_snapshot["redaction_versions"][0]["redaction_id"] == latest.id
    assert outputs[-1].material_version == case.material_version


def test_material_change_marks_dependent_issues_stale_via_fact_lineage(db: Session) -> None:
    case, _ = add_ai_case(db, "张三电话13800138000。")
    fact = models.CaseFact(
        case_id=case.id,
        ai_fact="【自然人_001】电话【手机号_001】。",
        human_fact="【自然人_001】电话【手机号_001】。",
        status="已确认",
        material_version=case.material_version,
        fact_version=case.fact_version,
    )
    issue = models.CaseIssue(
        case_id=case.id,
        title="依赖事实的虚构争点",
        description="材料变化后应沿事实血缘失效。",
        status="人工确认",
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add_all([fact, issue])
    db.commit()

    case.material_version += 1
    db.commit()
    db.refresh(case)

    assert issue_is_stale(issue, case, db) is True
    state = compute_workflow_state(db, case)
    stale_issue = next(item for item in state.stale_outputs if item.entity_type == "issue")
    assert stale_issue.stale_reason == "material_version_changed"
    assert stale_issue.required_action == "rerun_issue_identification"
