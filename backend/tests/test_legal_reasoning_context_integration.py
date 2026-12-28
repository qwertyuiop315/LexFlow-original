from __future__ import annotations

import hashlib
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.api import analyses as analyses_api
from app.clock import utc_now
from app.services.analyses import generation as analysis_generation
from app.services.legal_reasoning.context_builder import (
    LegalReasoningContextBuilder,
    analysis_reasoning_is_stale,
)
from app.services.legal_reasoning.errors import REASONING_CONTEXT_STALE, LegalReasoningRuntimeError
from app.services.legal_reasoning.review_service import LegalReasoningReviewService
from app.services.legal_reasoning.schemas import (
    ReasoningClaimReviewPatch,
    ReasoningElementReviewPatch,
    ReasoningIssueNodeReviewPatch,
)
from app.services.legal_reasoning.service import LegalReasoningService
from app.services.legal_research.service import LegalResearchService
from app.services.reports.generation import generate_legal_report
from app.services.versioning import publish_analysis_version, publish_report_version
from app.services.work_units.provisioning import sync_analysis_units
from app.services.workflow.stale import analysis_is_stale, current_analysis_lineage, report_is_stale
from tests.legal_research_helpers import publish_research
from tests.test_legal_reasoning_service import add_ready_case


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


def add_confirmed_redaction(db: Session, case: models.Case) -> None:
    safe_text = "卖方延期交付，买方主张替代采购差价。"
    document = models.Document(
        case_id=case.id,
        filename="虚构合同事实.txt",
        original_filename="虚构合同事实.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text=safe_text,
        processing_status="ready",
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case.id,
            document_id=document.id,
            source_checksum=hashlib.sha256(safe_text.encode("utf-8")).hexdigest(),
            version=1,
            status="confirmed",
            redacted_text=safe_text,
            analysis_mode="redacted",
            detection_mode="REGEX_ONLY",
            source_material_version=case.material_version,
            confirmed_at=utc_now(),
        )
    )
    db.commit()


def adopt_single_issue_reasoning(
    db: Session,
) -> tuple[models.Case, models.LegalReasoningSnapshot, models.CaseIssue]:
    case_id = add_ready_case(db)
    case = db.get(models.Case, case_id)
    add_confirmed_redaction(db, case)
    snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case_id)
    review = LegalReasoningReviewService(db)
    workspace = review.get_workspace(case_id, snapshot.id)
    claim = workspace["claims"][0]
    breach_element = next(
        item for item in workspace["elements"] if item["effective"]["element_key"] == "breach"
    )
    foreseeability = next(
        item
        for item in workspace["elements"]
        if item["effective"]["element_key"] == "foreseeability"
    )
    review.revise_claim(
        case_id,
        snapshot.id,
        claim["id"],
        ReasoningClaimReviewPatch(
            requested_relief="律师确认：请求赔偿替代采购差价",
            contract_relationship="买卖合同",
        ),
        reason="律师确认请求权基础",
    )
    review.revise_element(
        case_id,
        snapshot.id,
        breach_element["id"],
        ReasoningElementReviewPatch(
            fact_status="supported",
            assessment="satisfied",
            burden_party="原告",
            reasoning="律师确认延期交付事实支持违约行为要件。",
            research_question="延期交付构成违约责任的规范基础是什么？",
        ),
        reason="律师审查违约要件",
    )
    review.revise_element(
        case_id,
        snapshot.id,
        foreseeability["id"],
        ReasoningElementReviewPatch(review_status="rejected"),
        reason="当前阶段不采用可预见性判断",
    )
    nodes = review.get_issue_nodes(case_id, snapshot.id)
    root = next(item for item in nodes if item["effective"]["node_type"] == "claim")
    for node in nodes:
        if node["id"] == root["id"]:
            review.revise_issue_node(
                case_id,
                snapshot.id,
                node["id"],
                ReasoningIssueNodeReviewPatch(
                    title="被告是否应承担违约损害赔偿责任", importance="critical"
                ),
                reason="律师确认核心争点",
            )
        else:
            review.revise_issue_node(
                case_id,
                snapshot.id,
                node["id"],
                ReasoningIssueNodeReviewPatch(importance="minor"),
                reason="构成要件保留在矩阵中，不单独投影争点",
            )
    review.adopt_snapshot(case_id, snapshot.id, reason="律师采用合同违约请求权分析")
    db.expire_all()
    case = db.get(models.Case, case_id)
    adopted = db.get(models.LegalReasoningSnapshot, snapshot.id)
    issue = (
        db.query(models.CaseIssue)
        .filter_by(case_id=case_id, issue_version=case.issue_version)
        .one()
    )
    return case, adopted, issue


