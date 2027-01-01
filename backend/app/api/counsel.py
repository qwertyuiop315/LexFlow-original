"""Lawyer workbench. Drafts are opt-in, successful public outputs are recorded."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_serializer,
    model_validator,
)
from sqlalchemy.orm import Session, selectinload

from .. import models
from ..database import get_db
from ..services import counsel, counsel_facts, counsel_records, counsel_release, origin_archive
from ..services.evidence_cards import digest, edition, verified_base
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


class ResearchSelection(Input):
    issue_id: int = Field(gt=0)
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
    research: list[ResearchSelection] = Field(default_factory=list, max_length=6)
    # No preference from an older client preserves memo-only technical quotes.
    trace_software: bool | None = None

    @model_validator(mode="after")
    def consistency(self):
        if (self.template, self.side) in {("claim", "respondent"), ("defense", "claimant")}:
            raise ValueError("代理立场与文书类型不符")
        if len({entry.id for entry in self.selections}) != len(self.selections):
            raise ValueError("重复选择证据")
        if len({entry.issue_id for entry in self.research}) != len(self.research):
            raise ValueError("重复选择争点研究")
        return self

    @model_serializer(mode="wrap")
    def _snapshot(self, serialize):
        # P2 analysis IDs and immutable snapshots predate this optional input.
        data = serialize(self)
        if not self.research:
            data.pop("research", None)
        return data


class Draft(Input):
    brief: Brief
    version: str
    approved: Literal[True]


class Manuscript(Draft):
    # Preserve leading blank lines so line numbers match the lawyer's editor.
    model_config = ConfigDict(str_strip_whitespace=False)
    text: str = Field(min_length=1, max_length=50000)


class Edited(Manuscript):
    export: bool = False


class SaveDraft(Manuscript):
    source_id: int | None = Field(None, gt=0)


class Release(Manuscript):
    confirmed: Literal[True]
    preview_digest: str = Field(pattern="^[a-f0-9]{64}$")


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
    locations = {}
    history = None
    if artifact.engine == origin_archive.ENGINE:
        if not origin_archive.enabled():
            return None
        base = origin_archive.verify(artifact, payload)
        kind = "origin"
        if any(c["id"] == "A3" for c in base["cards"]):
            flags.append("来源信号存在分歧")
    elif artifact.engine == "repository-match-v1":
        from ..services.repository_index.matches import locations_for
        from ..services.repository_index.matches import verify as verify_match

        base = verify_match(artifact, payload)
        kind = "software"
        locations = locations_for(payload)
        flags.append("仅限已复核的选定函数区间")
    elif artifact.engine == "repository-history-v1":
        from ..services.repository_index import history_evidence

        base = history_evidence.verify(artifact, payload)
        kind = "software"
        history = counsel_facts.history_scope(payload, selected)
        locations = history_evidence.locations_for(payload)
    elif artifact.engine == "os-compare-v1":
        base = verify(artifact, payload)
        kind = "software"
        locations = counsel_facts.source_metadata(payload["software_report"])
        profiles = payload["software_report"]["profiles"]
        archive = payload["software_report"].get("archaeology", {})
        for profile, timeline in zip(profiles, archive.get("history", []), strict=False):
            repo = profile.get("github", {}).get("url")
            if repo:
                ledger.extend(f"{repo}/commit/{e['commit']}" for e in timeline["events"])
                ledger.extend(f"{repo}/{ref['kind']}/{ref['number']}" for ref in timeline["refs"])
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
        **({"locations": locations} if locations else {}),
        **({"history_evidence": history} if history else {}),
        **({"source_links": ledger} if ledger else {}),
    )


def active_case(db, case_id):
    case = db.query(models.Case).filter_by(id=case_id, deleted_at=None).first()
    if not case:
        raise HTTPException(404, "案件不存在或已删除。")
    return case


def read_case(db, case_id, ids=None):
    case = active_case(db, case_id)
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
    return {**read_case(db, case_id), "history": _history(db, case_id)}


def _selected_research(db, case_id, choices):
    from ..services.software_research.workspace import selected

    return selected(db, case_id, choices)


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
    research = []
    if brief.research:
        research = _selected_research(db, brief.case_id, brief.research)
        expected_issues = {item.issue_id: item.version for item in brief.research}
        if (
            len(research) != len(expected_issues)
            or {item["issue_id"]: item["version"] for item in research} != expected_issues
        ):
            raise HTTPException(409, "争点研究版本已变化，请重新选择本案已采纳的研究。")
    plan = counsel.strategy(brief, records, research)
    if expected is not None and expected != plan["version"]:
        raise HTTPException(409, "材料或分析版本已变化，请重新生成建议。")
    return plan


@router.post("/advice")
def advice(brief: Brief, db: Session = Depends(get_db)):
    return plan_for(brief, db)


@router.post("/draft")
def draft(body: Draft, db: Session = Depends(get_db)):
    plan = plan_for(body.brief, db, body.version)
    text = counsel.compose(body.brief, plan)
    if len(text) > 50000:
        raise HTTPException(422, "初稿超过 50000 字，请减少选择的研究或证据，再分批起草。")
    return {"text": text}


def _history_private(db, plan):
    """Check copies of private metadata without returning those values in advice."""
    ids = {row["id"] for row in plan["records"] if row.get("history_evidence")}
    ids.update(
        ref["artifact_id"]
        for block in plan.get("research_blocks", [])
        for ref in block.get("history_refs", [])
    )
    if not ids:
        return
    for row in db.query(models.EvidenceArtifact).filter(models.EvidenceArtifact.id.in_(ids)):
        payload = from_json(row.payload, {})
        report = payload["repository_history"]
        yield row.title
        yield report["title"]
        for adoption in payload["explanation_reviews"].values():
            if issue := adoption.get("issue"):
                yield issue["title"]
        for version in report.get("versions", []):
            yield version.get("reference")
            yield version.get("label")
        for item in (report["anchor"], *report["hits"]):
            for field in ("batch", "path", "name"):
                yield item.get(field)
        for decision in row.reviews:
            yield decision.reviewer
            yield decision.note


@router.post("/review")
def review(body: Edited, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    plan = plan_for(body.brief, db, body.version)
    check = counsel.inspect(
        body.text, body.brief.template, plan["records"], plan.get("research_blocks", [])
    )
    check["external"] = counsel_release.preview(
        plan, body.text, check, body.brief.template, _history_private(db, plan)
    )
    if body.export and check["status"] != "NEEDS_BUSINESS_REVISION":
        try:
            check["docx"] = counsel.word(plan, body.text, check)
        except ValueError as error:
            raise HTTPException(422, "正文或引用含有 Word 无法写入的字符。") from error
    return check


@router.post("/release")
def release(body: Release, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    plan = plan_for(body.brief, db, body.version)
    check = counsel.inspect(
        body.text, body.brief.template, plan["records"], plan.get("research_blocks", [])
    )
    public = counsel_release.preview(
        plan, body.text, check, body.brief.template, _history_private(db, plan)
    )
    if not public["ready"] or body.preview_digest != public["digest"]:
        raise HTTPException(409, "当前正文未通过对外检查或已变化，请重新检查并确认预览。")
    try:
        docx = counsel.external_word(plan["title"], public["preview"])
    except ValueError as error:
        raise HTTPException(422, "正文含有 Word 无法写入的字符。") from error

    record = counsel_records.record_output(
        db, body.brief.case_id, plan, public, docx, lambda: plan_for(body.brief, db, body.version)
    )
    return {"docx": docx, "release": record}


def _summary(row):
    return {
        "id": row.id,
        "title": row.title,
        "source_id": row.source_id,
        "created_at": row.created_at.isoformat() + "Z",
    }


def _history(db, case_id, before=None):
    version = models.CounselDraft
    query = db.query(version.id, version.title, version.source_id, version.created_at).filter(
        version.case_id == case_id
    )
    if before is not None:
        query = query.filter(version.id < before)
    rows = query.order_by(version.id.desc()).limit(21).all()
    return {"items": [_summary(row) for row in rows[:20]], "more": len(rows) > 20}


@router.get("/cases/{case_id}/drafts")
def history(
    case_id: int, response: Response, before: int | None = None, db: Session = Depends(get_db)
):
    response.headers["Cache-Control"] = "no-store"
    active_case(db, case_id)
    return _history(db, case_id, before)


def _saved(db, case_id, draft_id):
    row = db.query(models.CounselDraft).filter_by(case_id=case_id, id=draft_id).first()
    if not row:
        raise HTTPException(404, "本案没有该初稿版本。")
    try:
        body = SaveDraft.model_validate_json(row.snapshot)
    except ValidationError:
        raise HTTPException(409, "初稿版本内容损坏，无法恢复。") from None
    if row.sha256 != digest(body.model_dump()) or body.brief.case_id != case_id:
        raise HTTPException(409, "初稿版本与保存记录不符，无法恢复。")
    return body


@router.post("/drafts")
def save(body: SaveDraft, db: Session = Depends(get_db)):
    plan = plan_for(body.brief, db, body.version)
    if not body.text.strip():
        raise HTTPException(422, "请填写正文后再保存。")
    case_id = body.brief.case_id
    if body.source_id is not None:
        parent = _saved(db, case_id, body.source_id)
        if parent.version != body.version:
            raise HTTPException(409, "来源初稿与当前委托或证据版本不符。")
    row = models.CounselDraft(
        case_id=case_id,
        source_id=body.source_id,
        title=plan["title"],
        snapshot=body.model_dump_json(),
        sha256=digest(body.model_dump()),
    )
    db.add(row)
    db.commit()
    return _summary(row)


@router.get("/cases/{case_id}/drafts/{draft_id}")
def restore(case_id: int, draft_id: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    active_case(db, case_id)
    body = _saved(db, case_id, draft_id)
    plan = plan_for(body.brief, db, body.version)
    # The snapshot never restores an approval for an external export.
    return {"brief": body.brief, "plan": plan, "text": body.text}


@router.get("/cases/{case_id}/drafts/{draft_id}/preview")
def historical_text(case_id: int, draft_id: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    active_case(db, case_id)
    body = _saved(db, case_id, draft_id)
    return {"text": body.text}


class HoldInput(Input):
    # A working copy never carries approval or an external preview token.
    model_config = ConfigDict(str_strip_whitespace=False)
    brief: Brief
    text: str = Field(min_length=1, max_length=50000)
    version: str = Field(pattern="^[a-f0-9]{64}$")
    source_id: int | None = Field(default=None, gt=0)
    parent_id: int | None = Field(default=None, gt=0)


class Rebind(Input):
    brief: Brief


def _current(case_id: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    active_case(db, case_id)
    return counsel_records.Current(db, case_id, read_case, _selected_research)


@router.get("/cases/{case_id}/holds")
def holds(before: int | None = Query(None, gt=0), current=Depends(_current)):
    return counsel_records.holds(current.db, current.case_id, before)


@router.post("/cases/{case_id}/holds")
def save_hold(body: HoldInput, current=Depends(_current)):
    if body.source_id:
        source = _saved(current.db, current.case_id, body.source_id)
        if source.version != body.version or source.brief != body.brief:
            raise HTTPException(409, "来源初稿与暂存稿的原始材料不符。")
    row, data = counsel_records.store_hold(current.db, current.case_id, body)
    return counsel_records.hold_detail(current, row, data)


@router.post("/cases/{case_id}/drafts/{draft_id}/hold")
def hold_draft(draft_id: int, current=Depends(_current)):
    source = _saved(current.db, current.case_id, draft_id)
    body = HoldInput(
        brief=source.brief, text=source.text, version=source.version, source_id=draft_id
    )
    row, data = counsel_records.store_hold(current.db, current.case_id, body)
    return counsel_records.hold_detail(current, row, data)


@router.get("/cases/{case_id}/holds/{hold_id}")
def read_hold(hold_id: int, current=Depends(_current)):
    row, data = counsel_records.hold(current.db, current.case_id, hold_id)
    return counsel_records.hold_detail(current, row, data)


@router.post("/cases/{case_id}/holds/{hold_id}/rebind")
def rebind(hold_id: int, body: Rebind, current=Depends(_current)):
    _, data = counsel_records.hold(current.db, current.case_id, hold_id)
    if body.brief.case_id != current.case_id or body.brief.template != data["brief"]["template"]:
        raise HTTPException(409, "请在原案件中使用同一文书类型重新核对。")
    plan = plan_for(body.brief, current.db)
    suggested = counsel.compose(body.brief, plan)
    if len(suggested) > 50000:
        raise HTTPException(422, "更新后的参考稿超过 50000 字，请减少材料后重试。")
    assessment = counsel_records.assess(current, data, body.brief.model_dump())
    return {
        "plan": plan,
        "text": data["text"],
        "suggested": suggested,
        "hold_id": hold_id,
        "changes": assessment["changes"],
        "impacts": assessment["impacts"],
    }


@router.get("/cases/{case_id}/releases")
def releases(
    before: int | None = Query(None, gt=0),
    evidence_id: int | None = Query(None, gt=0),
    review_id: int | None = Query(None, gt=0),
    issue_id: int | None = Query(None, gt=0),
    source_id: str | None = Query(None, min_length=1, max_length=255),
    source_review_id: int | None = Query(None, gt=0),
    affected: bool | None = None,
    docx_sha256: str | None = Query(None, pattern="^[a-fA-F0-9]{64}$"),
    current=Depends(_current),
):
    return counsel_records.releases(
        current,
        before,
        evidence_id,
        review_id,
        issue_id,
        source_id,
        source_review_id,
        affected,
        docx_sha256,
    )


@router.get("/cases/{case_id}/releases/{release_id}")
def release_detail(release_id: int, current=Depends(_current)):
    return counsel_records.release_detail(current, release_id)


@router.post("/cases/{case_id}/releases/{release_id}/events")
def register_release(
    release_id: int, body: counsel_records.Registration, current=Depends(_current)
):
    return counsel_records.register(current, release_id, body)
