from __future__ import annotations

import hashlib
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.clock import utc_now
from app.services.analyses import generation as analysis_generation
from app.services.legal_reasoning.errors import LegalReasoningRuntimeError
from app.services.legal_reasoning.review_service import LegalReasoningReviewService
from app.services.legal_reasoning.schemas import (
    ReasoningClaimReviewPatch,
    ReasoningIssueNodeReviewPatch,
)
from app.services.legal_reasoning.service import LegalReasoningService
from app.services.legal_research.service import analysis_research_is_stale
from app.services.work_units.provisioning import sync_analysis_units
from tests.fixtures.contract_reasoning_cases import FICTIONAL_CONTRACT_CASES, FictionalContractCase
from tests.legal_research_helpers import publish_research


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


def persist_fixture(db: Session, fixture: FictionalContractCase) -> models.Case:
    case = models.Case(
        title=fixture.title,
        claimant="虚构请求方",
        employer="虚构相对方",
        case_type=fixture.case_type,
        claims=fixture.claims,
        defenses=fixture.defenses,
        procedural_posture=fixture.procedural_posture,
        workflow_mode="ai_case",
        material_version=1,
        fact_version=1,
    )
    db.add(case)
    db.flush()
    material_text = "\n".join(fixture.facts)
    document = models.Document(
        case_id=case.id,
        filename=f"{fixture.key}.txt",
        original_filename=f"{fixture.key}.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text=material_text,
        processing_status="ready",
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case.id,
            document_id=document.id,
            source_checksum=hashlib.sha256(material_text.encode("utf-8")).hexdigest(),
            version=1,
            status="confirmed",
            redacted_text=material_text,
            analysis_mode="redacted",
            detection_mode="REGEX_ONLY",
            source_material_version=1,
            confirmed_at=utc_now(),
        )
    )
    db.add_all(
        models.CaseFact(
            case_id=case.id,
            ai_fact=fact,
            human_fact=fact,
            status="已确认",
            material_version=1,
            fact_version=1,
        )
        for fact in fixture.facts
    )
    db.commit()
    db.refresh(case)
    return case


@pytest.mark.parametrize("fixture", FICTIONAL_CONTRACT_CASES, ids=lambda item: item.key)
def test_three_fictional_contract_cases_complete_runtime_chain(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    fixture: FictionalContractCase,
) -> None:
    case = persist_fixture(db, fixture)
    assert db.query(models.CaseFact).filter_by(case_id=case.id, status="已确认").count() == len(
        fixture.facts
    )

    if fixture.case_type == "建设工程施工合同纠纷":
        with pytest.raises(LegalReasoningRuntimeError) as error:
            LegalReasoningService(db).generate_reasoning_snapshot(case.id)
        assert error.value.code == "ClaimFilterError"
        assert db.query(models.LegalReasoningSnapshot).filter_by(case_id=case.id).count() == 0
        return

    snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case.id)
    review = LegalReasoningReviewService(db)
    claim = review.get_claims(case.id, snapshot.id)[0]
    review.revise_claim(
        case.id,
        snapshot.id,
        claim["id"],
        ReasoningClaimReviewPatch(requested_relief=fixture.claims),
        reason="虚构案件验收：确认请求内容",
    )
    for node in review.get_issue_nodes(case.id, snapshot.id):
        importance = "critical" if node["effective"]["node_type"] == "claim" else "minor"
        review.revise_issue_node(
            case.id,
            snapshot.id,
            node["id"],
            ReasoningIssueNodeReviewPatch(importance=importance),
            reason="虚构案件验收：确认投影层级",
        )
    adoption = review.adopt_snapshot(case.id, snapshot.id, reason="虚构案件验收：采用法律推理")
    db.expire_all()
    case = db.get(models.Case, case.id)
    issue = (
        db.query(models.CaseIssue)
        .filter_by(case_id=case.id, issue_version=case.issue_version)
        .one()
    )
    assert adoption["status"] == "adopted"
    assert case.issue_version == 1

    research_run, _, citation = publish_research(
        db, case, operation_prefix=f"fixture:{fixture.key}"
    )
    assert research_run.status == "published"
    assert citation.selection_status == "adopted"

    captured: dict = {}

    def fake_legal_analysis(*args):
        captured["reasoning_context"] = args[6]
        return {
            "core_conclusion": "虚构案件链路验证结论",
            "risk_level": "中",
            "main_reasons": ["已采用请求权与要件上下文"],
            "legal_directions": ["仅使用 adopted citation"],
            "counter_arguments": [fixture.defenses],
            "uncertainties": ["仍需律师核验损失范围"],
            "evidence_needs": ["补充履行和损失凭证"],
            "next_actions": ["完成人工复核"],
            "confidence": "中",
        }

    monkeypatch.setattr(analysis_generation, "legal_analysis", fake_legal_analysis)
    unit = sync_analysis_units(db, case)[0]
    analysis_generation.run_ai_legal_analysis(db, case, unit)
    db.commit()
    output = db.get(models.AIOutput, unit.ai_output_id)
    lineage = json.loads(output.input_snapshot_json)

    assert output.output_type == "legal_analysis"
    assert lineage["legal_reasoning_snapshot_id"] == snapshot.id
    assert lineage["legal_research_run_id"] == research_run.id
    assert captured["reasoning_context"]["claim"]["requested_relief"] == fixture.claims
    assert analysis_research_is_stale(db, output, case) is False
    assert issue.source == "legal_reasoning"
