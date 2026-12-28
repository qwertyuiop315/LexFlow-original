"""发布法律意见书：核对它引用的分析仍是当前正式版本，防止发布过期结论。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...utils import from_json
from ..versioning import (
    CaseNotFoundError,
    ConcurrentVersionUpdateError,
    compute_analysis_digest,
    publish_report_version,
)
from ..versioning.common import lock_case


def publish_report(
    db: Session, case_id: int, report_id: int, *, operation_id: str, reason: str
) -> schemas.ReportPublishOut:
    try:
        case = lock_case(db, case_id)
        report = db.query(models.AIOutput).filter(models.AIOutput.id == report_id).first()
        if not report:
            raise HTTPException(status_code=404, detail="未找到报告")
        if report.case_id != case.id or report.output_type != "legal_report":
            raise HTTPException(status_code=409, detail="报告不属于当前案件")
        if report.review_status not in {"已接受", "已修改"}:
            raise HTTPException(status_code=409, detail="报告尚未完成审核")
        if case.analysis_version <= 0 or report.analysis_version != case.analysis_version:
            raise HTTPException(status_code=409, detail="报告未绑定当前正式分析版本")

        snapshot = from_json(report.input_snapshot_json, {})
        try:
            snapshot_analysis_version = int(snapshot.get("analysis_version", 0))
            analysis_ids = sorted({int(value) for value in snapshot.get("analysis_ids", [])})
        except (TypeError, ValueError) as error:
            raise HTTPException(status_code=409, detail="报告分析谱系快照无效") from error
        analysis_digest = str(snapshot.get("analysis_digest") or "")
        if (
            snapshot_analysis_version != case.analysis_version
            or not analysis_ids
            or not analysis_digest
        ):
            raise HTTPException(status_code=409, detail="报告分析谱系快照不完整")
        analyses = (
            db.query(models.AIOutput)
            .filter(
                models.AIOutput.case_id == case.id,
                models.AIOutput.id.in_(analysis_ids),
                models.AIOutput.output_type == "legal_analysis",
                models.AIOutput.analysis_version == case.analysis_version,
            )
            .order_by(models.AIOutput.id)
            .all()
        )
        if [output.id for output in analyses] != analysis_ids:
            raise HTTPException(status_code=409, detail="报告引用的分析不属于当前正式版本")
        current_analysis_digest = compute_analysis_digest(db, case.id, analysis_ids)
        if current_analysis_digest != analysis_digest:
            raise HTTPException(status_code=409, detail="报告引用的分析 digest 已过期")

        result = publish_report_version(
            db,
            case.id,
            report_id=report.id,
            reason=reason,
            source="reports_publish",
            operation_id=operation_id,
        )
        db.commit()
        return schemas.ReportPublishOut(
            case_id=result.case_id,
            report_id=result.report_id,
            old_version=result.old_version,
            new_version=result.new_version,
            report_digest=result.report_digest,
            analysis_version=result.analysis_version,
            analysis_digest=result.analysis_digest,
            analysis_ids=list(result.analysis_ids),
            replayed=result.replayed,
        )
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise
