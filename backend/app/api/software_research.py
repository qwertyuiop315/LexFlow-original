"""Queries are local and transient. Explicit human decisions are case records."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.software_research import workspace


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases/{case_id}/software-research",
    tags=["issue-research"],
    dependencies=[Depends(no_cache)],
)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    basis: str = Field(pattern="^[a-f0-9]{64}$")
    cutoff: date | None = None


class Search(Request):
    query: str = Field(min_length=1, max_length=500)


class Review(Request):
    source_id: str = Field(min_length=1, max_length=160)
    query: str = Field(default="", max_length=500)
    version_key: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    previous: int = Field(ge=0)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, gt=0)
    reviewer: str = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=1000)
    direction: Literal["supports", "refutes", "pending", "withdrawn"]
    confirmed: bool = Field(default=False, strict=True)


@router.get("")
def overview(case_id: int, db: Session = Depends(get_db)):
    return workspace.overview(db, case_id)


@router.post("/{issue_id}/search")
def search(case_id: int, issue_id: int, body: Search, db: Session = Depends(get_db)):
    return workspace.search(db, case_id, issue_id, body)


@router.post("/{issue_id}/reviews")
def review(case_id: int, issue_id: int, body: Review, db: Session = Depends(get_db)):
    return workspace.decide(db, case_id, issue_id, body)
