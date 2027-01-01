"""Case-local evidence search. Questions and notes never go in a URL."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import dossier


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases/{case_id}/dossier", tags=["dossier"], dependencies=[Depends(no_store)]
)
REVISION = r"^(?:empty|[0-9a-f]{32})$"


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    revision: str = Field(pattern=REVISION)


class Ask(Edit):
    query: str = Field(min_length=1, max_length=500)


class Review(Edit):
    index: int = Field(ge=0)
    decision: Literal["open", "distinct", "reviewed"]
    note: str = Field(default="", max_length=1000)


@router.get("")
def current(case_id: int, db: Session = Depends(get_db)):
    return dossier.state(db, case_id)


@router.post("/build")
def build(case_id: int, body: Edit, db: Session = Depends(get_db)):
    return dossier.build(db, case_id, body.revision)


@router.post("/ask")
def ask(case_id: int, body: Ask, db: Session = Depends(get_db)):
    return dossier.ask(db, case_id, body.revision, body.query)


@router.post("/review")
def review(case_id: int, body: Review, db: Session = Depends(get_db)):
    return dossier.review(db, case_id, body.revision, body.index, body.decision, body.note)


@router.post("/clear")
def clear(case_id: int, body: Edit, db: Session = Depends(get_db)):
    return dossier.clear(db, case_id, body.revision)


@router.get("/passages/{passage_id}")
def passage(
    case_id: int,
    passage_id: int,
    revision: str = Query(pattern=REVISION),
    db: Session = Depends(get_db),
):
    return dossier.passage(db, case_id, revision, passage_id)


class AgentRequest(Ask):
    mode: Literal["local", "model"] = "local"


@router.post("/agents")
def agents(case_id: int, body: AgentRequest, db: Session = Depends(get_db)):
    return dossier.collaborate(db, case_id, body.revision, body.query, body.mode)


class LearningConsent(Edit):
    enabled: bool
    confirmed: bool


class LearningLabel(Edit):
    report_index: int = Field(ge=0, lt=5)
    finding_index: int = Field(ge=0, lt=12)
    label: Literal["accept", "reject", "correct"] | None


class LearningVersion(Edit):
    version: int = Field(ge=0)


class ForgetSample(Edit):
    id: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.post("/learning/consent")
def learning_consent(case_id: int, body: LearningConsent, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "consent", body)


@router.post("/learning/label")
def learning_label(case_id: int, body: LearningLabel, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "label", body)


@router.post("/learning/forget")
def learning_forget(case_id: int, body: ForgetSample, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "forget", body)


@router.post("/learning/train")
def learning_train(case_id: int, body: Edit, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "train", body)


@router.post("/learning/promote")
def learning_promote(case_id: int, body: LearningVersion, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "promote", body)


@router.post("/learning/rollback")
def learning_rollback(case_id: int, body: LearningVersion, db: Session = Depends(get_db)):
    return dossier.learn(db, case_id, "rollback", body)


class TransferConsent(Edit):
    recipients: list[int] | None = Field(default=None, min_length=1, max_length=8)
    days: int | None = Field(default=None, ge=1, le=365)
    contribute: bool
    receive: bool
    confirmed: bool


class TransferTrain(Edit):
    donors: list[int] = Field(min_length=3, max_length=8)


@router.post("/transfer/consent")
def transfer_consent(case_id: int, body: TransferConsent, db: Session = Depends(get_db)):
    return dossier.transfer(db, case_id, "consent", body)


@router.post("/transfer/train")
def transfer_train(case_id: int, body: TransferTrain, db: Session = Depends(get_db)):
    return dossier.transfer(db, case_id, "train", body)


@router.post("/transfer/promote")
def transfer_promote(case_id: int, body: LearningVersion, db: Session = Depends(get_db)):
    return dossier.transfer(db, case_id, "promote", body)


@router.post("/transfer/clear")
def transfer_clear(case_id: int, body: Edit, db: Session = Depends(get_db)):
    return dossier.transfer(db, case_id, "clear", body)


class EvidenceCheck(Ask):
    passages: list[int] = Field(min_length=1, max_length=4)
    answer: str | None = Field(default=None, min_length=1, max_length=500)


class EvidenceFeedback(EvidenceCheck):
    answer: str = Field(min_length=1, max_length=500)
    confirmed: bool


@router.post("/evidence/search")
def evidence_search(case_id: int, body: Ask, db: Session = Depends(get_db)):
    return dossier.evidence_search(db, case_id, body)


@router.post("/evidence/check")
def evidence_check(case_id: int, body: EvidenceCheck, db: Session = Depends(get_db)):
    return dossier.evidence_check(db, case_id, body)


@router.post("/evidence/feedback")
def evidence_feedback(case_id: int, body: EvidenceFeedback, db: Session = Depends(get_db)):
    return dossier.evidence_check(db, case_id, body, save=True)


@router.post("/evidence/revoke")
def evidence_revoke(case_id: int, body: Edit, db: Session = Depends(get_db)):
    return dossier.evidence_revoke(db, case_id, body.revision)


class EvidenceJoint(Edit):
    passages: list[int] = Field(min_length=2, max_length=4)
    topic: Literal["付款", "交付"]


@router.post("/evidence/joint")
def evidence_joint(case_id: int, body: EvidenceJoint, db: Session = Depends(get_db)):
    return dossier.evidence_joint(db, case_id, body)


class FactSelection(Ask):
    passages: list[int] = Field(min_length=1, max_length=4)


class FactCalculation(FactSelection):
    left: str = Field(pattern=r"^[0-9a-f]{64}$")
    right: str = Field(pattern=r"^[0-9a-f]{64}$")
    operation: Literal["sum", "subtract", "difference"]
    unit: Literal["元", "万元", "亿元", "天", "个月"]
    confirmed: bool


@router.post("/evidence/facts")
def evidence_facts(case_id: int, body: FactSelection, db: Session = Depends(get_db)):
    return dossier.evidence_facts(db, case_id, body)


@router.post("/evidence/calculate")
def evidence_calculate(case_id: int, body: FactCalculation, db: Session = Depends(get_db)):
    return dossier.evidence_facts(db, case_id, body, calculate=True)


class CrossReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pair: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: bool


class GraphSelection(FactSelection):
    cross: CrossReview | None = None


@router.post("/evidence/graph")
def evidence_graph(case_id: int, body: GraphSelection, db: Session = Depends(get_db)):
    return dossier.evidence_graph(db, case_id, body)


class ArgumentSelection(FactSelection):
    roles: dict[str, Literal["support", "oppose", "law"]] = Field(
        default_factory=dict, max_length=40
    )
    draft: str = Field(default="", max_length=4000)
    selection: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


@router.post("/evidence/argument")
def evidence_argument(case_id: int, body: ArgumentSelection, db: Session = Depends(get_db)):
    return dossier.evidence_argument(db, case_id, body)


@router.post("/evidence/layers")
def evidence_layers(case_id: int, body: Ask, db: Session = Depends(get_db)):
    return dossier.evidence_layers(db, case_id, body)
