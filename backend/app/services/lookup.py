"""按编号取出案件及其下属记录；取不到，或所属案件已进回收站，统一报 404。

只需要记录本身的调用方用 ``require_xxx``；复核类操作还要读写所属案件，用
``require_xxx_and_case`` 一次取回两者，不必为同一个案件再查一遍。
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models


def require_case(db: Session, case_id: int) -> models.Case:
    case = (
        db.query(models.Case)
        .filter(
            models.Case.id == case_id,
            models.Case.deleted_at.is_(None),
        )
        .first()
    )
    if not case:
        raise HTTPException(status_code=404, detail="未找到案件")
    return case


def require_case_including_deleted(db: Session, case_id: int) -> models.Case:
    case = db.query(models.Case).filter(models.Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="未找到案件")
    return case


def _require_with_case(db: Session, model, record_id: int, missing: str):
    """下属记录的编号能独立访问，所以要再查一次所属案件，避免绕过回收站。"""
    record = db.query(model).filter(model.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail=missing)
    return record, require_case(db, record.case_id)


def require_document(db: Session, document_id: int) -> models.Document:
    document, _ = _require_with_case(db, models.Document, document_id, "未找到材料")
    return document


def require_redaction(db: Session, redaction_id: int) -> models.RedactionRecord:
    record, _ = _require_with_case(db, models.RedactionRecord, redaction_id, "未找到脱敏版本")
    return record


def require_evidence(db: Session, evidence_id: int) -> models.Evidence:
    evidence, _ = _require_with_case(db, models.Evidence, evidence_id, "未找到证据记录")
    return evidence


def require_todo(db: Session, todo_id: int) -> models.CaseTodo:
    todo, _ = _require_with_case(db, models.CaseTodo, todo_id, "未找到待办事项")
    return todo


def require_fact_and_case(db: Session, fact_id: int) -> tuple[models.CaseFact, models.Case]:
    return _require_with_case(db, models.CaseFact, fact_id, "未找到事实")


def require_issue_and_case(db: Session, issue_id: int) -> tuple[models.CaseIssue, models.Case]:
    return _require_with_case(db, models.CaseIssue, issue_id, "未找到争点")


def require_output_and_case(db: Session, output_id: int) -> tuple[models.AIOutput, models.Case]:
    return _require_with_case(db, models.AIOutput, output_id, "未找到 AI 输出")


def require_trace_and_case(db: Session, trace_id: int) -> tuple[models.DecisionTrace, models.Case]:
    return _require_with_case(db, models.DecisionTrace, trace_id, "未找到决策留痕记录")


def require_memory(db: Session, memory_id: int) -> models.LegalMemory:
    """知识没有直接记案件编号，要顺着来源的工作单元或决策留痕去查。"""
    memory = db.query(models.LegalMemory).filter(models.LegalMemory.id == memory_id).first()
    if not memory:
        raise HTTPException(status_code=404, detail="未找到 Legal Memory")
    for model, source_id in (
        (models.WorkUnit, memory.source_work_unit_id),
        (models.DecisionTrace, memory.source_trace_id),
    ):
        source = db.get(model, source_id) if source_id else None
        if source:
            require_case(db, source.case_id)
    return memory


def require_work_unit_and_case(
    db: Session, work_unit_id: int
) -> tuple[models.WorkUnit, models.Case]:
    return _require_with_case(db, models.WorkUnit, work_unit_id, "未找到工作单元")


def require_case_work_unit(db: Session, case_id: int, work_unit_id: int) -> models.WorkUnit:
    """路径里同时带案件编号时使用：工作单元必须属于这个案件。"""
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.id == work_unit_id,
            models.WorkUnit.case_id == case_id,
        )
        .first()
    )
    if not unit:
        raise HTTPException(status_code=404, detail="未找到工作单元")
    return unit
