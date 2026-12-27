"""发布法律分析集：逐项核对归属、输入版本和复核状态，全部合格才推进版本。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ..legal_reasoning.context_builder import analysis_reasoning_is_stale
from ..legal_research.service import analysis_research_is_stale
from ..versioning import CaseNotFoundError, ConcurrentVersionUpdateError, publish_analysis_version
from ..versioning.common import lock_case


def publish_analyses(
    db: Session, case_id: int, *, analysis_ids: list[int], operation_id: str, reason: str
) -> schemas.AnalysisPublishOut:
    try:
        case = lock_case(db, case_id)
        if case.fact_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已发布事实版本")
        if case.issue_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已发布争点版本")

        outputs = (
            db.query(models.AIOutput)
            .filter(models.AIOutput.id.in_(analysis_ids))
            .order_by(models.AIOutput.id)
            .all()
        )
        found_ids = {output.id for output in outputs}
        missing_ids = sorted(set(analysis_ids) - found_ids)
        if missing_ids:
            raise HTTPException(
                status_code=404,
                detail={"message": "部分分析输出不存在", "analysis_ids": missing_ids},
            )
        wrong_case_ids = [output.id for output in outputs if output.case_id != case.id]
        if wrong_case_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析不属于当前案件", "analysis_ids": wrong_case_ids},
            )
        wrong_type_ids = [output.id for output in outputs if output.output_type != "legal_analysis"]
        if wrong_type_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "只能发布法律分析输出", "analysis_ids": wrong_type_ids},
            )
        stale_ids = [
            output.id
            for output in outputs
            if output.material_version != case.material_version
            or output.fact_version != case.fact_version
            or output.issue_version != case.issue_version
            or analysis_research_is_stale(db, output, case)
            or analysis_reasoning_is_stale(db, output, case)
        ]
        if stale_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析的输入版本已过期", "analysis_ids": stale_ids},
            )
        unreviewed_ids = [
            output.id for output in outputs if output.review_status not in {"已接受", "已修改"}
        ]
        if unreviewed_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析尚未完成审核", "analysis_ids": unreviewed_ids},
            )

        result = publish_analysis_version(
            db,
            case.id,
            analysis_ids=analysis_ids,
            reason=reason,
            source="analyses_publish",
            operation_id=operation_id,
        )
        db.commit()
        return schemas.AnalysisPublishOut(
            case_id=result.case_id,
            old_version=result.old_version,
            new_version=result.new_version,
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
