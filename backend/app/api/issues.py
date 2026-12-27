"""争点接口：列出、新增、修改、确认与删除，采用与发布争点版本。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_issue
from ..services.current_versions import current_issues
from ..services.issues import publishing, review
from ..services.lookup import require_case, require_issue_and_case
from .deps import IdempotencyKey, require_operation

router = APIRouter()


@router.get("/cases/{case_id}/issues", response_model=list[schemas.IssueOut])
def list_issues(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return [serialize_issue(item) for item in current_issues(db, case)]


@router.post("/cases/{case_id}/issues", response_model=schemas.IssueOut)
def add_issue(case_id: int, payload: schemas.IssueCreate, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return serialize_issue(review.add_issue(db, case, payload))


@router.patch("/issues/{issue_id}", response_model=schemas.IssueOut)
def update_issue(issue_id: int, payload: schemas.IssueUpdate, db: Session = Depends(get_db)):
    issue, case = require_issue_and_case(db, issue_id)
    return serialize_issue(review.update_issue(db, case, issue, payload))


@router.post("/issues/{issue_id}/action", response_model=schemas.IssueOut)
def issue_action(issue_id: int, payload: schemas.IssueAction, db: Session = Depends(get_db)):
    issue, case = require_issue_and_case(db, issue_id)
    return serialize_issue(review.apply_issue_action(db, case, issue, payload))


@router.post("/cases/{case_id}/issues/confirm-all", response_model=list[schemas.IssueOut])
def confirm_all_issues(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return [serialize_issue(item) for item in review.confirm_all_issues(db, case, payload.reason)]


@router.delete("/issues/{issue_id}")
def delete_issue(issue_id: int, payload: schemas.IssueAction, db: Session = Depends(get_db)):
    issue, case = require_issue_and_case(db, issue_id)
    review.delete_issue(db, case, issue, payload.reason)
    return {"message": "争点已删除"}


@router.post("/cases/{case_id}/issues/adopt", response_model=schemas.IssuePublishOut)
def adopt_issues(
    case_id: int,
    payload: schemas.IssuePublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    """Atomically adopt the reviewed issue draft and advance its formal version."""
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    return publishing.adopt_issues(db, case_id, operation_id=operation_id, reason=reason)


@router.post("/cases/{case_id}/issues/publish", response_model=schemas.IssuePublishOut)
def publish_issues(
    case_id: int,
    payload: schemas.IssuePublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: IdempotencyKey = None,
):
    operation_id, reason = require_operation(payload.operation_id, payload.reason, idempotency_key)
    return publishing.publish_issues(db, case_id, operation_id=operation_id, reason=reason)
