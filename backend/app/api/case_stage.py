"""案件阶段接口：状态栏用的当前阶段、进度、阻断项和下一步。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.cases.stage import describe_case_stage
from ..services.lookup import require_case

router = APIRouter()


@router.get("/cases/{case_id}/stage", response_model=dict)
def get_case_stage(case_id: int, db: Session = Depends(get_db)):
    """Return actionable workflow stage for the CaseStatusBar contract."""
    return describe_case_stage(db, require_case(db, case_id))
