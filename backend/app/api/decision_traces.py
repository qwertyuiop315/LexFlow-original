"""决策留痕接口：手工补记一条人工决定，列出案件的全部留痕。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_trace
from ..services import decision_traces
from ..services.lookup import require_case

router = APIRouter()


@router.post("/cases/{case_id}/traces", response_model=schemas.TraceOut)
def add_trace(case_id: int, payload: schemas.TraceCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return serialize_trace(decision_traces.add_trace(db, case_id, payload))


@router.get("/cases/{case_id}/traces", response_model=list[schemas.TraceOut])
def list_traces(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return [serialize_trace(item) for item in decision_traces.list_traces(db, case_id)]
