"""人工决策留痕：记下谁对什么做了什么决定、为什么，并取回人工修订后的文本。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models, schemas
from ..agents.decision_trace import create_trace
from ..utils import join_tags, log_event


def record_human_trace(
    db: Session,
    *,
    case_id: int,
    action: str,
    object_type: str,
    object_id: int | None,
    ai_suggestion: str,
    human_revision: str,
    reason: str,
    work_unit_id: int | None = None,
    ai_output_id: int | None = None,
    tags: list[str] | None = None,
) -> models.DecisionTrace:
    trace = models.DecisionTrace(
        case_id=case_id,
        ai_suggestion=ai_suggestion or "无 AI 原始建议",
        human_revision=human_revision or "未形成替代文本",
        revision_reason=reason,
        tags=join_tags(tags or [object_type, action]),
        work_unit_id=work_unit_id,
        ai_output_id=ai_output_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
    )
    db.add(trace)
    db.flush()
    return trace


def reviewed_output_content(db: Session, output: models.AIOutput) -> str:
    trace = (
        db.query(models.DecisionTrace)
        .filter(
            models.DecisionTrace.ai_output_id == output.id,
            models.DecisionTrace.action == "修改",
        )
        .order_by(models.DecisionTrace.created_at.desc(), models.DecisionTrace.id.desc())
        .first()
    )
    return trace.human_revision if trace else output.content


def add_trace(db: Session, case_id: int, payload: schemas.TraceCreate) -> models.DecisionTrace:
    trace = create_trace(
        db,
        case_id=case_id,
        ai_output_id=payload.ai_output_id,
        ai_suggestion=payload.ai_suggestion,
        human_revision=payload.human_revision,
        revision_reason=payload.revision_reason,
        tags=payload.tags,
    )
    log_event(
        db, case_id, "decision_trace_created", "已记录人工修改与决策原因", {"trace_id": trace.id}
    )
    db.commit()
    db.refresh(trace)
    return trace


def list_traces(db: Session, case_id: int) -> list[models.DecisionTrace]:
    return (
        db.query(models.DecisionTrace)
        .filter(models.DecisionTrace.case_id == case_id)
        .order_by(models.DecisionTrace.created_at.desc())
        .all()
    )
