"""One bounded POST per checkpoint. Never retain a DB lock during inference."""

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.facts import reading


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases/{case_id}/work-units/{unit_id}/reading",
    tags=["reading"],
    dependencies=[Depends(no_store)],
)


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    limit: int = Field(default=6000, ge=512, le=10000)


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    max_tokens: int = Field(ge=1, le=2_000_000_000)
    max_calls: int = Field(ge=1, le=100_000)


class Start(Options, Budget):
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get("")
def current(case_id: int, unit_id: int, db: Session = Depends(get_db)):
    return {"run": reading.latest(db, case_id, unit_id)}


@router.post("/plan")
def plan(case_id: int, unit_id: int, body: Options, db: Session = Depends(get_db)):
    return reading.preview(db, case_id, unit_id, body.limit)[0]


@router.post("/start")
def start(case_id: int, unit_id: int, body: Start, db: Session = Depends(get_db)):
    return reading.start(db, case_id, unit_id, body)


@router.post("/{run_id}/step")
def step(case_id: int, unit_id: int, run_id: int, db: Session = Depends(get_db)):
    return reading.step(db, case_id, unit_id, run_id)


@router.post("/{run_id}/pause")
def pause(case_id: int, unit_id: int, run_id: int, db: Session = Depends(get_db)):
    return reading.control(db, case_id, unit_id, run_id, "pause")


@router.post("/{run_id}/resume")
def resume(case_id: int, unit_id: int, run_id: int, body: Budget, db: Session = Depends(get_db)):
    return reading.control(db, case_id, unit_id, run_id, "resume", body)


@router.post("/{run_id}/cancel")
def cancel(case_id: int, unit_id: int, run_id: int, db: Session = Depends(get_db)):
    return reading.control(db, case_id, unit_id, run_id, "cancel")
