"""案件接口：新建、列出、回收站、详情和工作台汇总。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services.cases import intake, lifecycle, workspace
from ..services.lookup import require_case, require_case_including_deleted

router = APIRouter()


@router.post("/cases", response_model=schemas.CaseOut)
def create_case(payload: schemas.CaseCreate, db: Session = Depends(get_db)):
    return intake.create_case(db, payload)


@router.post("/ai-cases", response_model=schemas.CaseOut)
def create_ai_case(
    title: str = Form(...),
    claimant: str = Form("待识别"),
    employer: str = Form("待识别"),
    case_type: str = Form("劳动争议"),
    fact_text: str = Form(""),
    claims: str = Form(""),
    defenses: str = Form(""),
    procedural_posture: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    return intake.create_ai_case(
        db,
        title=title,
        claimant=claimant,
        employer=employer,
        case_type=case_type,
        fact_text=fact_text,
        claims=claims,
        defenses=defenses,
        procedural_posture=procedural_posture,
        files=files,
    )


@router.get("/cases", response_model=list[schemas.CaseOut])
def list_cases(db: Session = Depends(get_db)):
    return lifecycle.list_active_cases(db)


@router.get("/cases/overview", response_model=list[schemas.CaseOverviewOut])
def list_case_overviews(
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return lifecycle.list_active_case_overviews(db, limit=limit, offset=offset)


@router.get("/cases/trash", response_model=list[schemas.CaseOut])
def list_deleted_cases(db: Session = Depends(get_db)):
    return lifecycle.list_deleted_cases(db)


@router.delete("/cases/{case_id}", response_model=schemas.CaseLifecycleOut)
def delete_case(case_id: int, db: Session = Depends(get_db)):
    return lifecycle.archive_case(db, require_case(db, case_id))


@router.post("/cases/{case_id}/restore", response_model=schemas.CaseLifecycleOut)
def restore_case(case_id: int, db: Session = Depends(get_db)):
    return lifecycle.restore_case(db, require_case_including_deleted(db, case_id))


@router.delete("/cases/{case_id}/permanent", response_model=dict)
def permanently_delete_case(
    case_id: int,
    payload: schemas.CasePermanentDeleteRequest,
    db: Session = Depends(get_db),
):
    case = require_case_including_deleted(db, case_id)
    lifecycle.permanently_delete_case(db, case, payload.confirmation_title)
    return {"ok": True, "case_id": case_id, "status": "permanently_deleted"}


@router.get("/cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db)):
    return workspace.describe_case(db, require_case(db, case_id))


@router.get("/cases/{case_id}/workspace", response_model=schemas.WorkspaceSchema)
def get_workspace(case_id: int, db: Session = Depends(get_db)):
    with db.no_autoflush:
        return workspace.build_workspace(db, require_case(db, case_id))
