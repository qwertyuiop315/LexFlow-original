"""案件阶段：把流程状态换算成状态栏用的进度、阻断项和下一步。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ... import models
from ..workflow import WORKFLOW_STEP_ORDER, compute_workflow_state


def describe_case_stage(db: Session, case: models.Case) -> dict:
    ws = compute_workflow_state(db, case)

    step_labels = {
        "case_input": "案件输入",
        "materials": "材料与脱敏",
        "fact_review": "事实确认",
        "issue_review": "争点确认",
        "legal_analysis": "法律分析",
        "report": "报告生成",
    }
    current = ws.current_step
    completed = list(ws.completed_steps)
    order = list(WORKFLOW_STEP_ORDER)
    # remaining steps after current
    rem = order[order.index(current) :] if current in order else [current]
    progress = round(len(completed) / max(len(order), 1) * 100) if order else 0

    next_steps = []
    if ws.next_action:
        next_steps.append({"action": ws.next_action.code, "label": ws.next_action.label})
    blocker_list = [
        {
            "code": b.code.value if hasattr(b.code, "value") else str(b.code),
            "message": b.message,
            "severity": b.severity.value if hasattr(b.severity, "value") else str(b.severity),
        }
        for b in ws.blockers
    ]

    return {
        "case_id": case.id,
        "stage": current,
        "stage_label": step_labels.get(current, current),
        "progress_percent": progress,
        "progress_detail": {
            "current_stage": step_labels.get(current, current),
            "completed_stages": len(completed),
            "total_stages": len(order),
            "remaining_stages": [step_labels.get(s, s) for s in rem],
        },
        "blockers": blocker_list,
        "next_steps": next_steps,
    }
