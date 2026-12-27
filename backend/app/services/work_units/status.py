"""工作单元状态维护：失败、等待脱敏、脱敏后恢复，以及按复核结果重算整体状态。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ... import models
from ...agents.llm_provider import StructuredOutputError
from ...utils import from_json, log_event, to_json
from ..current_versions import current_analysis_outputs, facts_are_confirmed, issues_are_confirmed
from ..redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material

REDACTION_PREREQUISITE_CODES = {
    "NO_CONFIRMED_REDACTION",
    "REDACTION_NOT_REVIEWED",
    "REDACTION_SOURCE_VERSION_MISMATCH",
    "REDACTION_STALE",
}


def mark_work_unit_failed(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    error: StructuredOutputError,
    *,
    input_snapshot: dict | None = None,
) -> models.WorkUnit:
    unit.status = "失败"
    snapshot = dict(input_snapshot or {})
    snapshot.setdefault("material_version", case.material_version)
    snapshot.setdefault("fact_version", case.fact_version)
    snapshot.setdefault("issue_version", case.issue_version)
    payload = {
        "error": {"code": error.code, "message": str(error), "attempts": error.attempts},
        "retryable": getattr(error, "retryable", True),
        "input_snapshot": snapshot,
    }
    unit.output_json = to_json(payload)
    log_event(
        db,
        case.id,
        "structured_ai_failed",
        f"{unit.title} 执行失败，可重新运行",
        {"work_unit_id": unit.id, "code": error.code},
    )
    return unit


def mark_redaction_input_blocked(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    error: RedactionInputRequiredError,
) -> models.WorkUnit:
    if unit.code != "fact_extraction" or error.code not in REDACTION_PREREQUISITE_CODES:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(str(error), code=error.code, attempts=0),
            input_snapshot={
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        )
    # Missing redaction review is an expected workflow prerequisite, not an AI
    # execution failure. Keeping it out of the failed state prevents a task
    # created before redaction confirmation from poisoning every later material
    # version. The blocked payload remains auditable and the run endpoint still
    # returns an actionable 409 response to premature callers.
    unit.status = "待处理"
    unit.output_json = to_json(
        {
            "blocked": {"code": error.code, "message": str(error), "attempts": 0},
            "retryable": True,
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        }
    )
    log_event(
        db,
        case.id,
        "fact_extraction_blocked",
        "事实整理正在等待脱敏版本确认",
        {"work_unit_id": unit.id, "code": error.code},
    )
    return unit


def work_unit_redaction_prerequisite_code(unit: models.WorkUnit) -> str:
    payload = from_json(unit.output_json, {})
    if payload.get("waiting_for") == "redaction_confirmation":
        return "REDACTION_NOT_REVIEWED"
    detail = payload.get("blocked") or payload.get("error") or {}
    code = str(detail.get("code") or "")
    return code if code in REDACTION_PREREQUISITE_CODES else ""


def recover_fact_unit_after_redaction(db: Session, case: models.Case) -> bool:
    """Make a historically blocked fact task runnable once redaction is safe."""
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "fact_extraction",
        )
        .first()
    )
    if not unit or not work_unit_redaction_prerequisite_code(unit):
        return False
    try:
        confirmed_redacted_material(db, case)
    except RedactionInputRequiredError:
        return False
    previous = from_json(unit.output_json, {})
    unit.status = "需重新生成"
    unit.output_json = to_json(
        {
            "ready": True,
            "reason": "redaction_confirmed",
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
            "previous_block": previous.get("blocked") or previous.get("error"),
        }
    )
    log_event(
        db,
        case.id,
        "fact_extraction_ready",
        "脱敏版本已确认，事实整理任务可以开始",
        {"work_unit_id": unit.id, "material_version": case.material_version},
    )
    return True


def reconcile_ai_case_workflow(db: Session, case: models.Case) -> dict:
    """Keep aggregate work-unit states aligned with reviewed child records.

    Earlier versions updated facts, issues, and AI outputs without updating the
    corresponding work unit. Reconciliation also repairs those existing cases
    whenever their workspace is loaded.
    """
    if case.workflow_mode != "ai_case":
        return {
            "facts_confirmed": False,
            "issues_confirmed": False,
            "approved_analysis_count": 0,
            "analysis_count": 0,
            "report_ready": False,
            "report_current": False,
        }

    facts_confirmed = facts_are_confirmed(db, case)
    issues_confirmed = issues_are_confirmed(db, case)
    units = db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).all()
    fact_unit = next((item for item in units if item.code == "fact_extraction"), None)
    issue_unit = next((item for item in units if item.code == "issue_identification"), None)
    # Self-heal cases created by older releases, where an expected redaction
    # prerequisite was persisted as a permanent fact-extraction failure.
    if fact_unit and work_unit_redaction_prerequisite_code(fact_unit):
        recover_fact_unit_after_redaction(db, case)
    if fact_unit and facts_confirmed and fact_unit.status in {"待人工复核", "待处理", "失败"}:
        fact_unit.status = "已完成"
    if issue_unit and issues_confirmed and issue_unit.status in {"待人工复核", "待处理", "失败"}:
        issue_unit.status = "已完成"

    outputs = current_analysis_outputs(db, case)
    outputs_by_unit = {item.work_unit_id: item for item in outputs}
    approved_statuses = {"已接受", "已修改"}
    for unit in units:
        if not unit.code.startswith("legal_analysis:"):
            continue
        output = outputs_by_unit.get(unit.id)
        if not output:
            continue
        if output.review_status in approved_statuses:
            unit.status = "已批准"
        elif output.review_status == "待复核":
            unit.status = "待人工复核"
        elif output.review_status == "已驳回":
            unit.status = "需修改"

    approved_count = sum(item.review_status in approved_statuses for item in outputs)
    approved_ids = {item.id for item in outputs if item.review_status in approved_statuses}
    latest_report = (
        db.query(models.AIOutput)
        .filter(
            models.AIOutput.case_id == case.id,
            models.AIOutput.output_type == "legal_report",
            models.AIOutput.fact_version == case.fact_version,
            models.AIOutput.issue_version == case.issue_version,
        )
        .order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc())
        .first()
    )
    report_analysis_ids = (
        set(from_json(latest_report.input_snapshot_json, {}).get("analysis_ids", []))
        if latest_report
        else set()
    )
    report_current = bool(
        approved_ids
        and latest_report
        and latest_report.report_version > 0
        and report_analysis_ids == approved_ids
    )
    report_unit = next((item for item in units if item.code == "legal_analysis_report"), None)
    if report_unit and latest_report:
        if latest_report.review_status not in approved_statuses:
            report_unit.status = "待人工复核"
        elif report_current:
            report_unit.status = "已完成"
        else:
            report_unit.status = "待发布" if latest_report.report_version <= 0 else "需重新生成"
    return {
        "facts_confirmed": facts_confirmed,
        "issues_confirmed": issues_confirmed,
        "approved_analysis_count": approved_count,
        "analysis_count": len(outputs),
        "report_ready": facts_confirmed and issues_confirmed and approved_count > 0,
        "report_current": report_current,
    }
