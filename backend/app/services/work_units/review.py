"""工作单元的人工复核：批准或退回，并同步关联的法律分析。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...clock import utc_now
from ...utils import from_json, log_event
from ..current_versions import latest_unit_output, require_current_analysis_output
from ..decision_traces import record_human_trace
from .status import reconcile_ai_case_workflow


def review_work_unit(
    db: Session, case: models.Case, unit: models.WorkUnit, payload: schemas.WorkUnitReview
) -> models.WorkUnit:
    ai_output = None
    if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        ai_output = latest_unit_output(db, unit, "legal_analysis")
        if not ai_output:
            raise HTTPException(status_code=400, detail="请先运行当前争点的法律分析")
        require_current_analysis_output(db, case, ai_output)
        ai_output.review_status = "已接受" if payload.action == "批准" else "已驳回"
    unit.status = "已批准" if payload.action == "批准" else "需修改"
    unit.reviewer = payload.reviewer
    unit.reviewed_at = utc_now()
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=unit.id,
        action=payload.action,
        object_type="WorkUnit",
        object_id=unit.id,
        ai_output_id=ai_output.id if ai_output else None,
        ai_suggestion=ai_output.content
        if ai_output
        else from_json(unit.output_json, {}).get("summary", unit.title),
        human_revision=unit.status,
        reason=payload.reason,
        tags=["工作单元", payload.action],
    )
    reconcile_ai_case_workflow(db, case)
    log_event(db, case.id, "work_unit_reviewed", f"人工复核：{unit.title} {unit.status}")
    db.commit()
    db.refresh(unit)
    return unit
