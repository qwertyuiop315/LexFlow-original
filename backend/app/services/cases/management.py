"""案件管理：登记信息、工作记录、待办和跟进；改动原始事实或案由会让下游结果失效。"""

from __future__ import annotations

import hashlib

from sqlalchemy.orm import Session

from ... import models, schemas
from ...clock import utc_now
from ...utils import log_event, to_json
from ..legal_research import LegalResearchService
from ..redaction_records import create_redaction_record
from ..versioning import advance_material_version


def update_case_management(
    db: Session, case: models.Case, payload: schemas.CaseManagementUpdate
) -> models.Case:
    changes = payload.model_dump(exclude_unset=True)
    raw_facts_changed = (
        "raw_facts" in changes
        and (changes["raw_facts"] or "").strip() != (case.raw_facts or "").strip()
    )
    case_type_changed = (
        "case_type" in changes
        and (changes["case_type"] or "").strip() != (case.case_type or "").strip()
    )
    for field, value in changes.items():
        setattr(case, field, value)
    if raw_facts_changed:
        source_text = (case.raw_facts or "").strip()
        document = (
            db.query(models.Document)
            .filter(
                models.Document.case_id == case.id,
                models.Document.storage_provider.in_(["case_raw_facts", "inline_text"]),
            )
            .order_by(models.Document.id.asc())
            .first()
        )
        if not document:
            document = models.Document(
                case_id=case.id,
                filename="案件原始事实.txt",
                original_filename="案件原始事实.txt",
                file_type="txt",
                mime_type="text/plain",
                storage_provider="case_raw_facts",
                parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
                processing_status="ready",
            )
            db.add(document)
        for redaction in document.redactions:
            if redaction.status not in {"superseded", "stale"}:
                redaction.status = "superseded"
                redaction.updated_at = utc_now()
        source_bytes = source_text.encode("utf-8")
        document.raw_text = source_text
        document.file_size = len(source_bytes)
        document.checksum = hashlib.sha256(source_bytes).hexdigest()
        document.processing_status = "ready" if source_text else "uploaded"
        document.extraction_error = "" if source_text else "案件原始事实已清空"
        document.updated_at = utc_now()
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="修改案件原始事实",
            source="case_raw_facts_updated",
        )
        if source_text:
            create_redaction_record(db, case, document, force=True)
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type="case_raw_facts_updated",
                message="案件原始事实已更新，旧脱敏版本和下游结果已失效",
                payload_json=to_json({"document_id": document.id}),
            )
        )
    elif case_type_changed:
        LegalResearchService(db).mark_stale(case.id, "case_type_changed")
    db.commit()
    db.refresh(case)
    log_event(db, case.id, "case_management_updated", "案件管理信息已更新")
    return case


def list_work_records(db: Session, case_id: int) -> list[models.CaseWorkRecord]:
    return (
        db.query(models.CaseWorkRecord)
        .filter(models.CaseWorkRecord.case_id == case_id)
        .order_by(models.CaseWorkRecord.created_at.desc())
        .all()
    )


def add_work_record(
    db: Session, case_id: int, payload: schemas.WorkRecordCreate
) -> models.CaseWorkRecord:
    record = models.CaseWorkRecord(case_id=case_id, **payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    log_event(db, case_id, "work_record_added", "已新增工作记录")
    return record


def list_todos(db: Session, case_id: int) -> list[models.CaseTodo]:
    return (
        db.query(models.CaseTodo)
        .filter(models.CaseTodo.case_id == case_id)
        .order_by(models.CaseTodo.completed.asc(), models.CaseTodo.due_date.asc())
        .all()
    )


def add_todo(db: Session, case_id: int, payload: schemas.TodoCreate) -> models.CaseTodo:
    todo = models.CaseTodo(case_id=case_id, **payload.model_dump())
    db.add(todo)
    db.commit()
    db.refresh(todo)
    log_event(db, case_id, "todo_added", f"已新增待办：{todo.title}")
    return todo


def set_todo_completed(db: Session, todo: models.CaseTodo, completed: bool) -> models.CaseTodo:
    todo.completed = completed
    db.commit()
    db.refresh(todo)
    message = f"已完成待办：{todo.title}" if todo.completed else f"已恢复待办：{todo.title}"
    log_event(db, todo.case_id, "todo_updated", message)
    return todo


def list_follow_ups(db: Session, case_id: int) -> list[models.CaseFollowUp]:
    return (
        db.query(models.CaseFollowUp)
        .filter(models.CaseFollowUp.case_id == case_id)
        .order_by(models.CaseFollowUp.created_at.desc())
        .all()
    )


def add_follow_up(
    db: Session, case: models.Case, payload: schemas.FollowUpCreate
) -> models.CaseFollowUp:
    follow_up = models.CaseFollowUp(case_id=case.id, **payload.model_dump())
    if payload.stage:
        case.stage = payload.stage
    if payload.next_action:
        case.next_action = payload.next_action
    if payload.follow_up_at:
        case.next_follow_up_at = payload.follow_up_at
    db.add(follow_up)
    db.commit()
    db.refresh(follow_up)
    log_event(db, follow_up.case_id, "follow_up_added", "已记录案件跟进")
    return follow_up
