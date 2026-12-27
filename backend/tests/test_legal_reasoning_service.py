from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_reasoning.errors import (
    INPUT_NOT_READY,
    UNSUPPORTED_CASE_CLASSIFICATION,
    LegalReasoningRuntimeError,
)
from app.services.legal_reasoning.hashing import calculate_input_hash
from app.services.legal_reasoning.input_boundary import assemble_reasoning_input
from app.services.legal_reasoning.providers.fake_reasoning import FakeReasoningProvider
from app.services.legal_reasoning.router import classify_case_type, get_framework
from app.services.legal_reasoning.schemas import ReasoningInputContext
from app.services.legal_reasoning.service import AI_OUTPUT_TYPE, LegalReasoningService


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def add_ready_case(db: Session, *, case_type: str = "买卖合同纠纷") -> int:
    case = models.Case(
        title="完全虚构合同案件",
        claimant="不应进入引擎的当事人甲",
        employer="不应进入引擎的当事人乙",
        raw_facts="RAW_FACTS_SENTINEL 不得进入 Reasoning Engine",
        case_type=case_type,
        claims="要求赔偿延期交付造成的损失",
        defenses="对方主张未发生实际损失",
        procedural_posture="一审审理中",
        workflow_mode="ai_case",
        material_version=2,
        material_digest="c" * 64,
        fact_version=3,
    )
    db.add(case)
    db.flush()
    db.add_all(
        [
            models.CaseFact(
                case_id=case.id,
                ai_fact="卖方未在约定日期交付货物。",
                human_fact="卖方于约定日期后仍未交付货物。",
                status="已确认",
                material_version=2,
                fact_version=3,
            ),
            models.CaseFact(
                case_id=case.id,
                ai_fact="买方主张发生替代采购差价。",
                human_fact="买方提交了替代采购差价的事实主张。",
                status="已确认",
                material_version=2,
                fact_version=3,
            ),
        ]
    )
    db.commit()
    return case.id


def test_input_boundary_contains_only_allowed_case_and_confirmed_fact_fields(db: Session) -> None:
    case_id = add_ready_case(db)
    case = db.get(models.Case, case_id)

    context = assemble_reasoning_input(db, case)
    payload = context.model_dump(mode="json")
    encoded = json.dumps(payload, ensure_ascii=False)

    assert set(payload) == {
        "case_id",
        "case_type",
        "claims",
        "defenses",
        "procedural_posture",
        "facts",
        "fact_version",
        "redaction_digest",
    }
    assert [fact["id"] for fact in payload["facts"]] == sorted(
        fact["id"] for fact in payload["facts"]
    )
    assert "RAW_FACTS_SENTINEL" not in encoded
    assert "不应进入引擎的当事人甲" not in encoded
    assert "raw_facts" not in encoded
    assert "raw_text" not in encoded
    with pytest.raises(ValidationError):
        ReasoningInputContext.model_validate({**payload, "raw_facts": "forbidden"})


def test_pending_or_stale_facts_are_blocked(db: Session) -> None:
    case_id = add_ready_case(db)
    case = db.get(models.Case, case_id)
    fact = db.query(models.CaseFact).filter_by(case_id=case_id).first()
    fact.status = "待确认"

    with pytest.raises(LegalReasoningRuntimeError) as error:
        assemble_reasoning_input(db, case)

    assert error.value.code == INPUT_NOT_READY

    fact.status = "已确认"
    fact.material_version = 1
    with pytest.raises(LegalReasoningRuntimeError) as error:
        assemble_reasoning_input(db, case)
    assert error.value.code == INPUT_NOT_READY


def test_redaction_digest_uses_confirmed_metadata_without_material_text(db: Session) -> None:
    case_id = add_ready_case(db)
    document = models.Document(
        case_id=case_id,
        filename="fictional.txt",
        file_type="txt",
        raw_text="DOCUMENT_RAW_TEXT_SENTINEL",
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case_id,
            document_id=document.id,
            source_checksum="e" * 64,
            version=1,
            status="confirmed",
            redacted_text="已确认脱敏文本",
            analysis_mode="redacted",
            source_material_version=2,
        )
    )
    db.commit()

    context = assemble_reasoning_input(db, db.get(models.Case, case_id))
    encoded = json.dumps(context.model_dump(mode="json"), ensure_ascii=False)

    assert context.redaction_digest is not None
    assert len(context.redaction_digest) == 64
    assert "DOCUMENT_RAW_TEXT_SENTINEL" not in encoded
    assert "已确认脱敏文本" not in encoded


