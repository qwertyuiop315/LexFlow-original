"""案件历史接口：流程事件、版本历史和推理记录，只读。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_workflow_event
from ..services.lookup import require_case
from ..services.version_history import (
    get_reasoning_trace,
    get_version_history,
    list_workflow_events,
)

router = APIRouter()


@router.get("/cases/{case_id}/workflow/events", response_model=list[schemas.WorkflowEventOut])
def workflow_events(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return [serialize_workflow_event(item) for item in list_workflow_events(db, case_id)]


@router.get(
    "/cases/{case_id}/version-history",
    response_model=schemas.VersionHistoryPage,
)
def version_history(
    case_id: int,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    db: Session = Depends(get_db),
):
    with db.no_autoflush:
        case = require_case(db, case_id)
        return get_version_history(db, case, page=page, page_size=page_size)


@router.get(
    "/cases/{case_id}/reasoning-trace",
    response_model=schemas.ReasoningTracePage,
)
def reasoning_trace(
    case_id: int,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    db: Session = Depends(get_db),
):
    with db.no_autoflush:
        case = require_case(db, case_id)
        return get_reasoning_trace(db, case, page=page, page_size=page_size)
