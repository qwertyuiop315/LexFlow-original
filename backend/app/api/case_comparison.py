from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services.case_comparison import CaseComparisonService
from ..services.case_comparison.errors import CaseComparisonError
from ..utils import from_json

router = APIRouter(prefix="/cases/{case_id}/case-comparison", tags=["case-comparison"])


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
                "code": "CASE_COMPARISON_OPERATION_ID_REQUIRED",
                "message": "operation_id 不能为空",
                "details": {},
            },
        )
    if idempotency_key is not None and idempotency_key.strip() != normalized:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CASE_COMPARISON_IDEMPOTENCY_CONFLICT",
                "message": "Idempotency-Key 与 operation_id 不一致",
                "details": {},
            },
        )
    return normalized


def _raise_service_error(error: CaseComparisonError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": str(error), "details": error.details},
    ) from error


def _serialize_output(
    service: CaseComparisonService, case: models.Case, output: models.AIOutput
) -> dict:
    stale_reason = service.output_stale_reason(case, output)
    return {
        "id": output.id,
        "case_id": output.case_id,
        "version": output.version,
        "title": output.title,
        "content": from_json(output.content, {}),
        "input_snapshot": from_json(output.input_snapshot_json, {}),
        "stale": stale_reason is not None,
        "stale_reason": stale_reason,
        "created_at": output.created_at,
    }


def _workspace(db: Session, case: models.Case) -> dict:
    service = CaseComparisonService(db)
    outputs = (
        db.query(models.AIOutput)
        .filter_by(
            case_id=case.id,
            output_type="case_comparison",
        )
        .order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc())
        .all()
    )
    serialized = [_serialize_output(service, case, output) for output in outputs]
    current = serialized[0] if serialized else None
    return {
        "case_id": case.id,
        "outputs": serialized,
        "current_output": current,
        "stale": bool(current and current["stale"]),
        "stale_reason": current["stale_reason"] if current else None,
    }


@router.post("/generate", response_model=schemas.CaseComparisonOutputOut)
def generate_comparison(
    case_id: int,
    payload: schemas.CaseComparisonGenerateRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = _operation_id(payload.operation_id, idempotency_key)
    try:
        case = _require_case(db, case_id)
        service = CaseComparisonService(db)
        output = service.generate_comparison(
            case,
            issue_ids=payload.issue_ids,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return _serialize_output(service, case, output)
    except CaseComparisonError as error:
        db.rollback()
        _raise_service_error(error)


@router.get("", response_model=schemas.CaseComparisonWorkspaceOut)
def get_comparison_outputs(case_id: int, db: Session = Depends(get_db)):
    return _workspace(db, _require_case(db, case_id))


@router.get("/status", response_model=schemas.CaseComparisonWorkspaceOut)
def get_comparison_status(case_id: int, db: Session = Depends(get_db)):
    return _workspace(db, _require_case(db, case_id))
