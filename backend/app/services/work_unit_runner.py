"""执行工作单元：按类型分派到事实、争点、分析、报告或旧模板，并落库运行状态与失败原因。

放在 work_units 包之外，是因为它依赖各业务包，而各业务包又依赖 work_units 里的状态函数。
"""

from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..agents.llm_provider import StructuredOutputError
from ..utils import from_json
from .analyses.generation import run_ai_legal_analysis
from .facts.extraction import run_ai_fact_extraction
from .issues.identification import run_ai_issue_identification
from .legacy_labor_templates import execute_template_work_unit, require_legacy_labor_template
from .legal_research import LegalResearchError
from .lookup import require_case, require_case_work_unit
from .reports.generation import generate_legal_report
from .work_units.status import mark_work_unit_failed

logger = logging.getLogger(__name__)


def execute_ai_case_work_unit(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    if unit.code == "fact_extraction":
        return run_ai_fact_extraction(db, case, unit)
    if unit.code == "issue_identification":
        return run_ai_issue_identification(db, case, unit)
    if unit.code.startswith("legal_analysis:"):
        return run_ai_legal_analysis(db, case, unit)
    if unit.code == "legal_analysis_report":
        generate_legal_report(db, case)
        return unit
    raise HTTPException(status_code=400, detail="该 AI 案件工作单元暂不支持直接运行")


def execute_work_unit(db: Session, case: models.Case, unit: models.WorkUnit) -> models.WorkUnit:
    if case.workflow_mode == "ai_case":
        return execute_ai_case_work_unit(db, case, unit)
    return execute_template_work_unit(db, case, unit)


def raise_if_unfinished(unit: models.WorkUnit) -> None:
    """受阻和失败都已落库，这里再翻成对应状态码，界面才能提示下一步或重试。"""
    blocked_payload = from_json(unit.output_json, {})
    blocked = blocked_payload.get("blocked") or {}
    if blocked.get("code"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": str(blocked.get("code")),
                "message": str(blocked.get("message") or "请先完成材料脱敏确认。"),
                "retryable": bool(blocked_payload.get("retryable", True)),
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )
    if unit.status == "失败":
        failure = from_json(unit.output_json, {})
        error = failure.get("error") or {}
        code = str(error.get("code") or "work_unit_failed")
        message = str(error.get("message") or f"{unit.title}未能完成，请重试。")
        retryable = bool(failure.get("retryable", True))
        status_code = (
            409 if code.startswith("REDACTION_") or code == "NO_CONFIRMED_REDACTION" else 502
        )
        raise HTTPException(
            status_code=status_code,
            detail={
                "code": code,
                "message": message,
                "retryable": retryable,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )


def run_work_unit(db: Session, case_id: int, work_unit_id: int) -> models.WorkUnit:
    """执行一个工作单元；先提交「运行中」，让并发请求看得到任务已在进行。"""
    case = require_case(db, case_id)
    unit = require_case_work_unit(db, case_id, work_unit_id)
    if case.workflow_mode != "ai_case":
        require_legacy_labor_template(case)
    if unit.status == "运行中":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "WORK_UNIT_ALREADY_RUNNING",
                "message": f"{unit.title}仍在处理中，请等待当前任务完成。",
                "retryable": True,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )
    if unit.code == "fact_extraction":
        from .facts.reading import guard_direct

        guard_direct(db, case, unit)
    previous_status = unit.status
    unit.status = "运行中"
    db.commit()
    try:
        # Re-read after committing the visible running state. This lets another
        # request (including a browser recovery poll after a proxy timeout)
        # observe that the task is still active instead of inviting a duplicate
        # model call.
        case = require_case(db, case_id)
        unit = require_case_work_unit(db, case_id, work_unit_id)
        execute_work_unit(db, case, unit)
        db.commit()
    except (LegalResearchError, HTTPException):
        # 前置条件不满足时任务并没有真正跑过，恢复原状态，避免留下「运行中」。
        db.rollback()
        unit = require_case_work_unit(db, case_id, work_unit_id)
        unit.status = previous_status
        db.commit()
        raise
    except Exception as error:
        db.rollback()
        case = require_case(db, case_id)
        unit = require_case_work_unit(db, case_id, work_unit_id)
        mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(
                f"{unit.title}发生未预期的服务端错误，请稍后重试。",
                code="work_unit_execution_failed",
                attempts=0,
                retryable=True,
            ),
        )
        db.commit()
        logger.exception(
            "Unexpected work unit failure case_id=%s work_unit_id=%s code=%s",
            case_id,
            work_unit_id,
            unit.code,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "code": "work_unit_execution_failed",
                "message": f"{unit.title}发生未预期的服务端错误，请稍后重试。",
                "retryable": True,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        ) from error
    db.refresh(unit)
    raise_if_unfinished(unit)
    return unit
