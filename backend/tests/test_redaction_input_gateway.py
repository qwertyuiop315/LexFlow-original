from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models, schemas
from app.agents.document_parser import parse_document
from app.agents.llm_provider import StructuredOutputError
from app.api import redactions as redactions_api
from app.database import get_db
from app.services import work_unit_runner
from app.services.facts import extraction
from app.services.issues import identification
from app.services.redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material
from app.services.redaction_records import create_redaction_record
from app.services.redaction_review import (
    REVIEWED_REDACTION_STATUSES,
    unconfirmed_required_redaction_items,
)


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


def add_case_and_document(db: Session, text: str) -> tuple[models.Case, models.Document]:
    case = models.Case(
        title="张三与北京星河科技有限公司纠纷",
        claimant="张三",
        employer="北京星河科技有限公司",
        raw_facts=text,
        workflow_mode="ai_case",
    )
    db.add(case)
    db.flush()
    document = models.Document(
        case_id=case.id,
        filename="现场输入案件事实.txt",
        original_filename="现场输入案件事实.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text=text,
        processing_status="ready",
    )
    db.add(document)
    db.commit()
    db.refresh(case)
    db.refresh(document)
    return case, document


def confirm_all_detected_items(
    db: Session, case: models.Case, document: models.Document
) -> models.RedactionRecord:
    record = create_redaction_record(db, case, document)
    for item in record.items:
        item.review_status = "已接受"
    db.commit()
    payload = redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)
    return db.get(models.RedactionRecord, payload["id"])


def test_unconfirmed_or_missing_redaction_blocks_fact_extraction_without_raw_fallback(
    db: Session,
) -> None:
    case, _ = add_case_and_document(db, "张三的手机号是13800138000。")
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()

    result = extraction.run_ai_fact_extraction(db, case, unit)

    assert result.status == "待处理"
    payload = json.loads(result.output_json)
    assert payload["blocked"]["code"] == "NO_CONFIRMED_REDACTION"
    assert payload["input_snapshot"]["material_version"] == case.material_version
    assert db.query(models.AIOutput).filter_by(case_id=case.id).count() == 0


def test_high_risk_item_must_be_confirmed_before_redaction_can_be_confirmed(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = create_redaction_record(db, case, document)
    db.commit()

    with pytest.raises(Exception) as exc_info:
        redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)

    assert getattr(exc_info.value, "status_code", None) == 422
    assert "所有需要人工确认的敏感项" in str(exc_info.value.detail)


