"""法律推理快照接口：为案件生成受控的推理快照，读取最近一份。"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.legal_reasoning.errors import LegalReasoningRuntimeError
from ..services.legal_reasoning.review_service import LegalReasoningReviewService
from ..services.legal_reasoning.service import LegalReasoningService
from ..services.lookup import require_case
from .deps import IdempotencyKey

router = APIRouter()


@router.post("/cases/{case_id}/reasoning/generate", response_model=dict)
def generate_reasoning_snapshot(
    case_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Generate a controlled legal reasoning snapshot for this case."""
    require_case(db, case_id)
    try:
        snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case_id)
        return LegalReasoningReviewService(db).get_workspace(case_id, snapshot.id)
    except LegalReasoningRuntimeError as error:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error


@router.get("/cases/{case_id}/reasoning-snapshots/latest", response_model=dict)
def get_latest_reasoning_snapshot(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    review_service = LegalReasoningReviewService(db)
    try:
        return review_service.get_workspace(case_id)
    except Exception:
        # no snapshot yet → return empty workspace shape
        db.rollback()
        return {
            "case_id": case_id,
            "active_snapshot": None,
            "snapshots": [],
            "claims": [],
            "elements": [],
            "issue_nodes": [],
        }
