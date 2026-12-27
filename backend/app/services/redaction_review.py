"""脱敏版本的复核：检测、确认、一键采用、取消、重新检测；只有确认过的版本才能送往外部模型。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..clock import utc_now
from ..utils import log_event, to_json
from .redaction_records import (
    add_redaction_trace,
    create_redaction_record,
    refresh_redaction_preview,
)
from .versioning import advance_material_version
from .work_units.status import recover_fact_unit_after_redaction

REVIEWED_REDACTION_STATUSES = {"已确认", "已接受", "人工新增", "已保留", "已驳回"}


def unconfirmed_required_redaction_items(
    record: models.RedactionRecord,
) -> list[models.RedactionItem]:
    return [
        item
        for item in record.items
        if item.requires_confirmation and item.review_status not in REVIEWED_REDACTION_STATUSES
    ]


def detect_redaction(
    db: Session, case: models.Case, payload: schemas.RedactionDetectRequest
) -> models.RedactionRecord:
    document = (
        db.query(models.Document)
        .filter(
            models.Document.id == payload.document_id,
            models.Document.case_id == case.id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="未找到案件材料")
    previous_current = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
            models.RedactionRecord.document_id == document.id,
            models.RedactionRecord.status == "confirmed",
        )
        .order_by(models.RedactionRecord.version.desc(), models.RedactionRecord.id.desc())
        .first()
    )
    try:
        record = create_redaction_record(
            db,
            case,
            document,
            force=payload.force,
            detection_mode=payload.detection_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.force and previous_current and previous_current.id != record.id:
        advance_material_version(
            db,
            case.id,
            reason="已确认脱敏版本重新进入检测，旧版本失效",
            source="redaction_redetect",
        )
    db.commit()
    db.refresh(record)
    log_event(
        db,
        record.case_id,
        "redaction_detected",
        "已生成材料脱敏检测版本",
        {
            "redaction_id": record.id,
            "document_id": document.id,
            "version": record.version,
            "item_count": len(record.items),
        },
    )
    db.commit()
    return record


def confirm_redaction_record(
    db: Session,
    record: models.RedactionRecord,
    *,
    use_original: bool = False,
    operation_id: str | None = None,
) -> models.RedactionRecord:
    """Confirm one current redaction revision in a single transaction."""
    if record.status == "confirmed":
        return record
    try:
        if use_original:
            raise HTTPException(
                status_code=409,
                detail="MVP2 仅允许已确认脱敏文本进入外部模型，不能确认原文分析",
            )
        pending_items = unconfirmed_required_redaction_items(record)
        if pending_items:
            labels = "、".join(sorted({item.entity_type for item in pending_items}))
            raise HTTPException(
                status_code=422, detail=f"请先明确处理所有需要人工确认的敏感项：{labels}"
            )
        source_text = record.document.raw_text or ""
        for item in record.items:
            if not 0 <= item.start_offset < item.end_offset <= len(source_text):
                raise HTTPException(status_code=422, detail="敏感项位置超出原文范围")
        refresh_redaction_preview(record)
        record.analysis_mode = "redacted"
        record.status = "confirmed"
        action = "确认脱敏版本"
        reason = "人工确认当前脱敏副本可作为后续外部 AI 输入"
        record.confirmed_at = utc_now()
        add_redaction_trace(db, record, action=action, reason=reason)
        db.flush()
        version_result = advance_material_version(
            db,
            record.case_id,
            reason=reason,
            source="redaction_confirm",
            operation_id=operation_id,
        )
        record.source_material_version = version_result.new_version
        # Repair both current and historical prerequisite failures now that the
        # newly advanced material version has a confirmed safe model input.
        recover_fact_unit_after_redaction(db, db.get(models.Case, record.case_id))
        db.add(
            models.WorkflowEvent(
                case_id=record.case_id,
                event_type="redaction_confirmed",
                message="已确认材料脱敏版本",
                payload_json=to_json(
                    {
                        "redaction_id": record.id,
                        "version": record.version,
                        "analysis_mode": record.analysis_mode,
                    }
                ),
            )
        )
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return record


def quick_apply_redaction(
    db: Session, record: models.RedactionRecord, *, operation_id: str | None = None
) -> models.RedactionRecord:
    """一次接受当前全部建议并确认；已人工处理过的条目保持原决定。"""
    if record.status == "confirmed":
        return record
    accepted = 0
    preserved = 0
    try:
        for item in record.items:
            if item.review_status in REVIEWED_REDACTION_STATUSES:
                continue
            if item.action == "keep":
                item.review_status = "已保留"
                preserved += 1
            else:
                item.review_status = "已接受"
                accepted += 1
        add_redaction_trace(
            db,
            record,
            action="一键采用脱敏版本",
            reason=f"人工一键采用当前 AI 脱敏建议：接受 {accepted} 项，保留 {preserved} 项",
        )
        return confirm_redaction_record(db, record, operation_id=operation_id)
    except Exception:
        db.rollback()
        raise


def cancel_redaction(db: Session, record: models.RedactionRecord) -> models.RedactionRecord:
    was_confirmed = record.status == "confirmed"
    record.status = "cancelled"
    record.confirmed_at = None
    record.updated_at = utc_now()
    add_redaction_trace(
        db,
        record,
        action="取消脱敏版本",
        reason="人工取消当前脱敏版本，不允许其继续作为外部模型输入",
    )
    try:
        if was_confirmed:
            advance_material_version(
                db,
                record.case_id,
                reason="已取消确认的脱敏版本",
                source="redaction_cancelled",
            )
        db.add(
            models.WorkflowEvent(
                case_id=record.case_id,
                event_type="redaction_cancelled",
                message="已取消脱敏版本",
                payload_json=to_json({"redaction_id": record.id, "version": record.version}),
            )
        )
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return record


def retry_redaction(db: Session, record: models.RedactionRecord) -> models.RedactionRecord:
    was_confirmed = record.status == "confirmed"
    record.status = "superseded"
    db.flush()
    try:
        next_record = create_redaction_record(db, record.case, record.document, force=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    add_redaction_trace(
        db, next_record, action="重新检测脱敏", reason="人工要求基于当前原文重新执行敏感项检测"
    )
    if was_confirmed:
        advance_material_version(
            db,
            record.case_id,
            reason="已确认脱敏版本重新检测，旧版本失效",
            source="redaction_retry",
        )
    db.commit()
    db.refresh(next_record)
    return next_record
