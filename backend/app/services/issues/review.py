"""争点的人工复核：新增、修改、确认、删除，并同步每个争点对应的分析任务。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...utils import log_event, to_json
from ..current_versions import current_issues, facts_are_confirmed, validate_related_fact_ids
from ..decision_traces import record_human_trace
from ..work_units.provisioning import sync_analysis_units
from ..work_units.status import reconcile_ai_case_workflow


def add_issue(db: Session, case: models.Case, payload: schemas.IssueCreate) -> models.CaseIssue:
    if case.workflow_mode == "ai_case" and not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认事实，再新增争点")
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "issue_identification",
        )
        .first()
    )
    issue = models.CaseIssue(
        case_id=case.id,
        work_unit_id=unit.id if unit else None,
        title=payload.title,
        description=payload.description,
        analysis_hint=payload.analysis_hint,
        source="人工新增",
        status="人工确认",
        importance=payload.importance,
        issue_type=payload.issue_type or "一般法律争点",
        elements_json=to_json(payload.elements),
        burden_of_proof_json=to_json(payload.burden_of_proof),
        related_facts=to_json(payload.related_facts),
        related_fact_ids=to_json(validate_related_fact_ids(case, payload.related_fact_ids, db)),
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add(issue)
    db.flush()
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=issue.work_unit_id,
        action="新增",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion="无 AI 原始建议",
        human_revision=issue.title,
        reason=payload.reason,
        tags=["争点识别", "人工新增"],
    )
    log_event(db, case.id, "issue_added", f"已新增争点：{issue.title}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return issue


def update_issue(
    db: Session, case: models.Case, issue: models.CaseIssue, payload: schemas.IssueUpdate
) -> models.CaseIssue:
    """只改提交了的字段，没提交的保持原样；改过就算人工确认，除非另外写明状态。"""
    original = f"{issue.title}\n{issue.description}"
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    changes["status"] = payload.status
    if "related_fact_ids" in changes:
        changes["related_fact_ids"] = validate_related_fact_ids(case, payload.related_fact_ids, db)
    for field, column in (
        ("elements", "elements_json"),
        ("burden_of_proof", "burden_of_proof_json"),
    ):
        if field in changes:
            changes[column] = changes.pop(field)
    for field, value in changes.items():
        setattr(issue, field, to_json(value) if isinstance(value, list) else value)
    record_human_trace(
        db,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        action="修改",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=original,
        human_revision=f"{issue.title}\n{issue.description}",
        reason=payload.reason,
        tags=["争点识别", "修改"],
    )
    log_event(db, issue.case_id, "issue_updated", f"争点已修改：{issue.title}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return issue


def apply_issue_action(
    db: Session, case: models.Case, issue: models.CaseIssue, payload: schemas.IssueAction
) -> models.CaseIssue:
    # The current UI uses “确认”, while older workspace builds sent “接受”.
    # Treat both as the same human-review action so a stale tab cannot turn a
    # valid one-click review into an opaque “unsupported operation” error.
    status_map = {"确认": "人工确认", "接受": "人工确认", "开始分析": "分析中", "完成": "已完成"}
    target_status = status_map.get(payload.action)
    if not target_status:
        raise HTTPException(status_code=400, detail="不支持的争点操作")
    if case.workflow_mode == "ai_case" and issue.issue_version != case.issue_version:
        raise HTTPException(status_code=409, detail="争点版本已更新，请重新加载案件后再操作")
    if issue.status == target_status:
        if case.workflow_mode == "ai_case" and payload.action == "确认":
            sync_analysis_units(db, case)
            reconcile_ai_case_workflow(db, case)
            db.commit()
        return issue
    issue.status = target_status
    record_human_trace(
        db,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        action=payload.action,
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=issue.title,
        human_revision=issue.status,
        reason=payload.reason,
        tags=["争点识别", payload.action],
    )
    log_event(db, issue.case_id, "issue_action", f"争点状态更新为：{issue.status}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return issue


def confirm_all_issues(db: Session, case: models.Case, reason: str) -> list[models.CaseIssue]:
    if case.workflow_mode == "ai_case" and not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认事实，再批量确认争点")
    issues = [item for item in current_issues(db, case) if item.status == "AI建议"]
    if not issues:
        if case.workflow_mode == "ai_case":
            sync_analysis_units(db, case)
            reconcile_ai_case_workflow(db, case)
            db.commit()
        return current_issues(db, case)
    for issue in issues:
        issue.status = "人工确认"
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=issue.work_unit_id,
            action="批量确认",
            object_type="争点",
            object_id=issue.id,
            ai_suggestion=f"{issue.title}\n{issue.description}",
            human_revision="人工确认进入法律分析",
            reason=reason,
            tags=["争点识别", "批量确认"],
        )
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    log_event(
        db, case.id, "issues_confirmed_in_batch", "已批量确认 AI 争点", {"count": len(issues)}
    )
    db.commit()
    return current_issues(db, case)


def delete_issue(db: Session, case: models.Case, issue: models.CaseIssue, reason: str) -> None:
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=issue.work_unit_id,
        action="删除",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=issue.title,
        human_revision="已删除",
        reason=reason,
        tags=["争点识别", "删除"],
    )
    title = issue.title
    db.delete(issue)
    db.flush()
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    log_event(db, case.id, "issue_deleted", f"已删除争点：{title}")
    db.commit()
