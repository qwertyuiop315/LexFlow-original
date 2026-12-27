from __future__ import annotations

import hashlib
from datetime import date

from sqlalchemy.orm import Session

from app import models
from app.clock import utc_now
from app.services.legal_research.errors import MCP_TIMEOUT, LegalResearchError
from app.services.legal_research.providers.fake import FakeLegalResearchProvider
from app.services.legal_research.service import LegalResearchService, research_digest
from app.utils import from_json, to_json


class FlakyLegalProvider(FakeLegalResearchProvider):
    """第几次检索超时由 timeouts 指定，其余照常返回。"""

    def __init__(self, timeouts: set[int]) -> None:
        super().__init__()
        self.timeouts = timeouts

    def search_laws(self, request):
        records = super().search_laws(request)
        if len(self.requests) in self.timeouts:
            raise LegalResearchError(
                MCP_TIMEOUT, "法律数据服务响应超时。", status_code=504, retryable=True
            )
        return records


def confirm_support_plans(
    service: LegalResearchService,
    case: models.Case,
    run: models.LegalResearchRun,
    *,
    operation_prefix: str,
) -> None:
    for plan in sorted(run.support_plans, key=lambda item: item.id):
        if plan.review_status == "pending":
            service.review_support_plan(
                case,
                plan.id,
                support_requirement=None,
                reason=None,
                slots=None,
                review_reason="测试确认法律支撑计划",
                reviewer="测试律师",
                operation_id=f"{operation_prefix}:plan:{plan.id}",
            )


