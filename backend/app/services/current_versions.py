"""案件当前有效的事实、争点与产出：只认当前版本，过期内容不进入后续步骤。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from .legal_reasoning.context_builder import analysis_reasoning_is_stale
from .legal_research.service import analysis_research_is_stale


def current_facts(db: Session, case: models.Case) -> list[models.CaseFact]:
    query = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id)
    if case.workflow_mode == "ai_case":
        query = query.filter(models.CaseFact.fact_version == case.fact_version)
    return query.order_by(models.CaseFact.created_at.asc()).all()


def current_issues(db: Session, case: models.Case) -> list[models.CaseIssue]:
    query = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id)
    if case.workflow_mode == "ai_case":
        query = query.filter(models.CaseIssue.issue_version == case.issue_version)
    return query.order_by(models.CaseIssue.created_at.asc()).all()


def facts_are_confirmed(db: Session, case: models.Case) -> bool:
    facts = current_facts(db, case)
    return (
        bool(facts)
        and all(item.status in {"已确认", "已驳回"} for item in facts)
        and any(item.status == "已确认" for item in facts)
    )


def issues_are_confirmed(db: Session, case: models.Case) -> bool:
    issues = current_issues(db, case)
    reviewed_statuses = {"人工确认", "分析中", "已完成"}
    return (
        bool(issues)
        and all(item.status in reviewed_statuses for item in issues)
        and any(item.status in reviewed_statuses for item in issues)
    )


def validate_related_fact_ids(case: models.Case, values: list[str], db: Session) -> list[str]:
    available = {str(item.id) for item in current_facts(db, case) if item.status != "已驳回"}
    normalized = [str(value).strip() for value in values if str(value).strip()]
    invalid = [value for value in normalized if value not in available]
    if invalid:
        raise HTTPException(
            status_code=400, detail=f"关联事实 ID 不存在或已驳回：{', '.join(invalid)}"
        )
    return list(dict.fromkeys(normalized))


def latest_unit_output(
    db: Session,
    unit: models.WorkUnit,
    output_type=None,
):
    query = db.query(models.AIOutput).filter(models.AIOutput.work_unit_id == unit.id)
    if output_type:
        query = query.filter(models.AIOutput.output_type == output_type)
    return query.order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc()).first()


def next_output_version(db: Session, unit: models.WorkUnit) -> int:
    latest = (
        db.query(models.AIOutput.version)
        .filter(models.AIOutput.work_unit_id == unit.id)
        .order_by(models.AIOutput.version.desc())
        .first()
    )
    return (latest[0] if latest else 0) + 1


def current_analysis_outputs(
    db: Session,
    case: models.Case,
    *,
    analysis_version: int | None = None,
) -> list[models.AIOutput]:
    """Return the latest current-version legal analysis for each confirmed issue."""
    issue_ids = {
        item.id
        for item in current_issues(db, case)
        if item.status in {"人工确认", "分析中", "已完成"}
    }
    if not issue_ids:
        return []
    units = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    )
    outputs: list[models.AIOutput] = []
    for unit in units:
        if unit.parent_issue_id not in issue_ids:
            continue
        query = db.query(models.AIOutput).filter(
            models.AIOutput.work_unit_id == unit.id,
            models.AIOutput.output_type == "legal_analysis",
            models.AIOutput.fact_version == case.fact_version,
            models.AIOutput.issue_version == case.issue_version,
        )
        if analysis_version is not None:
            query = query.filter(
                models.AIOutput.material_version == case.material_version,
                models.AIOutput.analysis_version == analysis_version,
            )
        output = query.order_by(models.AIOutput.version.desc()).first()
        if output:
            outputs.append(output)
    return outputs


def analysis_is_stale(db: Session, case: models.Case, output: models.AIOutput) -> bool:
    """分析形成以后，它依据的材料、事实、争点、法规或法律推理有没有变过。"""
    return (
        output.material_version != case.material_version
        or output.fact_version != case.fact_version
        or output.issue_version != case.issue_version
        or analysis_research_is_stale(db, output, case)
        or analysis_reasoning_is_stale(db, output, case)
    )


def require_current_analysis_output(
    db: Session,
    case: models.Case,
    output: models.AIOutput,
) -> models.WorkUnit:
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.id == output.work_unit_id,
            models.WorkUnit.case_id == case.id,
        )
        .first()
    )
    if not unit or not unit.code.startswith("legal_analysis:"):
        raise HTTPException(status_code=400, detail="该输出未关联逐项法律分析任务")
    latest = latest_unit_output(db, unit, "legal_analysis")
    if not latest or latest.id != output.id:
        raise HTTPException(
            status_code=409, detail="该分析已成为历史版本，请切换到最新版本后再复核"
        )
    if output.fact_version != case.fact_version or output.issue_version != case.issue_version:
        raise HTTPException(
            status_code=409, detail="事实或争点已更新，请重新运行该项法律分析后再复核"
        )
    if analysis_research_is_stale(db, output, case):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_RESEARCH_RUN_STALE",
                "message": "法律研究版本或 adopted citations 已变化，请重新运行分析",
            },
        )
    if analysis_reasoning_is_stale(db, output, case):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_REASONING_CONTEXT_STALE",
                "message": "法律推理版本或律师修订内容已变化，请重新运行分析",
            },
        )
    current_issue_ids = {
        item.id
        for item in current_issues(db, case)
        if item.status in {"人工确认", "分析中", "已完成"}
    }
    if unit.parent_issue_id not in current_issue_ids:
        raise HTTPException(
            status_code=409, detail="关联争点已更新，请重新加载案件并运行当前争点分析"
        )
    return unit
