"""法律知识沉淀：从已批准的工作单元或决策留痕生成候选，人工审定后才进入知识库。"""

from __future__ import annotations

import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..agents.legal_memory import memory_from_trace
from ..agents.similarity_search import recommend_memories
from ..utils import from_json, join_tags, log_event
from .current_versions import latest_unit_output, require_current_analysis_output
from .decision_traces import record_human_trace
from .work_units.status import reconcile_ai_case_workflow


def create_memory_candidate(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.LegalMemory:
    reconcile_ai_case_workflow(db, case)
    if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        current_output = latest_unit_output(db, unit, "legal_analysis")
        if not current_output:
            raise HTTPException(status_code=400, detail="请先运行当前争点的法律分析")
        require_current_analysis_output(db, case, current_output)
        if current_output.review_status not in {"已接受", "已修改"}:
            raise HTTPException(status_code=400, detail="请先批准当前版本法律分析，再生成候选知识")
    if unit.status != "已批准":
        raise HTTPException(status_code=400, detail="仅已批准的工作单元可以生成候选知识")
    existing = (
        db.query(models.LegalMemory)
        .filter(models.LegalMemory.source_work_unit_id == unit.id)
        .first()
    )
    if existing:
        return existing
    output = from_json(unit.output_json, {})
    memory = models.LegalMemory(
        title=f"{unit.title}：{case.title}",
        scenario=case.summary[:500] or f"{case.claimant} 与 {case.employer} 的劳动争议",
        legal_issue=unit.title,
        rule_summary=str(
            output.get("summary") or output.get("instruction") or "人工批准的工作单元结论"
        ),
        decision_pattern=json.dumps(output, ensure_ascii=False)[:1200],
        tags=join_tags(["候选知识", unit.title, "劳动仲裁"]),
        source_work_unit_id=unit.id,
        category="案件经验",
        status="候选",
    )
    db.add(memory)
    db.flush()
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=unit.id,
        action="生成候选知识",
        object_type="LegalMemory",
        object_id=memory.id,
        ai_suggestion=unit.title,
        human_revision=memory.title,
        reason="已批准工作单元，可进入知识沉淀审核",
        tags=["Legal Memory", "候选"],
    )
    log_event(db, case.id, "memory_candidate_created", f"已生成候选 Legal Memory：{memory.title}")
    db.commit()
    db.refresh(memory)
    return memory


def decide_memory(
    db: Session, memory_id: int, payload: schemas.MemoryDecision
) -> models.LegalMemory:
    memory = db.query(models.LegalMemory).filter(models.LegalMemory.id == memory_id).first()
    if not memory:
        raise HTTPException(status_code=404, detail="未找到 Legal Memory")
    unit = (
        db.query(models.WorkUnit).filter(models.WorkUnit.id == memory.source_work_unit_id).first()
    )
    if payload.action == "批准沉淀":
        memory.status = "已沉淀"
    elif payload.action == "修改后沉淀":
        memory.status = "已沉淀"
        memory.title = payload.title or memory.title
        memory.rule_summary = payload.rule_summary or memory.rule_summary
        memory.decision_pattern = payload.decision_pattern or memory.decision_pattern
    elif payload.action == "忽略":
        memory.status = "已忽略"
    else:
        raise HTTPException(status_code=400, detail="不支持的知识沉淀操作")
    memory.category = payload.category or memory.category
    memory.review_reason = payload.reason
    if unit:
        record_human_trace(
            db,
            case_id=unit.case_id,
            work_unit_id=unit.id,
            action=payload.action,
            object_type="LegalMemory",
            object_id=memory.id,
            ai_suggestion=memory.title,
            human_revision=memory.status,
            reason=payload.reason,
            tags=["Legal Memory", payload.action],
        )
        log_event(db, unit.case_id, "memory_reviewed", f"Legal Memory 已{payload.action}")
    db.commit()
    db.refresh(memory)
    return memory


def create_memory_from_trace(
    db: Session, case: models.Case, trace: models.DecisionTrace
) -> models.LegalMemory:
    payload = memory_from_trace(trace, case)
    memory = models.LegalMemory(source_trace_id=trace.id, **payload)
    db.add(memory)
    db.flush()
    log_event(db, case.id, "memory_created", "已从决策留痕沉淀法律知识", {"memory_id": memory.id})
    db.commit()
    db.refresh(memory)
    return memory


def list_adopted_memories(db: Session) -> list[models.LegalMemory]:
    return (
        db.query(models.LegalMemory)
        .filter(models.LegalMemory.status == "已沉淀")
        .order_by(models.LegalMemory.created_at.desc())
        .all()
    )


def recommend_for_case(db: Session, case: models.Case) -> list[dict]:
    memories = db.query(models.LegalMemory).filter(models.LegalMemory.status == "已沉淀").all()
    return recommend_memories(case, memories)
