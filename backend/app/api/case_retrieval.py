from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services.case_retrieval import CaseRetrievalService
from ..services.case_retrieval.errors import CaseRetrievalError

router = APIRouter(prefix="/cases/{case_id}/case-retrieval", tags=["case-retrieval"])


def _require_case(db: Session, case_id: int) -> models.Case:
    case = (
        db.query(models.Case)
        .filter(
            models.Case.id == case_id,
            models.Case.deleted_at.is_(None),
        )
        .first()
    )
    if not case:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CASE_NOT_FOUND",
                "message": "未找到案件",
                "details": {"case_id": case_id},
            },
        )
    return case


def _operation_id(operation_id: str, idempotency_key: str | None) -> str:
    normalized = operation_id.strip()
    if not normalized:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CASE_RETRIEVAL_OPERATION_ID_REQUIRED",
                "message": "operation_id 不能为空",
                "details": {},
            },
        )
    if idempotency_key is not None and idempotency_key.strip() != normalized:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CASE_RETRIEVAL_IDEMPOTENCY_CONFLICT",
                "message": "Idempotency-Key 与 operation_id 不一致",
                "details": {},
            },
        )
    return normalized


def _raise_service_error(error: CaseRetrievalError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": str(error), "details": error.details},
    ) from error


@router.get("", response_model=schemas.CaseRetrievalWorkspaceOut)
def get_workspace(case_id: int, db: Session = Depends(get_db)):
    case = _require_case(db, case_id)
    return CaseRetrievalService(db).get_workspace(case)


@router.post("/generate-queries", response_model=schemas.CaseRetrievalRunDetailOut)
def generate_queries(
    case_id: int,
    payload: schemas.CaseRetrievalGenerateRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        run = service.generate_queries(
            case,
            reason=payload.reason,
            operation_id=operation_id,
            max_results=payload.max_results,
        )
        db.commit()
        return service.serialize_run(run)
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.post("/prepare-draft", response_model=schemas.CaseRetrievalRunDetailOut)
def prepare_draft(
    case_id: int,
    payload: schemas.CaseRetrievalPrepareDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        run = service.prepare_recommendation_draft(
            case,
            reason=payload.reason,
            operation_id=operation_id,
            max_results=payload.max_results,
            force=payload.force,
        )
        db.commit()
        return service.serialize_run(run)
    except CaseRetrievalError as error:
        db.commit()
        _raise_service_error(error)


@router.patch("/queries/{query_id}", response_model=schemas.CaseSearchQueryDetailOut)
def revise_query(
    case_id: int,
    query_id: int,
    payload: schemas.CaseRetrievalQueryUpdate,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        changes = payload.model_dump(exclude={"operation_id", "reason"}, exclude_unset=True)
        query = service.revise_query(
            case,
            query_id,
            changes=changes,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.post("/queries/{query_id}/confirm", response_model=schemas.CaseSearchQueryDetailOut)
def confirm_query(
    case_id: int,
    query_id: int,
    payload: schemas.CaseRetrievalOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        query = service.confirm_query(
            case, query_id, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.post("/queries/{query_id}/execute", response_model=schemas.CaseSearchQueryDetailOut)
def execute_query(
    case_id: int,
    query_id: int,
    payload: schemas.CaseRetrievalOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        query = service.run_query(case, query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        # Provider failures deliberately update the run/query state.
        db.commit()
        _raise_service_error(error)


@router.post(
    "/queries/{query_id}/confirm-no-results", response_model=schemas.CaseSearchQueryDetailOut
)
def confirm_no_results(
    case_id: int,
    query_id: int,
    payload: schemas.CaseRetrievalOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        query = service.confirm_no_results(
            case,
            query_id,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.patch("/citations/{citation_id}", response_model=schemas.IssueCaseCitationOut)
def decide_citation(
    case_id: int,
    citation_id: int,
    payload: schemas.CaseCitationDecisionRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        citation = service.decide_citation(
            case,
            citation_id,
            selection_status=payload.selection_status,
            legal_treatment=payload.legal_treatment,
            reason=payload.reason,
            selected_excerpt=payload.selected_excerpt,
            similarity_notes=payload.similarity_notes,
            difference_notes=payload.difference_notes,
            applicability_limits=payload.applicability_limits,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_citation(citation)
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.post("/publish", response_model=schemas.CaseRetrievalPublishOut)
def publish_run(
    case_id: int,
    payload: schemas.CaseRetrievalPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        run, replayed = service.publish_run(
            case,
            payload.run_id,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return schemas.CaseRetrievalPublishOut(
            case_id=case.id,
            run_id=run.id,
            published_version=run.published_version or 0,
            retrieval_digest=run.retrieval_digest or "",
            replayed=replayed,
        )
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)


@router.post("/confirm-draft", response_model=schemas.CaseRetrievalPublishOut)
def confirm_draft(
    case_id: int,
    payload: schemas.CaseRetrievalConfirmDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseRetrievalService(db)
        run, replayed = service.confirm_recommendation_draft(
            case,
            payload.run_id,
            adopted_citation_ids=payload.adopted_citation_ids,
            legal_treatments=payload.legal_treatments,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return schemas.CaseRetrievalPublishOut(
            case_id=case.id,
            run_id=run.id,
            published_version=run.published_version or 0,
            retrieval_digest=run.retrieval_digest or "",
            replayed=replayed,
        )
    except CaseRetrievalError as error:
        db.rollback()
        _raise_service_error(error)
