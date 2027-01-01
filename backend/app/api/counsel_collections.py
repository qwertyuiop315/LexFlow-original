"""Selections are explicit. The server resolves every member under the same case."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import counsel_collections as sets


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/counsel/cases/{case_id}/collections",
    tags=["counsel"],
    dependencies=[Depends(no_store)],
)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    issue_id: int = Field(gt=0)
    previous: int = Field(ge=0)
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")
    evidence_ids: list[Annotated[int, Field(gt=0)]] = Field(max_length=500)
    include_research: bool


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    collections: list[sets.Reference] = Field(min_length=1, max_length=32)


@router.get("")
def overview(case_id: int, db: Session = Depends(get_db)):
    return sets.overview(db, case_id)


@router.post("")
def save(case_id: int, body: Selection, db: Session = Depends(get_db)):
    return sets.save(db, case_id, body)


@router.post("/resolve")
def resolve(case_id: int, body: Resolve, db: Session = Depends(get_db)):
    return sets.resolve(db, case_id, body.collections)
