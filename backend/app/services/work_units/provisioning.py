"""建立与同步工作单元：流程需要哪些任务，任务与已确认的争点如何对应。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...agents.p0_workflow import STANDARD_WORKFLOW
from ...agents.p1_workflow import P1_INITIAL_WORKFLOW
from ...utils import log_event, to_json
from ..current_versions import current_issues, facts_are_confirmed, issues_are_confirmed
from .status import reconcile_ai_case_workflow


def list_work_units(db: Session, case_id: int) -> list[models.WorkUnit]:
    return (
        db.query(models.WorkUnit)
        .filter(models.WorkUnit.case_id == case_id)
        .order_by(models.WorkUnit.sequence)
        .all()
    )


def _ensure_work_units(
    db: Session, case: models.Case, workflow: list[tuple[str, str, str]]
) -> list[models.WorkUnit]:
    existing = {item.code for item in case.work_units}
    for sequence, (code, title, description) in enumerate(workflow, start=1):
        if code not in existing:
            db.add(
                models.WorkUnit(
                    case_id=case.id,
                    code=code,
                    title=title,
                    description=description,
                    sequence=sequence,
                    status="待处理",
                )
            )
    db.flush()
    return list_work_units(db, case.id)


def ensure_standard_work_units(db: Session, case: models.Case) -> list[models.WorkUnit]:
    return _ensure_work_units(db, case, STANDARD_WORKFLOW)


def ensure_ai_case_workflow(db: Session, case: models.Case) -> list[models.WorkUnit]:
    return _ensure_work_units(db, case, P1_INITIAL_WORKFLOW)


def ensure_case_workflow(db: Session, case: models.Case) -> list[models.WorkUnit]:
    if case.workflow_mode == "ai_case":
        return ensure_ai_case_workflow(db, case)
    return ensure_standard_work_units(db, case)


def prepare_issue_identification_after_fact_review(db: Session, case: models.Case) -> None:
    """Create the next task after fact review without issuing an LLM request.

    Fact confirmation is often performed through several quick UI actions. Running
    issue identification from every fact-review request can create a burst of
    duplicate provider calls before the first request has completed.
    """
    if case.workflow_mode != "ai_case" or not facts_are_confirmed(db, case):
        return
    existing = current_issues(db, case)
    if existing:
        return
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "issue_identification",
        )
        .first()
    )
    if not unit:
        unit = models.WorkUnit(
            case_id=case.id,
            code="issue_identification",
            title="争点识别",
            description="基于已确认事实识别需要人工确认的争点。",
            sequence=db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count()
            + 1,
            status="待处理",
        )
        db.add(unit)
        db.flush()
    log_event(
        db,
        case.id,
        "issue_identification_ready",
        "事实已确认，可手动运行争点识别",
        {"work_unit_id": unit.id},
    )


def sync_analysis_units(db: Session, case: models.Case) -> list[models.WorkUnit]:
    confirmed = [
        item for item in current_issues(db, case) if item.status in {"人工确认", "分析中", "已完成"}
    ]
    existing = {
        item.parent_issue_id: item
        for item in db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    }
    sequence = db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count() + 1
    units = []
    for issue in confirmed:
        unit = existing.get(issue.id)
        if not unit:
            unit = models.WorkUnit(
                case_id=case.id,
                code=f"legal_analysis:{issue.id}",
                title=f"法律分析：{issue.title}",
                description="围绕已确认争点运行结构化法律分析。",
                sequence=sequence,
                status="待处理",
                parent_issue_id=issue.id,
                input_json=to_json({"issue_id": issue.id}),
            )
            db.add(unit)
            sequence += 1
        else:
            unit.title = f"法律分析：{issue.title}"
            unit.description = "围绕已确认争点运行结构化法律分析。"
            unit.input_json = to_json({"issue_id": issue.id})
        units.append(unit)
    confirmed_ids = {item.id for item in confirmed}
    for issue_id, unit in existing.items():
        if issue_id not in confirmed_ids:
            unit.status = "已失效"
    db.flush()
    return units


def prepare_analysis_units(db: Session, case: models.Case) -> list[models.WorkUnit]:
    """为每个当前争点补齐分析任务，可重复调用，不触发模型。

    早期案件可能已发布争点却没有对应的分析任务，界面无法运行不存在的任务，
    所以单独提供这一步。
    """
    if case.workflow_mode != "ai_case":
        raise HTTPException(status_code=400, detail="该入口仅用于辅助分析案件")
    if not issues_are_confirmed(db, case):
        raise HTTPException(status_code=409, detail="请先确认并发布当前争点版本")
    units = sync_analysis_units(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return units
