"""模型调用审计：读取最近的调用记录，供管理员排查问题。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ... import models


def list_recent_executions(db: Session, *, limit: int) -> list[models.AIExecutionLog]:
    return (
        db.query(models.AIExecutionLog).order_by(models.AIExecutionLog.id.desc()).limit(limit).all()
    )