def fake_analysis_result() -> dict:
    return {
        "core_conclusion": "基于已采用推理上下文形成测试结论",
        "risk_level": "中",
        "main_reasons": ["请求权与要件矩阵已审阅"],
        "legal_directions": ["仅使用已采用法律来源"],
        "counter_arguments": ["被告否认损失"],
        "uncertainties": ["损失金额仍需核验"],
        "evidence_needs": ["替代采购凭证"],
        "next_actions": ["核验损失计算"],
        "confidence": "中",
    }


def generate_reasoning_analysis(
    db: Session,
    case: models.Case,
    issue: models.CaseIssue,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[models.AIOutput, dict]:
    publish_research(db, case, operation_prefix=f"reasoning-context:{case.issue_version}")
    unit = sync_analysis_units(db, case)[0]
    captured: dict = {}

    def fake_legal_analysis(*args):
        captured["reasoning_context"] = args[6]
        return fake_analysis_result()

    monkeypatch.setattr(analysis_generation, "legal_analysis", fake_legal_analysis)
    analysis_generation.run_ai_legal_analysis(db, case, unit)
    db.commit()
    output = db.get(models.AIOutput, unit.ai_output_id)
    return output, captured


def test_adopted_context_uses_human_revision_and_excludes_rejected_reasoning(db: Session) -> None:
    case, snapshot, issue = adopt_single_issue_reasoning(db)

    context = LegalReasoningContextBuilder(db).build_for_issue(case, issue.id)

    assert context.snapshot_id == snapshot.id
    assert context.claim.requested_relief == "律师确认：请求赔偿替代采购差价"
    assert context.claim.contract_relationship == "买卖合同"
    assert context.claim.human_revision is not None
    breach = next(item for item in context.elements if item.element_key == "breach")
    assert breach.assessment == "satisfied"
    assert breach.reasoning == "律师确认延期交付事实支持违约行为要件。"
    assert breach.human_revision is not None
    assert "foreseeability" not in {item.element_key for item in context.elements}
    assert [item.projected_case_issue_id for item in context.adopted_issue_nodes] == [issue.id]
    assert len(context.context_digest) == 64


def test_legal_research_query_uses_claim_elements_defense_and_burden(db: Session) -> None:
    case, _, issue = adopt_single_issue_reasoning(db)

    run = LegalResearchService(db).generate_queries(
        case,
        effective_at=None,
        reason="验证 reasoning 法律研究上下文",
        operation_id="reasoning-research:generate",
    )
    service = LegalResearchService(db)
    queries = service._latest_queries_by_issue(run.id)[issue.id]
    serialized_queries = [service.serialize_query(query) for query in queries]
    base_terms = [term for query in serialized_queries for term in query["base_terms"]]
    legal_relationships = [
        value for query in serialized_queries for value in query["legal_relationships"]
    ]

    assert len(queries) >= 2
    assert "BREACH_DAMAGES" in base_terms
    assert any("合同" in value or "违约" in value for value in base_terms)
    assert any("对方主张未发生实际损失" in value for value in base_terms)
    assert "买卖合同" in legal_relationships
    assert run.input_hash


def test_analysis_receives_adopted_human_context_and_binds_lineage(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, snapshot, issue = adopt_single_issue_reasoning(db)

    output, captured = generate_reasoning_analysis(db, case, issue, monkeypatch)
    reasoning = captured["reasoning_context"]
    lineage = json.loads(output.input_snapshot_json)

    assert reasoning["claim"]["requested_relief"] == "律师确认：请求赔偿替代采购差价"
    assert (
        next(item for item in reasoning["elements"] if item["element_key"] == "breach")["reasoning"]
        == "律师确认延期交付事实支持违约行为要件。"
    )
    assert "foreseeability" not in {item["element_key"] for item in reasoning["elements"]}
    assert lineage["issue_id"] == issue.id
    assert lineage["legal_reasoning_snapshot_id"] == snapshot.id
    assert lineage["legal_reasoning_adopted_version"] == snapshot.adopted_version
    assert lineage["legal_reasoning_context_digest"]
    assert lineage["legal_reasoning_projection_digest"] == snapshot.projection_digest
    assert analysis_reasoning_is_stale(db, output, case) is False


def test_fact_change_stales_reasoning_and_blocks_analysis_context(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _, issue = adopt_single_issue_reasoning(db)
    output, _ = generate_reasoning_analysis(db, case, issue, monkeypatch)
    case.fact_version += 1
    db.flush()

    assert analysis_reasoning_is_stale(db, output, case) is True
    assert analysis_is_stale(output, case, db) is True
    with pytest.raises(LegalReasoningRuntimeError) as error:
        LegalReasoningContextBuilder(db).build_for_issue(case, issue.id)
    assert error.value.code == REASONING_CONTEXT_STALE
    unit = db.get(models.WorkUnit, output.work_unit_id)
    with pytest.raises(HTTPException) as blocked:
        analysis_generation.run_ai_legal_analysis(db, case, unit)
    assert blocked.value.status_code == 409
    assert blocked.value.detail["code"] == REASONING_CONTEXT_STALE


def test_new_claim_reasoning_adoption_stales_research_analysis_and_report(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _, issue = adopt_single_issue_reasoning(db)
    output, _ = generate_reasoning_analysis(db, case, issue, monkeypatch)
    output.review_status = "已接受"
    publish_analysis_version(
        db,
        case.id,
        analysis_ids=[output.id],
        reason="发布测试分析",
        source="reasoning_context_test",
    )
    db.commit()
    report = generate_legal_report(db, case)
    db.commit()
    analyses_api.review_ai_output(
        report.id,
        schemas.AIReview(action="接受", reason="律师确认测试报告"),
        db,
    )
    publish_report_version(
        db,
        case.id,
        report_id=report.id,
        reason="发布测试报告",
        source="reasoning_context_test",
    )
    db.commit()
    old_run = LegalResearchService(db).get_current_published_run(case, required=True)

    case.claims = "律师修改后的请求：赔偿差价并承担附随损失"
    db.commit()
    new_snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case.id)
    review = LegalReasoningReviewService(db)
    new_claim = review.get_claims(case.id, new_snapshot.id)[0]
    review.revise_claim(
        case.id,
        new_snapshot.id,
        new_claim["id"],
        ReasoningClaimReviewPatch(requested_relief="赔偿差价并承担附随损失"),
        reason="律师修改请求",
    )
    for node in review.get_issue_nodes(case.id, new_snapshot.id):
        patch = (
            ReasoningIssueNodeReviewPatch(importance="critical")
            if node["effective"]["node_type"] == "claim"
            else ReasoningIssueNodeReviewPatch(importance="minor")
        )
        review.revise_issue_node(case.id, new_snapshot.id, node["id"], patch, reason="设置投影层级")
    review.adopt_snapshot(case.id, new_snapshot.id, reason="采用修改后的请求权分析")
    db.expire_all()
    case = db.get(models.Case, case.id)

    assert LegalResearchService(db).run_stale_reason(case, old_run) == "issue_version_changed"
    assert analysis_is_stale(output, case, db) is True
    valid_ids, analysis_digest = current_analysis_lineage(db, case)
    assert valid_ids == set()
    assert report_is_stale(report, case, valid_ids, analysis_digest) is True
