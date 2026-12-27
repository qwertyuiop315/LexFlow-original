"""法律分析与意见书接口：发布分析和报告、复核产出、一次交付、导出 Word。"""

from __future__ import annotations

from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_output
from ..services import output_review
from ..services.analyses import delivery
from ..services.analyses import publishing as analysis_publishing
from ..services.lookup import require_case, require_output_and_case
from ..services.reports import export, generation
from ..services.reports import publishing as report_publishing
from .deps import IdempotencyKey, require_operation, require_same_operation

router = APIRouter()


@router.post("/cases/{case_id}/analyses/publish", response_model=schemas.AnalysisPublishOut)
def publish_analyses(
    case_id: int,
    payload: schemas.AnalysisPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    analysis_ids = sorted(set(payload.analysis_ids))
    if not operation_id or not reason or not analysis_ids:
        raise HTTPException(
            status_code=422,
            detail="analysis_ids、operation_id 和 reason 不能为空",
        )
    require_same_operation(operation_id, idempotency_key)
    return analysis_publishing.publish_analyses(
        db, case_id, analysis_ids=analysis_ids, operation_id=operation_id, reason=reason
    )


@router.post(
    "/cases/{case_id}/reports/{report_id}/publish",
    response_model=schemas.ReportPublishOut,
)
def publish_report(
    case_id: int,
    report_id: int,
    payload: schemas.ReportPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    return report_publishing.publish_report(
        db, case_id, report_id, operation_id=operation_id, reason=reason
    )


@router.post("/cases/{case_id}/legal-analysis-report", response_model=schemas.AIOutputOut)
def create_legal_analysis_report(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return serialize_output(generation.create_legal_report(db, case), db)


@router.get("/ai-outputs/{output_id}/export.docx")
def export_legal_report_docx(output_id: int, db: Session = Depends(get_db)):
    filename, document = export.export_report_docx(db, output_id)
    return StreamingResponse(
        BytesIO(document),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.post("/ai-outputs/{output_id}/review", response_model=schemas.AIOutputOut)
def review_ai_output(output_id: int, payload: schemas.AIReview, db: Session = Depends(get_db)):
    output, case = require_output_and_case(db, output_id)
    return serialize_output(output_review.review_ai_output(db, case, output, payload), db)


@router.post("/cases/{case_id}/analyses/confirm-all", response_model=list[schemas.AIOutputOut])
def confirm_all_analyses(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    outputs = output_review.confirm_all_analyses(db, case, payload.reason)
    return [serialize_output(output, db) for output in outputs]


@router.post("/cases/{case_id}/analyses/deliver", response_model=schemas.AIOutputOut)
def deliver_analysis_and_report(
    case_id: int,
    payload: schemas.AnalysisDeliveryRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Confirm the complete analysis set and form one reviewable opinion draft.

    The request is the lawyer's explicit batch-confirmation action. It does not
    publish the report as final: the resulting opinion remains pending review,
    preserving the human-control and version-audit boundary.
    """
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    report = delivery.deliver_analysis_and_report(
        db, case_id, operation_id=operation_id, reason=reason
    )
    return serialize_output(report, db)
