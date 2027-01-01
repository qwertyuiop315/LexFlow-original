"""Only the server can freeze a verified, versioned repository match."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services.repository_index import catalog, fingerprints, matches, store
from ..utils import from_json
from .repository_index import errors
from .software_comparison import check_case, require_local

router = APIRouter(
    prefix="/software-comparisons/cases/{case_id}/matches",
    tags=["repository-index"],
    dependencies=[Depends(require_local)],
)


class Freeze(BaseModel):
    index_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    query: int = Field(gt=0, le=2**63 - 1)
    position: int = Field(ge=0, le=9)
    retained: bool = Field(False, strict=True)


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    previous: int = Field(ge=0)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=1, max_length=2000)
    reason: Literal["expression", "common", "upstream", "independent", "unknown"]
    decision: Literal["confirmed", "rejected", "needs_more"]
    issue_id: int | None = None
    issue_key: str | None = None
    direction: Literal["supports", "refutes", "pending"] = "pending"


def require_item(case_id: int, artifact_id: int, db: Session = Depends(get_db)):
    check_case(db, case_id)
    item = matches.rows_for(db, case_id).filter_by(id=artifact_id).first()
    if not item:
        raise HTTPException(404, "未找到该案的区间证据")
    return item


@router.get("")
def listing(case_id: int, db: Session = Depends(get_db)):
    check_case(db, case_id)
    rows = []
    invalid = []
    for item in matches.rows_for(db, case_id).order_by(models.EvidenceArtifact.id.desc()):
        try:
            rows.append(matches.render(db, item))
        except (KeyError, ValueError, TypeError, IndexError, OSError):
            invalid.append(item.id)
    issues = db.query(models.CaseIssue).filter_by(case_id=case_id, status="人工确认").all()
    return {
        "items": rows,
        "invalid": invalid,
        "issues": [{"id": i.id, "title": i.title, "key": matches.issue_key(i)} for i in issues],
    }


def local_source_db(db):
    if db.get_bind().dialect.name != "sqlite":
        raise HTTPException(422, "独立留存源码仅支持本机 SQLite 工作区")


@router.post("")
def freeze(case_id: int, body: Freeze, db: Session = Depends(get_db)):
    check_case(db, case_id)
    if body.retained:
        local_source_db(db)
    with errors():
        idx = store.Repository(catalog.root(db), case_id, body.index_id)
        item = matches.add(db, case_id, idx, body.query, body.position, body.retained)
        return matches.render(db, item)


@router.post("/{artifact_id}/reviews")
def decide(body: Review, item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        matches.decision(db, item, body)
        return matches.render(db, item)


@router.get("/{artifact_id}/originals")
def inspect(item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        r = matches.report_of(item, from_json(item.payload, {}))
        return matches.reproduce(r, matches.originals(db, item, r))


@router.post("/{artifact_id}/recheck")
def recheck(
    left: UploadFile = File(...),
    right: UploadFile = File(...),
    restore: bool = Form(False),
    item=Depends(require_item),
    db: Session = Depends(get_db),
):
    with errors():
        r = matches.report_of(item, from_json(item.payload, {}))
        pair = tuple(f.file.read(fingerprints.MAX_BYTES + 1) for f in (left, right))
        result = matches.reproduce(r, pair)
        if restore:
            local_source_db(db)
            if not r["retained"]:
                raise HTTPException(409, "原归档未授权独立留存源码")
            db.query(models.RepositoryMatchSource).filter_by(artifact_id=item.id).delete()
            matches.save_bytes(db, item, pair)
            db.commit()
        return result


@router.get("/{artifact_id}/report")
def report(item=Depends(require_item), db: Session = Depends(get_db)):
    with errors():
        return matches.render(db, item)
