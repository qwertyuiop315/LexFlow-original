"""人工复核 AI 产出：接受、修改、驳回，或补充材料后重新生成；也支持整批确认分析。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..utils import log_event
from .analyses.generation import run_ai_legal_analysis
from .current_versions import current_analysis_outputs, require_current_analysis_output
from .decision_traces import record_human_trace, reviewed_output_content
from .legacy_labor_templates import create_structured_output
from .work_unit_runner import execute_work_unit, raise_if_unfinished
from .work_units.status import reconcile_ai_case_workflow


def _regenerate_with_supplement(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit | None,
    output: models.AIOutput,
    payload: schemas.AIReview,
) -> models.AIOutput:
    if not unit:
        raise HTTPException(status_code=400, detail="该输出未关联工作单元，无法重新分析")
    output.review_status = "待补充材料"
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=unit.id,
        ai_output_id=output.id,
        action=payload.action,
        object_type="AI输出",
        object_id=output.id,
        ai_suggestion=output.content,
        human_revision=payload.supplementary_material or "待补充材料",
        reason=payload.reason,
        tags=["AI复核", "补充材料"],
    )
    if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        run_ai_legal_analysis(db, case, unit, payload.supplementary_material)
        # 失败时只是把任务标为失败，不会抛错；存下来再报出去，否则旧分析会被当成新的返回。
        if unit.status == "失败":
            db.commit()
            raise_if_unfinished(unit)
        new_output = (
            db.query(models.AIOutput).filter(models.AIOutput.id == unit.ai_output_id).first()
        )
    elif output.output_type == "draft":
        execute_work_unit(db, case, unit)
        new_output = (
            db.query(models.AIOutput).filter(models.AIOutput.id == unit.ai_output_id).first()
        )
    else:
        new_output = create_structured_output(
            db, case, unit, "AI 补充材料后重新分析", payload.supplementary_material
        )
        unit.ai_output_id = new_output.id
    unit.status = "待人工复核"
    log_event(db, case.id, "analysis_regenerated", "已根据补充材料重新生成结构化分析")
    db.commit()
    if not new_output:
        raise HTTPException(status_code=500, detail="重新生成 AI 输出失败")
    db.refresh(new_output)
    return new_output


def review_ai_output(
    db: Session, case: models.Case, output: models.AIOutput, payload: schemas.AIReview
) -> models.AIOutput:
    unit = None
    if output.output_type == "legal_analysis":
        unit = require_current_analysis_output(db, case, output)
    if payload.action == "接受" and output.review_status == "已接受":
        if unit:
            unit.status = "已批准"
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return output
    if payload.action == "驳回" and output.review_status == "已驳回":
        if unit:
            unit.status = "需修改"
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return output
    if payload.action == "接受":
        output.review_status = "已接受"
        human_revision = reviewed_output_content(db, output)
    elif payload.action == "修改":
        if not payload.human_revision.strip():
            raise HTTPException(status_code=400, detail="修改 AI 内容时需要填写人工版本")
        output.review_status = "已修改"
        human_revision = payload.human_revision
    elif payload.action == "驳回":
        output.review_status = "已驳回"
        human_revision = "已驳回该 AI 输出"
    elif payload.action == "补充材料后重新分析":
        unit = (
            unit
            or db.query(models.WorkUnit).filter(models.WorkUnit.id == output.work_unit_id).first()
        )
        return _regenerate_with_supplement(db, case, unit, output, payload)
    else:
        raise HTTPException(status_code=400, detail="不支持的 AI 复核操作")

    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=output.work_unit_id,
        action=payload.action,
        object_type="AI输出",
        object_id=output.id,
        ai_output_id=output.id,
        ai_suggestion=output.content,
        human_revision=human_revision,
        reason=payload.reason,
        tags=["AI复核", payload.action],
    )
    unit = (
        unit or db.query(models.WorkUnit).filter(models.WorkUnit.id == output.work_unit_id).first()
    )
    if unit and case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        unit.status = "已批准" if payload.action in {"接受", "修改"} else "需修改"
    reconcile_ai_case_workflow(db, case)
    log_event(
        db, case.id, "ai_output_reviewed", f"AI 输出已{payload.action}", {"output_id": output.id}
    )
    db.commit()
    db.refresh(output)
    return output


def confirm_all_analyses(db: Session, case: models.Case, reason: str) -> list[models.AIOutput]:
    units = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    )
    current_outputs = current_analysis_outputs(db, case)

    pending = [output for output in current_outputs if output.review_status == "待复核"]
    for output in pending:
        output.review_status = "已接受"
        unit = next((item for item in units if item.id == output.work_unit_id), None)
        if unit:
            unit.status = "已批准"
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=output.work_unit_id,
            ai_output_id=output.id,
            action="批量接受",
            object_type="AI输出",
            object_id=output.id,
            ai_suggestion=output.content,
            human_revision=output.content,
            reason=reason,
            tags=["AI复核", "批量确认"],
        )
    if pending:
        log_event(
            db,
            case.id,
            "analyses_confirmed_in_batch",
            "已批量接受当前版本法律分析",
            {"count": len(pending)},
        )
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return current_outputs
