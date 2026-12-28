"""脱敏接口：检测、逐项调整、确认、一键采用、取消与重新检测。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_document, serialize_redaction
from ..services import document_intake, redaction_items, redaction_review
from ..services.lookup import require_case, require_redaction
from ..services.redaction_records import list_redactions as list_redaction_records
from ..services.redaction_records import require_current_redaction
from .deps import IdempotencyKey

router = APIRouter()


@router.post("/cases/{case_id}/redactions/case-facts-source", response_model=schemas.DocumentOut)
def materialize_case_facts_for_redaction(case_id: int, db: Session = Depends(get_db)):
    """Expose legacy ``Case.raw_facts`` as an auditable, redaction-able material.

    AI-created cases already persist pasted facts as ``inline_text`` documents.
    This endpoint covers older and standard cases without overwriting their
    original Case field or inventing a second text-source model.
    """
    case = require_case(db, case_id)
    return serialize_document(document_intake.materialize_case_facts(db, case))


@router.post("/cases/{case_id}/redactions/detect", response_model=schemas.RedactionRecordOut)
def detect_redaction(
    case_id: int,
    payload: schemas.RedactionDetectRequest,
    db: Session = Depends(get_db),
):
    case = require_case(db, case_id)
    return serialize_redaction(redaction_review.detect_redaction(db, case, payload))


@router.get("/cases/{case_id}/redactions", response_model=list[schemas.RedactionRecordOut])
def list_redactions(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return [serialize_redaction(record) for record in list_redaction_records(db, case_id)]


@router.get("/redactions/{redaction_id}", response_model=schemas.RedactionRecordOut)
def get_redaction(redaction_id: int, db: Session = Depends(get_db)):
    return serialize_redaction(require_redaction(db, redaction_id))


@router.post("/redactions/{redaction_id}/items", response_model=schemas.RedactionRecordOut)
def add_redaction_item(
    redaction_id: int,
    payload: schemas.RedactionItemCreate,
    db: Session = Depends(get_db),
):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(redaction_items.add_redaction_item(db, record, payload))


@router.patch(
    "/redactions/{redaction_id}/items/{item_id}", response_model=schemas.RedactionRecordOut
)
def update_redaction_item(
    redaction_id: int,
    item_id: int,
    payload: schemas.RedactionItemUpdate,
    db: Session = Depends(get_db),
):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(redaction_items.update_redaction_item(db, record, item_id, payload))


@router.delete(
    "/redactions/{redaction_id}/items/{item_id}", response_model=schemas.RedactionRecordOut
)
def delete_redaction_item(redaction_id: int, item_id: int, db: Session = Depends(get_db)):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(redaction_items.delete_redaction_item(db, record, item_id))


@router.post(
    "/redactions/{redaction_id}/items/batch-accept", response_model=schemas.RedactionRecordOut
)
def batch_accept_redaction_items(
    redaction_id: int,
    payload: schemas.RedactionBatchAccept,
    db: Session = Depends(get_db),
):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(
        redaction_items.batch_accept_redaction_items(db, record, payload.review_status)
    )


@router.post("/redactions/{redaction_id}/confirm", response_model=schemas.RedactionRecordOut)
def confirm_redaction(
    redaction_id: int,
    payload: schemas.RedactionConfirm,
    db: Session = Depends(get_db),
    operation_id: IdempotencyKey = None,
):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(
        redaction_review.confirm_redaction_record(
            db, record, use_original=payload.use_original, operation_id=operation_id
        )
    )


@router.post("/redactions/{redaction_id}/quick-apply", response_model=schemas.RedactionRecordOut)
def quick_apply_redaction(
    redaction_id: int,
    db: Session = Depends(get_db),
    operation_id: IdempotencyKey = None,
):
    """Accept the current generated substitutions and confirm their revision."""
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(
        redaction_review.quick_apply_redaction(db, record, operation_id=operation_id)
    )


@router.post("/redactions/{redaction_id}/cancel", response_model=schemas.RedactionRecordOut)
def cancel_redaction(redaction_id: int, db: Session = Depends(get_db)):
    record = require_current_redaction(db, redaction_id)
    return serialize_redaction(redaction_review.cancel_redaction(db, record))


@router.post("/redactions/{redaction_id}/retry", response_model=schemas.RedactionRecordOut)
def retry_redaction(redaction_id: int, db: Session = Depends(get_db)):
    # 重新检测正是过期版本的出路，所以这里不要求它仍是当前版本。
    record = require_redaction(db, redaction_id)
    return serialize_redaction(redaction_review.retry_redaction(db, record))
