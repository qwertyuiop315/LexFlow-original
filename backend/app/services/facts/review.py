"""事实的人工复核：逐条接受、修改、驳回，或一次确认全部待确认事实。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...utils import log_event
from ..current_versions import current_facts
from ..decision_traces import record_human_trace
from ..work_units.provisioning import prepare_issue_identification_after_fact_review
from ..work_units.status import reconcile_ai_case_workflow


def review_fact(
    db: Session, case: models.Case, fact: models.CaseFact, payload: schemas.FactReview
) -> models.CaseFact:
    status_map = {"接受": "已确认", "修改": "已确认", "驳回": "已驳回"}
    if payload.action not in status_map:
        raise HTTPException(status_code=400, detail="不支持的事实操作")
    if payload.action == "接受" and fact.status == "已确认" and fact.human_fact == fact.ai_fact:
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return fact
    if payload.action == "驳回" and fact.status == "已驳回":
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return fact
    fact.status = status_map[payload.action]
    if payload.action == "修改":
        fact.human_fact = payload.human_fact.strip()
        if not fact.human_fact:
            raise HTTPException(status_code=400, detail="修改事实时需要填写人工版本")
    elif payload.action == "接受":
        fact.human_fact = fact.ai_fact
    record_human_trace(
        db,
        case_id=fact.case_id,
        work_unit_id=fact.work_unit_id,
        action=payload.action,
        object_type="事实",
        object_id=fact.id,
        ai_suggestion=fact.ai_fact,
        human_revision=fact.human_fact or "已驳回该事实",
        reason=payload.reason,
        tags=["事实结构化", payload.action],
    )
    log_event(db, fact.case_id, "fact_reviewed", f"事实已{payload.action}", {"fact_id": fact.id})
    prepare_issue_identification_after_fact_review(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(fact)
    return fact


def confirm_all_facts(db: Session, case: models.Case, reason: str) -> list[models.CaseFact]:
    facts = [item for item in current_facts(db, case) if item.status == "待确认"]
    if not facts:
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return current_facts(db, case)
    for fact in facts:
        fact.status = "已确认"
        fact.human_fact = fact.ai_fact
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=fact.work_unit_id,
            action="批量接受",
            object_type="事实",
            object_id=fact.id,
            ai_suggestion=fact.ai_fact,
            human_revision=fact.human_fact,
            reason=reason,
            tags=["事实结构化", "批量确认"],
        )
    log_event(
        db, case.id, "facts_confirmed_in_batch", "已批量确认待确认事实", {"count": len(facts)}
    )
    prepare_issue_identification_after_fact_review(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return current_facts(db, case)
