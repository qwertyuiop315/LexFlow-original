"""法律研究接口：生成与确认检索式、执行检索、取舍法律依据、发布研究版本。"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services.case_retrieval import CaseRetrievalService
from ..services.case_retrieval.errors import CaseRetrievalError
from ..services.legal_research import LegalResearchError, LegalResearchService
from ..services.lookup import require_case
from .deps import IdempotencyKey, legal_research_http_error

logger = logging.getLogger(__name__)
router = APIRouter()


def _require_operation(operation_id: str, idempotency_key: str | None) -> str:
    """法律研究接口的报错统一带 code 字段，所以不复用 deps.require_operation。"""
    normalized = operation_id.strip()
    if not normalized:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "LEGAL_RESEARCH_OPERATION_ID_REQUIRED",
                "message": "operation_id 不能为空",
            },
        )
    if idempotency_key is not None and idempotency_key.strip() != normalized:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_RESEARCH_IDEMPOTENCY_CONFLICT",
                "message": "Idempotency-Key 与 operation_id 不一致",
            },
        )
    return normalized


@contextmanager
def _research_errors(db: Session, *, keep_failure: bool = False) -> Iterator[None]:
    """把研究错误换成对应状态码；keep_failure 时保留已写入的失败状态，供界面展示和重试。"""
    try:
        yield
    except LegalResearchError as error:
        if keep_failure:
            db.commit()
        else:
            db.rollback()
        raise legal_research_http_error(error) from error


def _publish_result(
    case: models.Case, run: models.LegalResearchRun, replayed: bool
) -> schemas.LegalResearchPublishOut:
    return schemas.LegalResearchPublishOut(
        case_id=case.id,
        run_id=run.id,
        published_version=run.published_version or 0,
        research_digest=run.query_set_digest or "",
        replayed=replayed,
    )


@router.post(
    "/cases/{case_id}/legal-research/generate-queries", response_model=schemas.LegalResearchRunOut
)
def generate_legal_research_queries(
    case_id: int,
    payload: schemas.LegalResearchGenerateRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run = service.generate_queries(
            case,
            effective_at=payload.effective_at,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_run(run)


@router.post(
    "/cases/{case_id}/legal-research/prepare-draft", response_model=schemas.LegalResearchRunOut
)
def prepare_legal_research_draft(
    case_id: int,
    payload: schemas.LegalResearchPrepareDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run = service.prepare_recommendation_draft(
            case,
            reason=payload.reason,
            operation_id=operation_id,
            force=payload.force,
        )
        db.commit()
        return service.serialize_run(run)
    except LegalResearchError as error:
        db.commit()
        raise legal_research_http_error(error) from error
    except Exception as error:
        db.rollback()
        logger.exception("Unexpected legal research draft failure for case %s", case_id)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "LEGAL_RESEARCH_PREPARATION_FAILED",
                "message": "法律依据准备失败，后端未创建研究任务。请稍后重试或联系管理员查看服务日志。",
            },
        ) from error


@router.get("/cases/{case_id}/legal-research", response_model=schemas.LegalResearchWorkspaceOut)
def get_legal_research_workspace(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return LegalResearchService(db).get_workspace(case)


@router.patch(
    "/cases/{case_id}/legal-research/support-plans/{plan_id}",
    response_model=schemas.LegalSupportPlanOut,
)
def review_legal_support_plan(
    case_id: int,
    plan_id: int,
    payload: schemas.LegalSupportPlanReviewRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        plan = service.review_support_plan(
            case,
            plan_id,
            support_requirement=payload.support_requirement,
            reason=payload.reason,
            slots=[item.model_dump() for item in payload.slots]
            if payload.slots is not None
            else None,
            review_reason=payload.review_reason,
            reviewer=payload.reviewer,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_support_plan(plan)


@router.patch(
    "/cases/{case_id}/legal-research/queries/{query_id}", response_model=schemas.LegalSearchQueryOut
)
def revise_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchQueryUpdate,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        changes = payload.model_dump(exclude={"operation_id", "reason"}, exclude_unset=True)
        query = service.revise_query(
            case, query_id, changes=changes, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return service.serialize_query(query)


@router.post(
    "/cases/{case_id}/legal-research/queries/{query_id}/confirm",
    response_model=schemas.LegalSearchQueryOut,
)
def confirm_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.confirm_query(
            case, query_id, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return service.serialize_query(query)


@router.post(
    "/cases/{case_id}/legal-research/queries/{query_id}/run",
    response_model=schemas.LegalSearchQueryOut,
)
def run_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db, keep_failure=True):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.run_query(case, query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)


@router.post(
    "/cases/{case_id}/case-retrieval/recommend-cases",
    response_model=schemas.CaseSearchQueryDetailOut,
)
def recommend_case_retrieval_results(
    case_id: int,
    payload: schemas.CaseRetrievalRankRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Rank only cases returned by the current query; never create a case."""
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = CaseRetrievalService(db)
        query = service.rank_query_cases(case, payload.query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        db.rollback()
        raise HTTPException(
            status_code=error.status_code,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error


@router.post(
    "/cases/{case_id}/legal-research/recommend-sources", response_model=schemas.LegalSearchQueryOut
)
def recommend_legal_sources(
    case_id: int,
    payload: schemas.LegalResearchRankRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Rank only citations produced by the current query; never create law."""
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.rank_query_sources(case, payload.query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)


@router.get("/cases/{case_id}/legal-research/sources", response_model=list[schemas.LegalSourceOut])
def list_legal_research_sources(
    case_id: int,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    db: Session = Depends(get_db),
):
    require_case(db, case_id)
    service = LegalResearchService(db)
    return [
        service.serialize_source(source)
        for source in service.list_sources(case_id, offset=offset, limit=limit)
    ]


@router.patch(
    "/cases/{case_id}/legal-research/citations/{citation_id}",
    response_model=schemas.IssueLegalCitationOut,
)
def decide_legal_research_citation(
    case_id: int,
    citation_id: int,
    payload: schemas.LegalResearchCitationDecision,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        citation = service.select_citation(
            case,
            citation_id,
            selection_status=payload.selection_status,
            reason=payload.reason,
            selected_excerpt=payload.selected_excerpt,
            acknowledge_warning=payload.acknowledge_warning,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_citation(citation)


@router.post(
    "/cases/{case_id}/legal-research/sources/{source_id}/revalidate",
    response_model=schemas.LegalSourceOut,
)
def revalidate_legal_research_source(
    case_id: int,
    source_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        source = service.revalidate_source(case, source_id, operation_id=operation_id)
        db.commit()
        return service.serialize_source(source)


@router.post(
    "/cases/{case_id}/legal-research/publish", response_model=schemas.LegalResearchPublishOut
)
def publish_legal_research(
    case_id: int,
    payload: schemas.LegalResearchPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        run, replayed = LegalResearchService(db).publish_run(
            case, payload.run_id, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return _publish_result(case, run, replayed)


@router.post(
    "/cases/{case_id}/legal-research/confirm-draft", response_model=schemas.LegalResearchPublishOut
)
def confirm_legal_research_draft(
    case_id: int,
    payload: schemas.LegalResearchConfirmDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = _require_operation(payload.operation_id, idempotency_key)
    with _research_errors(db):
        case = require_case(db, case_id)
        run, replayed = LegalResearchService(db).confirm_recommendation_draft(
            case,
            payload.run_id,
            adopted_citation_ids=payload.adopted_citation_ids,
            acknowledge_warning_citation_ids=payload.acknowledge_warning_citation_ids,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return _publish_result(case, run, replayed)