def add_research_case(
    db: Session,
    *,
    title: str = "虚构法律研究案件",
    text: str = "【自然人_001】与【企业_001】于2025年3月12日签订建设工程施工合同，争议金额为500万元。",
) -> tuple[models.Case, models.CaseIssue]:
    case = models.Case(
        title=title,
        claimant="虚构原告",
        employer="虚构被告",
        raw_facts=text,
        case_type="建设工程合同纠纷",
        workflow_mode="ai_case",
        material_version=1,
        fact_version=1,
        issue_version=1,
    )
    db.add(case)
    db.flush()
    document = models.Document(
        case_id=case.id,
        filename="虚构事实.txt",
        original_filename="虚构事实.txt",
        file_type="txt",
        mime_type="text/plain",
        storage_provider="inline_text",
        raw_text=text,
        processing_status="ready",
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case.id,
            document_id=document.id,
            source_checksum=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            version=1,
            status="confirmed",
            redacted_text=text,
            analysis_mode="redacted",
            detection_mode="REGEX_ONLY",
            source_material_version=case.material_version,
            confirmed_at=utc_now(),
        )
    )
    fact = models.CaseFact(
        case_id=case.id,
        ai_fact=text,
        human_fact=text,
        status="已确认",
        material_version=case.material_version,
        fact_version=case.fact_version,
    )
    db.add(fact)
    db.flush()
    issue = models.CaseIssue(
        case_id=case.id,
        title="建设工程价款请求是否成立",
        description="判断合同关系和付款义务。",
        status="人工确认",
        related_fact_ids=f"[{fact.id}]",
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add(issue)
    db.commit()
    db.refresh(case)
    db.refresh(issue)
    return case, issue


def publish_research(
    db: Session,
    case: models.Case,
    *,
    operation_prefix: str = "research",
) -> tuple[models.LegalResearchRun, models.LegalSearchQuery, models.IssueLegalCitation]:
    service = LegalResearchService(db)
    run = service.generate_queries(
        case,
        effective_at=date(2025, 3, 12),
        reason="生成虚构案件检索条件",
        operation_id=f"{operation_prefix}:generate",
    )
    db.flush()
    confirm_support_plans(service, case, run, operation_prefix=operation_prefix)
    queries = list(service._latest_queries(run.id).values())
    assert queries
    first_query = queries[0]
    first_adopted = None
    for query in queries:
        service.confirm_query(
            case,
            query.id,
            reason="确认检索条件",
            operation_id=f"{operation_prefix}:confirm:{query.id}",
        )
        service.run_query(case, query.id, operation_id=f"{operation_prefix}:run:{query.id}")
        db.flush()
        adopted_for_query = None
        for citation in query.citations:
            if citation.source.validation_status == "VALID" and adopted_for_query is None:
                adopted_for_query = service.select_citation(
                    case,
                    citation.id,
                    selection_status="adopted",
                    reason="采用虚构有效来源",
                    selected_excerpt=None,
                    acknowledge_warning=False,
                    operation_id=f"{operation_prefix}:adopt:{citation.id}",
                )
            elif citation.source.validation_status == "INVALID":
                service.select_citation(
                    case,
                    citation.id,
                    selection_status="rejected",
                    reason="拒绝无效虚构来源",
                    selected_excerpt=None,
                    acknowledge_warning=False,
                    operation_id=f"{operation_prefix}:reject:{citation.id}",
                )
        assert adopted_for_query is not None
        if first_adopted is None:
            first_adopted = adopted_for_query
    assert first_adopted is not None
    published, replayed = service.publish_run(
        case,
        run.id,
        reason="发布虚构法律研究",
        operation_id=f"{operation_prefix}:publish",
    )
    assert replayed is False
    db.commit()
    return published, first_query, first_adopted


def add_published_research(
    db: Session,
    case: models.Case,
    issue: models.CaseIssue | None = None,
) -> tuple[models.LegalResearchRun, models.IssueLegalCitation]:
    if issue is None:
        issue = (
            db.query(models.CaseIssue)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.issue_version == case.issue_version,
            )
            .order_by(models.CaseIssue.id)
            .first()
        )
    assert issue is not None
    unit = db.query(models.WorkUnit).filter_by(case_id=case.id, code="legal_research").first()
    if unit is None:
        unit = models.WorkUnit(
            case_id=case.id,
            code="legal_research",
            title="法律研究",
            sequence=3,
            status="已完成",
            version=1,
        )
        db.add(unit)
        db.flush()
    generation_version = db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() + 1
    run = models.LegalResearchRun(
        case_id=case.id,
        work_unit_id=unit.id,
        generation_version=generation_version,
        published_version=generation_version,
        status="published",
        phase="completed",
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_hash=f"{generation_version:064x}",
        published_at=utc_now(),
    )
    db.add(run)
    db.flush()
    query = models.LegalSearchQuery(
        run_id=run.id,
        case_id=case.id,
        issue_id=issue.id,
        issue_key=str(issue.id),
        issue_title_snapshot=issue.title,
        issue_version=case.issue_version,
        revision=1,
        jurisdiction="CN_MAINLAND",
        case_type=case.case_type,
        abstract_facts_json='["虚构已确认事实"]',
        key_dates_json="[]",
        necessary_amounts_json="[]",
        legal_relationships_json='["虚构合同关系"]',
        base_terms_json='["虚构检索词"]',
        llm_suggested_terms_json="[]",
        confirmed_terms_json="[]",
        document_types_json='["LAW"]',
        query_hash=f"{generation_version + 100:064x}",
        status="executed",
        phase="completed",
        confirmed_at=utc_now(),
        executed_at=utc_now(),
    )
    db.add(query)
    source = models.LegalSourceRecord(
        case_id=case.id,
        provider="FAKE_MCP",
        provider_record_id=f"fixture-source-{case.id}-{generation_version}",
        title="虚构测试规则",
        document_type="LAW",
        issuing_authority="虚构机构",
        jurisdiction="CN_MAINLAND",
        article_number="第一条",
        article_text="本虚构条文仅用于测试研究谱系。",
        status="effective",
        version_label="虚构测试版",
        source_identity_hash=f"{generation_version + 200:064x}",
        content_hash=f"{generation_version + 300:064x}",
        validation_status="VALID",
        validation_messages_json="[]",
        validated_at=utc_now(),
    )
    db.add(source)
    db.flush()
    citation = models.IssueLegalCitation(
        case_id=case.id,
        query_id=query.id,
        issue_id=issue.id,
        source_record_id=source.id,
        selection_status="adopted",
        decision_reason="测试夹具采用",
        citation_label="虚构测试规则 第一条",
        source_content_hash_snapshot=source.content_hash,
        validation_status_snapshot="VALID",
    )
    db.add(citation)
    db.flush()
    run.query_set_digest = research_digest(run, [query], [citation])
    db.commit()
    return run, citation


def bind_analysis_to_current_research(db: Session, output: models.AIOutput) -> None:
    run = (
        db.query(models.LegalResearchRun)
        .filter_by(
            case_id=output.case_id,
            status="published",
        )
        .order_by(models.LegalResearchRun.published_version.desc())
        .first()
    )
    assert run is not None
    citation = (
        db.query(models.IssueLegalCitation)
        .join(models.LegalSearchQuery)
        .filter(
            models.IssueLegalCitation.case_id == output.case_id,
            models.LegalSearchQuery.run_id == run.id,
            models.IssueLegalCitation.selection_status == "adopted",
        )
        .first()
    )
    assert citation is not None
    snapshot = from_json(output.input_snapshot_json, {})
    snapshot.update(
        {
            "legal_research_run_id": run.id,
            "legal_research_published_version": run.published_version,
            "legal_research_digest": run.query_set_digest,
            "query_ids": [citation.query_id],
            "citation_ids": [citation.id],
            "source_record_ids": [citation.source_record_id],
            "source_content_hashes": {str(citation.source_record_id): citation.source.content_hash},
            "validation_statuses": {
                str(citation.source_record_id): citation.source.validation_status
            },
        }
    )
    output.input_snapshot_json = to_json(snapshot)
    db.flush()
