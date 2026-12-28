import json
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from . import models


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=_json_default)


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    raise TypeError(f"Object of type {value.__class__.__name__} is not JSON serializable")


def from_json(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def split_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def join_tags(tags: list[str] | str | None) -> str:
    if isinstance(tags, str):
        return tags
    return ",".join(tags or [])


def log_event(
    db: Session, case_id: int, event_type: str, message: str, payload: Any = None
) -> models.WorkflowEvent:
    """记一条流程事件，由调用方提交：事件要和它描述的改动一起成功，或一起撤销。"""
    event = models.WorkflowEvent(
        case_id=case_id,
        event_type=event_type,
        message=message,
        payload_json=to_json(payload or {}),
    )
    db.add(event)
    db.flush()
    return event
