"""Manually submitted classification only, scoped to the current case."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import improvement


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases/{case_id}/improvement",
    tags=["case-feedback"],
    dependencies=[Depends(no_cache)],
)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^(off|[a-f0-9]{32})$")


class Consent(Request):
    enabled: bool = Field(strict=True)
    confirmed: bool = Field(strict=True)
    scope: Literal["case_fact_feedback"]


class Feedback(Request):
    fact_id: int = Field(strict=True, gt=0)
    fact_version: int = Field(strict=True, ge=0)
    material_version: int = Field(strict=True, ge=0)
    fact_updated_at: datetime
    reason: Literal[
        "incorrect_fact",
        "missing_evidence",
        "wrong_source",
        "evidence_changed",
        "wording",
        "uncertain",
    ]


@router.get("")
def overview(case_id: int, db: Session = Depends(get_db)):
    return improvement.overview(db, case_id)


@router.post("/consent")
def set_consent(case_id: int, body: Consent, db: Session = Depends(get_db)):
    return improvement.set_consent(db, case_id, body)


@router.post("/feedback")
def submit(case_id: int, body: Feedback, db: Session = Depends(get_db)):
    return improvement.submit(db, case_id, body)