def test_quick_apply_route_accepts_and_confirms_current_redaction(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = create_redaction_record(db, case, document)
    before_version = case.material_version

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        first = client.post(
            f"/redactions/{record.id}/quick-apply",
            headers={"Idempotency-Key": "quick-apply-test"},
        )
        repeated = client.post(
            f"/redactions/{record.id}/quick-apply",
            headers={"Idempotency-Key": "quick-apply-test"},
        )
    finally:
        main.app.dependency_overrides.clear()

    db.refresh(case)
    db.refresh(record)
    assert first.status_code == 200
    assert repeated.status_code == 200
    assert first.json()["status"] == "confirmed"
    assert repeated.json()["status"] == "confirmed"
    assert record.status == "confirmed"
    assert case.material_version == before_version + 1
    assert not unconfirmed_required_redaction_items(record)
    assert all(item.review_status in REVIEWED_REDACTION_STATUSES for item in record.items)
    assert (
        db.query(models.WorkflowEvent)
        .filter_by(
            case_id=case.id,
            event_type="redaction_confirmed",
        )
        .count()
        == 1
    )
    material = confirmed_redacted_material(db, case)
    assert "张三" not in material.text
    assert "13800138000" not in material.text


def test_redaction_confirmation_recovers_historical_fact_prerequisite_failure(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    unit = models.WorkUnit(
        case_id=case.id,
        code="fact_extraction",
        title="事实提取",
        sequence=1,
        status="失败",
        output_json=json.dumps(
            {
                "error": {
                    "code": "REDACTION_NOT_REVIEWED",
                    "message": "脱敏版本尚未完成人工复核",
                    "attempts": 0,
                },
                "retryable": True,
            },
            ensure_ascii=False,
        ),
    )
    db.add(unit)
    record = create_redaction_record(db, case, document)
    for item in record.items:
        item.review_status = "已接受"
    db.commit()

    redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)

    db.refresh(case)
    db.refresh(unit)
    payload = json.loads(unit.output_json)
    assert unit.status == "需重新生成"
    assert payload["ready"] is True
    assert payload["reason"] == "redaction_confirmed"
    assert payload["input_snapshot"]["material_version"] == case.material_version
    assert payload["previous_block"]["code"] == "REDACTION_NOT_REVIEWED"


def test_confirmed_redaction_allows_retry_of_legacy_prerequisite_failure(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    confirm_all_detected_items(db, case, document)
    unit = models.WorkUnit(
        case_id=case.id,
        code="fact_extraction",
        title="事实提取",
        sequence=1,
        status="失败",
        output_json=json.dumps(
            {
                "error": {
                    "code": "REDACTION_NOT_REVIEWED",
                    "message": "历史前置阻塞",
                    "attempts": 0,
                },
                "retryable": True,
            },
            ensure_ascii=False,
        ),
    )
    db.add(unit)
    db.commit()

    monkeypatch.setattr(
        extraction,
        "fact_extraction",
        lambda *_args: {
            "case_summary": "已形成事实",
            "parties": {"claimant": "【自然人_001】", "employer": "", "other_parties": []},
            "key_facts": [
                {
                    "category": "一般事实",
                    "content": "【自然人_001】提交材料",
                    "confidence": "高",
                    "source": "材料",
                }
            ],
            "timeline": [],
            "pending_facts": [],
            "fact_confidence": "高",
            "_llm": {"provider": "test", "execution_mode": "llm"},
        },
    )

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(main.app).post(f"/cases/{case.id}/work-units/{unit.id}/run")
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "待人工复核"
    db.refresh(unit)
    assert unit.status == "待人工复核"
    assert db.query(models.CaseFact).filter_by(case_id=case.id).count() == 1


def test_ai_case_creation_waits_for_redaction_without_calling_fact_model(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        extraction, "fact_extraction", lambda *_args: pytest.fail("脱敏确认前不应调用事实模型")
    )

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(main.app).post(
            "/ai-cases",
            data={
                "title": "等待脱敏的案件",
                "case_type": "劳动争议",
                "fact_text": "张三的手机号是13800138000。",
            },
        )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    case_id = response.json()["id"]
    unit = db.query(models.WorkUnit).filter_by(case_id=case_id, code="fact_extraction").one()
    payload = json.loads(unit.output_json)
    assert unit.status == "待处理"
    assert payload["waiting_for"] == "redaction_confirmation"
    assert (
        payload["input_snapshot"]["material_version"]
        == db.get(models.Case, case_id).material_version
    )
    assert (
        db.query(models.AIOutput).filter_by(case_id=case_id, output_type="fact_extraction").count()
        == 0
    )
    assert (
        db.query(models.WorkflowEvent)
        .filter_by(
            case_id=case_id,
            event_type="structured_ai_failed",
        )
        .count()
        == 0
    )


def test_quick_apply_rolls_back_review_statuses_when_confirmation_fails(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = create_redaction_record(db, case, document)
    target = next(item for item in record.items if item.requires_confirmation)
    target.replacement = "张**"
    db.commit()

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        response = client.post(f"/redactions/{record.id}/quick-apply")
    finally:
        main.app.dependency_overrides.clear()

    db.expire_all()
    persisted = db.get(models.RedactionRecord, record.id)
    assert response.status_code == 422
    assert persisted is not None
    assert persisted.status != "confirmed"
    assert unconfirmed_required_redaction_items(persisted)


def test_fact_extraction_receives_only_confirmed_redacted_text_and_records_lineage(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = "张三的手机号是13800138000，在北京星河科技有限公司工作。"
    case, document = add_case_and_document(db, source)
    record = confirm_all_detected_items(db, case, document)
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()
    captured: dict[str, str] = {}

    def fake_fact_extraction(_case: models.Case, material_text: str) -> dict:
        captured["material"] = material_text
        return {
            "case_summary": "已脱敏摘要",
            "parties": {"claimant": "自然人A", "employer": "公司A", "other_parties": []},
            "key_facts": [
                {
                    "category": "一般事实",
                    "content": "自然人A提交事实",
                    "confidence": "高",
                    "source": "材料",
                }
            ],
            "timeline": [],
            "pending_facts": [],
            "fact_confidence": "高",
            "_llm": {"provider": "test", "execution_mode": "llm"},
        }

    monkeypatch.setattr(extraction, "fact_extraction", fake_fact_extraction)
    extraction.run_ai_fact_extraction(db, case, unit)
    output = (
        db.query(models.AIOutput).filter_by(case_id=case.id, output_type="fact_extraction").one()
    )
    snapshot = json.loads(output.input_snapshot_json)

    assert "13800138000" not in captured["material"]
    assert "张三" not in captured["material"]
    assert "【手机号_001】" in captured["material"]
    assert "material" not in snapshot
    reference = snapshot["redaction_versions"][0]
    assert reference["case_id"] == case.id
    assert reference["document_id"] == document.id
    assert reference["redaction_id"] == record.id
    assert reference["redaction_version"] == record.version
    assert reference["source_checksum"] == record.source_checksum
    assert reference["source_material_version"] == case.material_version
    assert reference["confirmed_at"]


def test_failed_external_call_still_records_redaction_lineage(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = confirm_all_detected_items(db, case, document)
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()

    def fail_external_call(*_args):
        raise StructuredOutputError("模型响应失败", code="schema_validation_failed", attempts=2)

    monkeypatch.setattr(extraction, "fact_extraction", fail_external_call)
    result = extraction.run_ai_fact_extraction(db, case, unit)
    payload = json.loads(result.output_json)

    assert result.status == "失败"
    reference = payload["input_snapshot"]["redaction_versions"][0]
    assert reference["case_id"] == case.id
    assert reference["document_id"] == document.id
    assert reference["redaction_id"] == record.id
    assert reference["redaction_version"] == record.version
    assert reference["source_checksum"] == record.source_checksum
    assert reference["source_material_version"] == case.material_version
    assert "material" not in payload["input_snapshot"]


def test_failed_fact_run_returns_actionable_error_and_keeps_audit_state(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    confirm_all_detected_items(db, case, document)
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()

    def fail_external_call(*_args):
        raise StructuredOutputError(
            "DeepSeek 认证失败，请管理员检查服务端 API Key 和账户权限。",
            code="llm_authentication_failed",
            attempts=1,
            retryable=False,
        )

    monkeypatch.setattr(extraction, "fact_extraction", fail_external_call)

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        response = client.post(f"/cases/{case.id}/work-units/{unit.id}/run")
    finally:
        main.app.dependency_overrides.clear()

    db.refresh(unit)
    persisted = json.loads(unit.output_json)
    assert response.status_code == 502
    assert response.json()["detail"] == {
        "code": "llm_authentication_failed",
        "message": "DeepSeek 认证失败，请管理员检查服务端 API Key 和账户权限。",
        "retryable": False,
        "work_unit_id": unit.id,
        "work_unit": "事实提取",
    }
    assert unit.status == "失败"
    assert persisted["retryable"] is False
    assert persisted["error"]["attempts"] == 1


def test_running_work_unit_rejects_duplicate_model_call(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _document = add_case_and_document(db, "张三于2025年1月入职。")
    unit = models.WorkUnit(
        case_id=case.id,
        code="fact_extraction",
        title="事实提取",
        sequence=1,
        status="运行中",
    )
    db.add(unit)
    db.commit()

    monkeypatch.setattr(
        work_unit_runner, "execute_work_unit", lambda *_args: pytest.fail("不应重复执行模型任务")
    )

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(main.app).post(f"/cases/{case.id}/work-units/{unit.id}/run")
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "WORK_UNIT_ALREADY_RUNNING"
    db.refresh(unit)
    assert unit.status == "运行中"


def test_work_unit_running_state_is_visible_before_execution(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _document = add_case_and_document(db, "张三于2025年1月入职。")
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.commit()

    def execute(_db: Session, _case: models.Case, current: models.WorkUnit):
        assert current.status == "运行中"
        current.status = "待人工复核"
        return current

    monkeypatch.setattr(work_unit_runner, "execute_work_unit", execute)

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(main.app).post(f"/cases/{case.id}/work-units/{unit.id}/run")
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "待人工复核"


def test_cancelling_confirmed_redaction_invalidates_material_version(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = confirm_all_detected_items(db, case, document)
    before = case.material_version

    cancelled = redactions_api.cancel_redaction(record.id, db)
    db.refresh(case)

    assert cancelled["status"] == "cancelled"
    assert case.material_version == before + 1
    with pytest.raises(RedactionInputRequiredError):
        confirmed_redacted_material(db, case)


def test_confirmed_redaction_edit_invalidates_its_material_lineage(db: Session) -> None:
    case, document = add_case_and_document(db, "张三的手机号是13800138000。")
    record = confirm_all_detected_items(db, case, document)
    before = case.material_version
    item = next(item for item in record.items if item.entity_type == "手机号")

    updated = redactions_api.update_redaction_item(
        record.id,
        item.id,
        schemas.RedactionItemUpdate(replacement="【手机号_099】"),
        db,
    )
    db.refresh(case)

    assert updated["status"] == "draft"
    assert case.material_version == before + 1
    assert (
        db.query(models.WorkflowEvent)
        .filter_by(
            case_id=case.id,
            event_type="redaction_revision_created",
        )
        .count()
        == 1
    )
    assert updated["id"] != record.id
    assert updated["version"] == record.version + 1
    db.refresh(record)
    assert record.status == "confirmed"
    with pytest.raises(RedactionInputRequiredError):
        confirmed_redacted_material(db, case)


def test_changed_canonical_alias_is_reused_by_later_materials_in_same_case(db: Session) -> None:
    case, document = add_case_and_document(db, "张三提交材料。")
    record = confirm_all_detected_items(db, case, document)
    person = next(item for item in record.items if item.entity_type == "自然人姓名")
    redactions_api.update_redaction_item(
        record.id,
        person.id,
        schemas.RedactionItemUpdate(replacement="【原告_001】"),
        db,
    )
    document2 = models.Document(
        case_id=case.id,
        filename="第二份材料.txt",
        original_filename="第二份材料.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text="张三再次提交材料。",
        processing_status="ready",
    )
    db.add(document2)
    db.commit()
    next_record = create_redaction_record(db, case, document2)
    next_person = next(item for item in next_record.items if item.entity_type == "自然人姓名")
    assert next_person.canonical_entity_id == person.canonical_entity_id
    assert next_person.replacement == "【原告_001】"


def test_issue_prompt_redacts_reviewed_facts_and_blocks_new_high_risk_text(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = "张三的手机号是13800138000。"
    case, document = add_case_and_document(db, source)
    confirm_all_detected_items(db, case, document)
    fact = models.CaseFact(
        case_id=case.id,
        ai_fact="张三的手机号是13800138000。",
        status="已确认",
        material_version=case.material_version,
        fact_version=case.fact_version,
    )
    unit = models.WorkUnit(
        case_id=case.id, code="issue_identification", title="争点识别", sequence=2
    )
    db.add_all([fact, unit])
    db.commit()
    captured: dict[str, str] = {}

    def fake_issue_identification(_case: models.Case, facts: list[models.CaseFact]) -> dict:
        captured["fact"] = facts[0].ai_fact
        return {"issues": []}

    monkeypatch.setattr(identification, "issue_identification", fake_issue_identification)
    identification.run_ai_issue_identification(db, case, unit)

    assert "13800138000" not in captured["fact"]
    assert "【手机号_001】" in captured["fact"]

    fact.ai_fact = "新增联系电话为13900139000。"
    db.commit()
    blocked_unit = models.WorkUnit(
        case_id=case.id, code="issue_identification:retry", title="争点识别重试", sequence=3
    )
    db.add(blocked_unit)
    db.commit()
    result = identification.run_ai_issue_identification(db, case, blocked_unit)

    assert result.status == "失败"
    assert json.loads(result.output_json)["error"]["code"] == "REDACTION_INPUT_INVALID"


def test_case_facts_source_and_cancel_routes_preserve_original_text(db: Session) -> None:
    raw_facts = "张三的手机号是13800138000。"
    case = models.Case(title="旧案件", claimant="张三", employer="乙", raw_facts=raw_facts)
    db.add(case)
    db.commit()

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        materialized = client.post(f"/cases/{case.id}/redactions/case-facts-source")
        assert materialized.status_code == 200
        document_id = materialized.json()["id"]
        document = db.get(models.Document, document_id)
        assert document is not None
        record = create_redaction_record(db, case, document)
        for item in record.items:
            item.review_status = "已接受"
        db.commit()
        redactions_api.confirm_redaction(record.id, schemas.RedactionConfirm(), db)

        cancelled = client.post(f"/redactions/{record.id}/cancel")
    finally:
        main.app.dependency_overrides.clear()

    db.refresh(case)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert case.raw_facts == raw_facts


def test_legacy_case_raw_facts_can_be_materialized_without_overwriting_source(db: Session) -> None:
    raw_facts = "张三的手机号是13800138000。"
    case = models.Case(title="旧案件", claimant="张三", employer="乙", raw_facts=raw_facts)
    db.add(case)
    db.commit()

    document = redactions_api.materialize_case_facts_for_redaction(case.id, db)
    db.refresh(case)

    assert case.raw_facts == raw_facts
    assert document["storage_provider"] == "case_raw_facts"
    assert document["raw_text"] == raw_facts
    assert case.material_version == 1


def test_empty_extractable_text_requests_better_source(tmp_path) -> None:
    path = tmp_path / "scanned.txt"
    path.write_text("   \n", encoding="utf-8")

    with pytest.raises(ValueError, match="未提取到有效文本"):
        parse_document(path)
