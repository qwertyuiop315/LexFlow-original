from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from ... import models
from ..legal_research.service import LegalResearchService
from ..redaction_gateway import confirmed_redacted_material
from .errors import RETRIEVAL_INPUT_NOT_READY, CaseRetrievalError
from .privacy import guarded_payload
from .schemas import CaseRetrievalInput, CaseSearchRequest


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _current_research(db: Session, case: models.Case) -> models.LegalResearchRun:
    runs = (
        db.query(models.LegalResearchRun)
        .filter(
            models.LegalResearchRun.case_id == case.id,
            models.LegalResearchRun.status == "published",
            models.LegalResearchRun.published_version.isnot(None),
        )
        .order_by(models.LegalResearchRun.published_version.desc())
        .all()
    )
    for run in runs:
        if (
            run.material_version != case.material_version
            or run.fact_version != case.fact_version
            or run.issue_version != case.issue_version
        ):
            continue
        if not run.query_set_digest:
            continue
        if LegalResearchService(db).run_stale_reason(case, run):
            continue
        return run
    raise CaseRetrievalError(
        RETRIEVAL_INPUT_NOT_READY,
        "必须先存在当前有效的正式法律研究版本。",
        status_code=409,
    )


def build_case_retrieval_input(
    db: Session,
    case: models.Case,
    issue: models.CaseIssue,
    *,
    max_results: int = 10,
) -> CaseRetrievalInput:
    if case.workflow_mode != "ai_case":
        raise CaseRetrievalError(
            "CASE_RETRIEVAL_UNSUPPORTED_WORKFLOW_MODE", "类案检索仅用于 AI 案件。", status_code=409
        )
    if (
        issue.case_id != case.id
        or issue.issue_version != case.issue_version
        or issue.fact_version != case.fact_version
    ):
        raise CaseRetrievalError(
            RETRIEVAL_INPUT_NOT_READY, "争点不是案件当前正式版本。", status_code=409
        )
    if issue.status not in {"人工确认", "分析中", "已完成"}:
        raise CaseRetrievalError(RETRIEVAL_INPUT_NOT_READY, "争点尚未人工确认。", status_code=409)
    facts = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.material_version == case.material_version,
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.status == "已确认",
        )
        .order_by(models.CaseFact.id.asc())
        .all()
    )
    if not facts:
        raise CaseRetrievalError(
            RETRIEVAL_INPUT_NOT_READY, "案件没有当前正式事实。", status_code=409
        )
    material = confirmed_redacted_material(db, case)
    legal_run = _current_research(db, case)
    redaction_digest = canonical_hash(material.references)
    request = CaseSearchRequest(
        jurisdiction="CN_MAINLAND",
        case_type=case.case_type,
        cause_of_action=issue.title,
        abstract_facts=[fact.human_fact or fact.ai_fact for fact in facts],
        legal_relationships=[issue.analysis_hint or issue.description or issue.title],
        procedural_posture=case.stage,
        court_levels=["基层人民法院", "中级人民法院"],
        legal_anchor_citation_ids=[
            citation.id
            for citation in db.query(models.IssueLegalCitation)
            .join(models.LegalSearchQuery)
            .filter(
                models.IssueLegalCitation.case_id == case.id,
                models.LegalSearchQuery.run_id == legal_run.id,
                models.IssueLegalCitation.issue_id == issue.id,
                models.IssueLegalCitation.selection_status == "adopted",
            )
            .all()
        ],
        base_terms=[issue.title, case.case_type],
        confirmed_terms=[],
        max_results=max_results,
    )
    payload = guarded_payload(request)
    return CaseRetrievalInput(
        case_id=case.id,
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        redaction_digest=redaction_digest,
        redaction_references=material.references,
        legal_research_run_id=legal_run.id,
        legal_research_published_version=int(legal_run.published_version or 0),
        legal_research_digest=legal_run.query_set_digest,
        request=CaseSearchRequest.model_validate(payload),
    )
