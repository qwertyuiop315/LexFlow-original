"""案件管理接口：登记信息、工作记录、待办和跟进。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services.cases import management
from ..services.lookup import require_case, require_todo

router = APIRouter()


@router.patch("/cases/{case_id}/management", response_model=schemas.CaseOut)
def update_case_management(
    case_id: int, payload: schemas.CaseManagementUpdate, db: Session = Depends(get_db)
):
    return management.update_case_management(db, require_case(db, case_id), payload)


@router.get("/cases/{case_id}/work-records", response_model=list[schemas.WorkRecordOut])
def list_work_records(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return management.list_work_records(db, case_id)


@router.post("/cases/{case_id}/work-records", response_model=schemas.WorkRecordOut)
def add_work_record(case_id: int, payload: schemas.WorkRecordCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return management.add_work_record(db, case_id, payload)


@router.get("/cases/{case_id}/todos", response_model=list[schemas.TodoOut])
def list_todos(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return management.list_todos(db, case_id)


@router.post("/cases/{case_id}/todos", response_model=schemas.TodoOut)
def add_todo(case_id: int, payload: schemas.TodoCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return management.add_todo(db, case_id, payload)


@router.patch("/todos/{todo_id}", response_model=schemas.TodoOut)
def update_todo(todo_id: int, payload: schemas.TodoUpdate, db: Session = Depends(get_db)):
    return management.set_todo_completed(db, require_todo(db, todo_id), payload.completed)


@router.get("/cases/{case_id}/follow-ups", response_model=list[schemas.FollowUpOut])
def list_follow_ups(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return management.list_follow_ups(db, case_id)


@router.post("/cases/{case_id}/follow-ups", response_model=schemas.FollowUpOut)
def add_follow_up(case_id: int, payload: schemas.FollowUpCreate, db: Session = Depends(get_db)):
    return management.add_follow_up(db, require_case(db, case_id), payload)
