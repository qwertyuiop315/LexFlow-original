"""交付：律师一次确认整套分析，发布分析版本并形成待复核的意见书草稿。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...utils import log_event
from ..current_versions import analysis_is_stale, current_analysis_outputs
from ..decision_traces import record_human_trace
from ..reports.generation import generate_legal_report
from ..versioning import CaseNotFoundError, ConcurrentVersionUpdateError, publish_analysis_version
from ..versioning.common import lock_case
from ..work_units.provisioning import sync_analysis_units
from ..work_units.status import reconcile_ai_case_workflow


def deliver_analysis_and_report(
    db: Session, case_id: int, *, operation_id: str, reason: str
) -> models.AIOutput:
    """分析版本先提交，再生成意见书：生成失败时已确认的分析不会丢，用同一操作编号重试即可。"""
    try:
        case = lock_case(db, case_id)
        if case.workflow_mode != "ai_case":
            raise HTTPException(status_code=400, detail="该入口仅用于辅助分析案件")
        units = sync_analysis_units(db, case)
        current_outputs = current_analysis_outputs(db, case)
        outputs_by_unit = {output.work_unit_id: output for output in current_outputs}
        missing_issue_ids = [
            unit.parent_issue_id for unit in units if unit.id not in outputs_by_unit
        ]
        if missing_issue_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_SET_INCOMPLETE",
                    "message": "仍有争点尚未形成分析草稿。",
                    "issue_ids": missing_issue_ids,
                },
            )
        outputs = [outputs_by_unit[unit.id] for unit in units]
        unreviewable_ids = [
            output.id
            for output in outputs
            if output.review_status not in {"待复核", "已接受", "已修改"}
        ]
        if unreviewable_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_REVIEW_REQUIRED",
                    "message": "部分分析已驳回或等待补充材料，不能批量确认。",
                    "analysis_ids": unreviewable_ids,
                },
            )
        stale_outputs = [output for output in outputs if analysis_is_stale(db, case, output)]
        if stale_outputs:
            titles = "；".join(output.title for output in stale_outputs)
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_STALE",
                    "message": f"以下分析的依据已经更新，请逐项重新形成后再确认。{titles}",
                    "analysis_ids": [output.id for output in stale_outputs],
                },
            )

        for output in outputs:
            unit = next(item for item in units if item.id == output.work_unit_id)
            if output.review_status == "待复核":
                output.review_status = "已接受"
                unit.status = "已批准"
                record_human_trace(
                    db,
                    case_id=case.id,
                    work_unit_id=output.work_unit_id,
                    ai_output_id=output.id,
                    action="批量接受并形成意见书",
                    object_type="AI输出",
                    object_id=output.id,
                    ai_suggestion=output.content,
                    human_revision=output.content,
                    reason=reason,
                    tags=["分析意见", "批量确认", "意见书形成"],
                )

        analysis_ids = sorted(output.id for output in outputs)
        publish_result = publish_analysis_version(
            db,
            case.id,
            analysis_ids=analysis_ids,
            reason=reason,
            source="analysis_delivery",
            operation_id=operation_id,
        )
        reconcile_ai_case_workflow(db, case)
        db.commit()

        if publish_result.replayed:
            existing_report = (
                db.query(models.AIOutput)
                .filter(
                    models.AIOutput.case_id == case.id,
                    models.AIOutput.output_type == "legal_report",
                    models.AIOutput.analysis_version == case.analysis_version,
                    models.AIOutput.fact_version == case.fact_version,
                    models.AIOutput.issue_version == case.issue_version,
                )
                .order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc())
                .first()
            )
            if existing_report:
                return existing_report

        report = generate_legal_report(db, case)
        log_event(
            db,
            case.id,
            "analysis_delivery_completed",
            "已确认完整分析集并形成法律意见书草稿",
            {
                "operation_id": operation_id,
                "analysis_ids": analysis_ids,
                "analysis_version": case.analysis_version,
                "report_id": report.id,
            },
        )
        db.commit()
        db.refresh(report)
        return report
    except HTTPException:
        db.rollback()
        raise
    except (CaseNotFoundError, ConcurrentVersionUpdateError, ValueError) as error:
        db.rollback()
        status_code = 404 if isinstance(error, CaseNotFoundError) else 409
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise
