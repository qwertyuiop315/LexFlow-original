"""事实接口：列出当前事实、逐条或批量复核、采用与发布事实版本。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_fact
from ..services.current_versions import current_facts
from ..services.facts import publishing, review
from ..services.lookup import require_case, require_fact_and_case
from .deps import IdempotencyKey, require_operation

router = APIRouter()


@router.get("/cases/{case_id}/facts", response_model=list[schemas.FactOut])
def list_facts(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return [serialize_fact(item) for item in current_facts(db, case)]


@router.post("/facts/{fact_id}/review", response_model=schemas.FactOut)
def review_fact(fact_id: int, payload: schemas.FactReview, db: Session = Depends(get_db)):
    fact, case = require_fact_and_case(db, fact_id)
    return serialize_fact(review.review_fact(db, case, fact, payload))


@router.post("/cases/{case_id}/facts/confirm-all", response_model=list[schemas.FactOut])
def confirm_all_facts(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return [serialize_fact(item) for item in review.confirm_all_facts(db, case, payload.reason)]


@router.post("/cases/{case_id}/facts/adopt", response_model=schemas.FactPublishOut)
def adopt_facts(
    case_id: int,
    payload: schemas.FactPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Atomically adopt the reviewed fact draft and advance its formal version."""
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    return publishing.adopt_facts(db, case_id, operation_id=operation_id, reason=reason)


@router.post("/cases/{case_id}/facts/publish", response_model=schemas.FactPublishOut)
def publish_facts(
    case_id: int,
    payload: schemas.FactPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    return publishing.publish_facts(db, case_id, operation_id=operation_id, reason=reason)
