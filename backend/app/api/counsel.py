"""Read-only case adapter for the isolated lawyer workbench."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session, selectinload

from .. import models
from ..database import get_db
from ..services import counsel, origin_archive
from ..services.evidence_cards import edition, verified_base
from ..services.local_vision import VisionError
from ..services.software_comparison import verify
from ..utils import from_json

router = APIRouter(prefix="/counsel", tags=["counsel"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Selection(Input):
    id: int = Field(gt=0)
    review_id: int = Field(gt=0)
    version: str = Field(pattern="^[a-f0-9]{64}$")


class Brief(Input):
    case_id: int = Field(gt=0)
    side: Literal["claimant", "respondent"]
    template: Literal["memo", "letter", "claim", "defense"]
    client: str = Field(min_length=1, max_length=200)
    opponent: str = Field(min_length=1, max_length=200)
    facts: str = Field(min_length=1, max_length=12000)
    goal: str = Field(min_length=1, max_length=1500)
    selections: list[Selection] = Field(max_length=12)

    @model_validator(mode="after")
    def consistency(self):
        if (self.template, self.side) in {("claim", "respondent"), ("defense", "claimant")}:
            raise ValueError("代理立场与文书类型不符")
        if len({entry.id for entry in self.selections}) != len(self.selections):
            raise ValueError("重复选择证据")
        return self


class Draft(Input):
    brief: Brief
    version: str
    approved: Literal[True]


class Edited(Draft):
    text: str = Field(min_length=1, max_length=50000)
    export: bool = False


def adopted(artifact):
    review = max(artifact.reviews, key=lambda item: item.id, default=None)
    if not review or review.decision != "confirmed":
        return None
    payload = from_json(artifact.payload, {})
    selected = payload.get("explanation_reviews", {}).get(str(review.id))
    if not selected:
        return None
    flags = []
    ledger = []
    if artifact.engine == origin_archive.ENGINE:
        if not origin_archive.enabled():
            return None
        base = origin_archive.verify(artifact, payload)
        kind = "origin"
        if any(c["id"] == "A3" for c in base["cards"]):
            flags.append("来源信号存在分歧")
    elif artifact.engine == "os-compare-v1":
        base = verify(artifact, payload)
        kind = "software"
        profiles = payload["software_report"]["profiles"]
        archive = payload["software_report"].get("archaeology", {})
        for profile, history in zip(profiles, archive.get("history", []), strict=False):
            repo = profile.get("github", {}).get("url")
            if repo:
                ledger.extend(f"{repo}/commit/{e['commit']}" for e in history["events"])
                ledger.extend(f"{repo}/{ref['kind']}/{ref['number']}" for ref in history["refs"])
        trace = payload["software_report"].get("lineage", {})
        if trace.get("conflicts"):
            flags.append("相似结构存在参数或常量差异")
        if trace.get("partial"):
            flags.append("来源线索采样不完整")
        if len(profiles) == 2:
            flags.append("尚未提供共同上游")
        if any(item.get("skipped") or item.get("capped") for item in profiles):
            flags.append("部分源码未解析或达到指纹上限")
    else:
        from ..services import forensic_runs, video_comparison

        if payload.get("schema_version") == "lexflow.video-comparison.v1":
            result = video_comparison.read_result(payload["run_id"], verify_originals=True)
            kind = "comparison"
        else:
            result = forensic_runs.get_run(payload["run_id"], verify_original=True)
            kind = "audio" if result["kind"] == "audio" else "visual"
            if result.get("summary", {}).get("band") == "insufficient":
                flags.append("适用样本不足")
            if (result.get("cross_check") or {}).get("opposed_samples"):
                flags.append("模型意见存在分歧")
        base = verified_base(artifact, payload, result)
    explanation = edition(base, selected["tip"])
    if selected["sha256"] != explanation["sha256"] or not base["cards"]:
        return None
    if kind == "origin":
        base = {
            **base,
            "cards": [
                dict(
                    c,
                    support=c["support"]
                    + " 其他解释："
                    + base["reading"]
                    + " 复核建议："
                    + explanation["suggestion"],
                )
                if c["id"] == "A1"
                else c
                for c in base["cards"]
            ],
        }
    return dict(
        id=artifact.id,
        title=artifact.title,
        kind=kind,
        review_id=review.id,
        version=explanation["sha256"],
        result_hash=artifact.derived_sha256,
        cards=base["cards"],
        flags=flags,
        **({"source_links": ledger} if ledger else {}),
    )


def read_case(db, case_id, ids=None):
    case = db.query(models.Case).filter_by(id=case_id, deleted_at=None).first()
    if not case:
        raise HTTPException(404, "案件不存在或已删除。")
    query = (
        db.query(models.EvidenceArtifact)
        .options(selectinload(models.EvidenceArtifact.reviews))
        .filter_by(case_id=case_id, status="confirmed", deleted_at=None)
        .filter(models.EvidenceArtifact.artifact_type.in_(["comparison", "detection"]))
    )
    if ids is not None:
        query = query.filter(models.EvidenceArtifact.id.in_(ids))
    records, unavailable = [], 0
    for artifact in query.order_by(models.EvidenceArtifact.id.desc()):
        try:
            row = adopted(artifact)
        except (VisionError, KeyError, AttributeError, TypeError, ValueError, IndexError, OSError):
            row = None
        if row:
            records.append(row)
        else:
            unavailable += 1
    return {"title": case.title, "records": records, "unavailable": unavailable}


@router.get("/cases/{case_id}")
def context(case_id: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return read_case(db, case_id)


def plan_for(brief, db, expected=None):
    chosen = {entry.id: entry for entry in brief.selections}
    result = read_case(db, brief.case_id, list(chosen))
    records = result["records"]
    if len(records) != len(chosen) or any(
        chosen[row["id"]].review_id != row["review_id"]
        or chosen[row["id"]].version != row["version"]
        for row in records
    ):
        raise HTTPException(409, "证据已变化或无法核验，请重新选择案件和证据。")
    plan = counsel.strategy(brief, records)
    if expected is not None and expected != plan["version"]:
        raise HTTPException(409, "材料或分析版本已变化，请重新生成建议。")
    return plan


@router.post("/advice")
def advice(brief: Brief, db: Session = Depends(get_db)):
    return plan_for(brief, db)


@router.post("/draft")
def draft(body: Draft, db: Session = Depends(get_db)):
    plan = plan_for(body.brief, db, body.version)
    return {"text": counsel.compose(body.brief, plan)}


@router.post("/review")
def review(body: Edited, db: Session = Depends(get_db)):
    plan = plan_for(body.brief, db, body.version)
    check = counsel.inspect(body.text, body.brief.template, plan["records"])
    if body.export and check["status"] != "NEEDS_BUSINESS_REVISION":
        try:
            check["docx"] = counsel.word(plan, body.text, check)
        except ValueError as error:
            raise HTTPException(422, "正文或引用含有 Word 无法写入的字符。") from error
    return check