def test_framework_router_is_server_owned_and_rejects_non_contract_cases() -> None:
    assert classify_case_type("建设工程施工合同纠纷") == "contract"
    framework = get_framework("contract")
    assert framework.definition.code == "contract.breach_liability.v1"

    with pytest.raises(LegalReasoningRuntimeError) as error:
        classify_case_type("侵权责任纠纷")
    assert error.value.code == UNSUPPORTED_CASE_CLASSIFICATION

    with pytest.raises(LegalReasoningRuntimeError):
        get_framework("tort")


def test_input_hash_is_deterministic_and_binds_fact_content(db: Session) -> None:
    case_id = add_ready_case(db)
    context = assemble_reasoning_input(db, db.get(models.Case, case_id))
    framework = get_framework("contract").definition
    first = calculate_input_hash(context, framework)
    second = calculate_input_hash(context, framework)
    reversed_context = context.model_copy(update={"facts": list(reversed(context.facts))})

    assert first == second
    assert first == calculate_input_hash(reversed_context, framework)
    changed_fact = context.facts[0].model_copy(update={"content_hash": "d" * 64})
    changed_context = context.model_copy(update={"facts": [changed_fact, *context.facts[1:]]})
    assert first != calculate_input_hash(changed_context, framework)


def test_generate_snapshot_persists_full_reviewable_runtime_result(db: Session) -> None:
    case_id = add_ready_case(db)

    snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case_id)

    assert snapshot.status == "awaiting_review"
    assert snapshot.phase == "awaiting_review"
    assert snapshot.generation_version == 1
    assert snapshot.adopted_version is None
    assert snapshot.framework_code == "contract.breach_liability.v1"
    assert snapshot.source_issue_version == 0
    assert snapshot.work_unit_id is None
    assert snapshot.ai_output.output_type == AI_OUTPUT_TYPE
    assert snapshot.ai_output.review_status == "待复核"
    assert snapshot.ai_output.fact_version == 3
    assert snapshot.ai_output.issue_version == 0
    assert snapshot.input_hash and snapshot.output_digest and snapshot.intake_digest
    assert snapshot.ai_output_id is not None
    assert db.query(models.ReasoningClaim).filter_by(snapshot_id=snapshot.id).count() == 1
    assert db.query(models.ReasoningElement).filter_by(snapshot_id=snapshot.id).count() == 6
    assert db.query(models.ReasoningFactLink).filter_by(snapshot_id=snapshot.id).count() == 2
    assert db.query(models.ReasoningIssueNode).filter_by(snapshot_id=snapshot.id).count() == 7
    assert db.query(models.CaseIssue).filter_by(case_id=case_id).count() == 0
    input_snapshot = json.loads(snapshot.ai_output.input_snapshot_json)
    assert all("content" not in fact for fact in input_snapshot["facts"])
    serialized_output = snapshot.ai_output.content + snapshot.ai_output.input_snapshot_json
    assert "RAW_FACTS_SENTINEL" not in serialized_output
    assert "不应进入引擎的当事人甲" not in serialized_output


def test_repeat_generation_increments_version_and_supersedes_pending_snapshot(db: Session) -> None:
    case_id = add_ready_case(db)
    service = LegalReasoningService(db)

    first = service.generate_reasoning_snapshot(case_id)
    first_id = first.id
    first_input_hash = first.input_hash
    first_output_digest = first.output_digest
    second = service.generate_reasoning_snapshot(case_id)
    db.expire_all()
    superseded = db.get(models.LegalReasoningSnapshot, first_id)

    assert second.generation_version == 2
    assert second.status == "awaiting_review"
    assert second.input_hash == first_input_hash
    assert second.output_digest == first_output_digest
    assert superseded.status == "superseded"
    assert superseded.phase == "stale"
    assert superseded.stale_reason == "new_generation_created"
    assert superseded.ai_output.review_status == "已失效"


def test_persistence_failure_rolls_back_ai_output_and_snapshot(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = add_ready_case(db)
    service = LegalReasoningService(db, provider=FakeReasoningProvider())

    def fail_after_parent_records(*_args, **_kwargs):
        raise RuntimeError("forced persistence failure")

    monkeypatch.setattr(service, "_persist_candidate", fail_after_parent_records)
    with pytest.raises(RuntimeError, match="forced persistence failure"):
        service.generate_reasoning_snapshot(case_id)

    assert db.query(models.LegalReasoningSnapshot).filter_by(case_id=case_id).count() == 0
    assert (
        db.query(models.AIOutput).filter_by(case_id=case_id, output_type=AI_OUTPUT_TYPE).count()
        == 0
    )
