"""Local, reviewed S28 observations. Only saved traces may be used as input."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services.repository_index import evolution, matches
from ..services.repository_index import history_evidence as he
from .repository_index import _private_history, _trace_slot, errors
from .repository_matches import Review, local_source_db
from .software_comparison import check_case, require_local

router = APIRouter(
    prefix="/software-comparisons/cases/{case_id}/histories",
    tags=["repository-index"],
    dependencies=[Depends(require_local), Depends(_private_history)],
)


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: evolution.Key
    position: int = Field(ge=0, lt=evolution.MAX_HITS, strict=True)


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index_id: str = Field(pattern="^[a-f0-9]{32}$")
    sha: evolution.Digest
    selected: list[Pick] = Field(min_length=1, max_length=he.MAX_PAIRS)
    retained: bool = Field(False, strict=True)


class Decision(Review):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    previous: int = Field(ge=0, strict=True)
    checked: list[Annotated[int, Field(ge=0, lt=he.MAX_PAIRS, strict=True)]] = Field(
        default_factory=list, max_length=he.MAX_PAIRS
    )


def require_item(case_id: int, artifact_id: int, db: Session = Depends(get_db)):
    check_case(db, case_id)
    item = he.rows_for(db, case_id).filter_by(id=artifact_id).first()
    if not item:
        raise HTTPException(404, "本案未找到该演变记录")
    return item


@router.get("")
def listing(case_id: int, db: Session = Depends(get_db)):
    check_case(db, case_id)
    items = []
    invalid = []
    for item in he.rows_for(db, case_id).order_by(models.EvidenceArtifact.id.desc()):
        try:
            items.append(he.render(db, item))
        except (ValueError, KeyError, TypeError, IndexError, OSError):
            invalid.append(item.id)
    issues = db.query(models.CaseIssue).filter_by(case_id=case_id, status="人工确认").all()
    return {
        "items": items,
        "invalid": invalid,
        "issues": [{"id": i.id, "title": i.title, "key": matches.issue_key(i)} for i in issues],
    }


@router.post("")
def freeze(case_id: int, body: Create, db: Session = Depends(get_db)):
    check_case(db, case_id)
    if body.retained:
        local_source_db(db)
    with _trace_slot():
        return he.render(db, he.add(db, case_id, body))


@router.post("/{artifact_id}/reviews")
def decide(body: Decision, item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        he.decision(db, item, body)
        return he.render(db, item)


@router.get("/{artifact_id}/originals/{position}")
def preview(position: int, item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        return he.preview(db, item, position)


@router.post("/{artifact_id}/recheck")
def recheck(
    files: list[UploadFile] = File(...),
    restore: bool = Form(False),
    item=Depends(require_item),
    db: Session = Depends(get_db),
):
    if restore:
        local_source_db(db)
    with errors():
        return he.recheck(db, item, files, restore)


@router.get("/{artifact_id}/report")
def report(item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        return he.render(db, item)


@router.get("/{artifact_id}/public")
def statement(response: Response, item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        response.headers["Content-Disposition"] = 'attachment; filename="LexFlow-S28.json"'
        return he.public(db, item)
