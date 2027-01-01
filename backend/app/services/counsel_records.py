"""Separate, case-scoped working copies and an append-only record of public outputs."""

import base64
import json
import re
import unicodedata
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload

from .. import models
from ..utils import to_json
from . import case_evidence, counsel
from .evidence_cards import digest

Hold = models.CounselHold
Release = models.CounselRelease
Event = models.CounselReleaseEvent
PAGE_SIZE = 20


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    previous_id: int = Field(ge=0, strict=True)
    status: Literal["sent", "delivered", "void"]
    operator: str = Field(min_length=1, max_length=80)
    note: str = Field(min_length=1, max_length=500)
    replacement_id: int | None = Field(default=None, gt=0, strict=True)


def _stamp(row):
    return row.created_at.isoformat(timespec="microseconds") + "Z"


def _seal(row, data):
    # Include identity and routing fields so substituting another valid payload
    # (including one from another case) cannot silently change this history.
    if isinstance(row, Event):
        keys = [row.release_id, row.previous_id]
    else:
        keys = [row.title, getattr(row, "docx_sha256", None)]
    return digest([row.__tablename__, row.case_id, row.id, _stamp(row), keys, data])


def _read(row):
    try:
        data = json.loads(row.snapshot)
        if isinstance(data, dict) and row.sha256 == _seal(row, data):
            return data
    except (TypeError, ValueError, AttributeError, RecursionError):
        pass
    raise HTTPException(409, "记录与保存时的摘要不一致，已停止使用。")


def _write(db, row, data, *, check=None):
    row.snapshot = to_json(data)
    row.sha256 = ""
    try:
        db.add(row)
        db.flush()
        row.sha256 = _seal(row, data)
        db.flush()
        if check is not None:
            # Re-read after rendering the Word file and obtaining a write transaction.
            db.expire_all()
            check()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "记录已变化，请刷新后重新核对。") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "未能保存案内记录，本次操作未完成。") from None
    except Exception:
        db.rollback()
        raise


def _get(db, model, case_id, identifier):
    row = db.query(model).filter_by(case_id=case_id, id=identifier).first()
    if not row:
        raise HTTPException(404, "本案中没有这条记录。")
    return row


def _page(items):
    return {"items": items[:PAGE_SIZE], "more": len(items) > PAGE_SIZE}


def _summary(row):
    return {"id": row.id, "title": row.title, "created_at": _stamp(row)}


def _hold_summary(row, data):
    return {**_summary(row), "source_id": data["source_id"], "parent_id": data["parent_id"]}


def holds(db, case_id, before):
    query = db.query(Hold).filter_by(case_id=case_id)
    if before is not None:
        query = query.filter(Hold.id < before)
    items = []
    for row in query.order_by(Hold.id.desc()).limit(PAGE_SIZE + 1):
        try:
            items.append(_hold_summary(row, _read(row)))
        except HTTPException:
            items.append(
                {**_summary(row), "title": "暂存稿校验未通过", "source_id": None, "parent_id": None}
            )
    return _page(items)


def hold(db, case_id, identifier):
    row = _get(db, Hold, case_id, identifier)
    return row, _read(row)


def store_hold(db, case_id, body):
    brief = body.brief
    if brief.case_id != case_id:
        raise HTTPException(409, "暂存稿与所选案件不符。")
    if not body.text.strip():
        raise HTTPException(422, "请填写需要保留的正文。")
    if body.parent_id:
        _, parent = hold(db, case_id, body.parent_id)
        if parent["brief"]["template"] != brief.template:
            raise HTTPException(409, "请选择相同文书类型的暂存稿。")
    # Stale and removed records must not prevent preservation of text. Reject
    # references that positively identify material belonging to another case.
    for model, ids in [
        (models.EvidenceArtifact, [s.id for s in brief.selections]),
        (models.CaseIssue, [s.issue_id for s in brief.research]),
    ]:
        if ids and db.query(model.id).filter(model.id.in_(ids), model.case_id != case_id).first():
            raise HTTPException(409, "暂存稿材料与案件不符。")
    row = Hold(case_id=case_id, title=counsel.FORMATS[brief.template][0])
    data = body.model_dump()
    _write(db, row, data)
    return row, data


def _line_index(text):
    """Number original editor lines and follow attached technical and research rows."""
    index = {}
    evidence = set()
    issue = None
    for number, raw in enumerate(text.split("\n"), 1):
        line = unicodedata.normalize("NFKC", raw).strip()
        if not line or re.match(r"(?:争点\s*#|[一二三四五六]、)", line):
            issue = None
        if not line.startswith(
            ("本项列为", "本项未关联", "技术观测 ", "支持范围 ", "判断边界 ", "复核 #", "核查线索 ")
        ):
            evidence.clear()
        for match in re.finditer(r"(证据|争点)\s*#\s*(\d{1,19})(?!\d)", line):
            if match[1] == "争点":
                key = ("research", int(match[2]))
                if not match.start():
                    issue = key
                index.setdefault(key, set()).add(number)
            else:
                evidence.add(("evidence", int(match[2])))
        if issue:
            index.setdefault(issue, set()).add(number)
        for key in evidence:
            index.setdefault(key, set()).add(number)
    return index


class Current:
    """Resolve current material once per batch. Unavailable is never considered current."""

    def __init__(self, db, case_id, read_case, selected):
        self.db = db
        self.case_id = case_id
        self.read_case = read_case
        self.selected = selected
        self.records = {}
        self.research = {}

    def preload(self, ids):
        missing = set(ids) - self.records.keys()
        if missing:
            rows = self.read_case(self.db, self.case_id, list(missing))["records"]
            self.records.update(dict.fromkeys(missing))
            self.records.update({r["id"]: r for r in rows})

    def evidence_problem(self, ref):
        identifier = ref["id"]
        row = self.records.get(identifier)
        if not row:
            return f"证据 #{identifier} 的复核 #{ref['review_id']} 已撤回、失效或原件不可核验。"
        if row["review_id"] != ref["review_id"] or row["version"] != ref["version"]:
            return f"证据 #{identifier} 的复核 #{ref['review_id']} 已变化，现为复核 #{row['review_id']}。"
        return ""

    def research_problem(self, ref):
        key = ref["issue_id"], ref["version"]
        if key not in self.research:
            from types import SimpleNamespace

            choice = SimpleNamespace(issue_id=key[0], version=key[1])
            try:
                result = self.selected(self.db, self.case_id, [choice])
                ok = len(result) == 1 and (result[0]["issue_id"], result[0]["version"]) == key
            except (HTTPException, ValueError, KeyError, IndexError, TypeError, OSError):
                ok = False
            self.research[key] = ok
        if not self.research[key]:
            return f"争点 #{key[0]} 的材料或法源复核已变化或暂时不可核验。"
        return ""


def assess(current, data, new_brief=None):
    brief = data["brief"]
    current.preload(s["id"] for s in brief["selections"])
    impacts = []
    lines = _line_index(data["text"])
    available = {"selections": [], "research": []}
    for kind, key, field, problem in [
        ("evidence", "selections", "id", current.evidence_problem),
        ("research", "research", "issue_id", current.research_problem),
    ]:
        for ref in brief.get(key, []):
            marked = sorted(lines.pop((kind, ref[field]), set()))
            reason = problem(ref)
            if not reason:
                available[key].append(ref)
                if new_brief is not None and ref not in new_brief.get(key, []):
                    label = "证据" if kind == "evidence" else "争点"
                    reason = f"{label} #{ref[field]} 已从本次选择中移除。"
            if reason:
                impacts.append(
                    {
                        "kind": kind,
                        "id": ref[field],
                        "reason": reason,
                        "lines": marked,
                    }
                )
    # A second hold after rebinding can still contain text referring to
    # material omitted from the new brief. Never silently lose those marks.
    for (kind, identifier), numbers in lines.items():
        label = "证据" if kind == "evidence" else "争点"
        impacts.append(
            {
                "kind": kind,
                "id": identifier,
                "reason": f"正文仍有未选用的{label} #{identifier}，请核对后替换或移除。",
                "lines": sorted(numbers),
            }
        )
    return {"changes": [i["reason"] for i in impacts], "impacts": impacts, "available": available}


def hold_detail(current, row, data):
    return {**_hold_summary(row, data), **data, **assess(current, data)}


def _references(db, case_id, plan):
    """Record structured references, never infer IDs from free-form lawyer text."""
    evidence = {
        r["id"]: {
            **{k: r[k] for k in ("id", "title", "review_id", "version")},
            "direct": True,
            "issue_ids": [],
        }
        for r in plan["records"]
    }
    # Directly selected evidence can be associated with an issue even when
    # the lawyer chose not to cite the issue's legal research. Freeze only
    # the issue in the exact review that was used, never a later assignment.
    if evidence:
        artifact = models.EvidenceArtifact
        rows = db.query(artifact.id, artifact.payload).filter(
            artifact.case_id == case_id,
            artifact.id.in_(evidence),
            artifact.engine.in_(["repository-match-v1", "repository-history-v1"]),
        )
        for identifier, payload in rows:
            ref = evidence[identifier]
            selected = json.loads(payload)["explanation_reviews"][str(ref["review_id"])]
            if issue := selected.get("issue"):
                ref["issue_ids"].append(issue["id"])
    research = []
    for block in plan.get("research_blocks", []):
        research.append(
            {
                **{k: block[k] for k in ("issue_id", "title", "version")},
                "sources": [
                    {
                        k: s[k]
                        for k in (
                            "id",
                            "title",
                            "article",
                            "version",
                            "sha256",
                            "review_id",
                            "direction",
                            "start",
                            "end",
                        )
                    }
                    for s in block["sources"]
                ],
            }
        )
    if research:
        issues = (
            db.query(models.CaseIssue)
            .filter_by(case_id=case_id)
            .filter(models.CaseIssue.id.in_([r["issue_id"] for r in research]))
            .all()
        )
        # Include reviewed S27/S28 material underlying the research, even if
        # the user did not separately quote its technical numbers in the body.
        for gap in case_evidence.find_evidence_gaps(db, case_id, reviewed_issues=issues):
            for link in gap["matches"]:
                identifier = link["artifact_id"]
                ref = evidence.setdefault(
                    identifier,
                    {
                        "id": identifier,
                        "title": link["name"],
                        "review_id": link["review_id"],
                        "version": link["version"],
                        "direct": False,
                        "issue_ids": [],
                    },
                )
                if (ref["review_id"], ref["version"]) != (link["review_id"], link["version"]):
                    raise HTTPException(409, "引用材料已更新，请重新核验。")
                if gap["issue_id"] not in ref["issue_ids"]:
                    ref["issue_ids"].append(gap["issue_id"])
    return {"evidence": list(evidence.values()), "research": research}


def record_output(db, case_id, plan, public, docx, check):
    binary = base64.b64decode(docx, validate=True)
    row = Release(case_id=case_id, title=plan["title"], docx_sha256=sha256(binary).hexdigest())
    data = {
        "text": public["preview"],
        "text_sha256": sha256(public["preview"].encode("utf-8")).hexdigest(),
        "plan_version": plan["version"],
        "preview_digest": public["digest"],
        **_references(db, case_id, plan),
    }
    _write(db, row, data, check=check)
    return {**_summary(row), "docx_sha256": row.docx_sha256}


def _events(row):
    events = []
    previous = 0
    for event in sorted(row.events, key=lambda e: e.id):
        if (
            event.previous_id != previous
            or event.case_id != row.case_id
            or event.release_id != row.id
        ):
            raise HTTPException(409, "出稿登记顺序异常，请核对原记录。")
        events.append({"id": event.id, "created_at": _stamp(event), **_read(event)})
        previous = event.id
    return events


def _release_summary(current, row, data, events):
    changes = []
    for ref in data["evidence"]:
        if problem := current.evidence_problem(ref):
            changes.append(problem)
    for ref in data["research"]:
        if problem := current.research_problem(ref):
            changes.append(problem)
    return {
        **_summary(row),
        "docx_sha256": row.docx_sha256,
        "affected": bool(changes),
        "changes": changes,
        "damaged": False,
        # A late report of sending must not reverse a recorded delivery.
        "status": max(
            (e["status"] for e in events),
            key=("sent", "delivered", "void").index,
            default="generated",
        ),
        "last_event_id": events[-1]["id"] if events else 0,
    }


def release_detail(current, identifier):
    row = _get(current.db, Release, current.case_id, identifier)
    data = _read(row)
    events = _events(row)
    current.preload(ref["id"] for ref in data["evidence"])
    return {**_release_summary(current, row, data, events), **data, "events": events}


def _matches(data, evidence_id, review_id, issue_id, source_id, source_review_id):
    if (evidence_id is not None or review_id is not None) and not any(
        (evidence_id is None or e["id"] == evidence_id)
        and (review_id is None or e["review_id"] == review_id)
        for e in data["evidence"]
    ):
        return False
    if source_id is not None or source_review_id is not None:
        return any(
            (issue_id is None or r["issue_id"] == issue_id)
            and any(
                (source_id is None or s["id"] == source_id)
                and (source_review_id is None or s["review_id"] == source_review_id)
                for s in r["sources"]
            )
            for r in data["research"]
        )
    if issue_id is not None:
        return any(r["issue_id"] == issue_id for r in data["research"]) or any(
            issue_id in e["issue_ids"] for e in data["evidence"]
        )
    return True


def releases(
    current,
    before,
    evidence_id,
    review_id,
    issue_id,
    source_id,
    source_review_id,
    affected,
    docx_sha256,
):
    query = (
        current.db.query(Release)
        .options(selectinload(Release.events))
        .filter_by(case_id=current.case_id)
    )
    if docx_sha256:
        query = query.filter_by(docx_sha256=docx_sha256.lower())
    items = []
    filters = (evidence_id, review_id, issue_id, source_id, source_review_id)
    # Seek by ID *after* applying each page of dependency filters. Only hydrate
    # originals for matching candidates and reuse verification within the request.
    while True:
        page = query if before is None else query.filter(Release.id < before)
        rows = page.order_by(Release.id.desc()).limit(PAGE_SIZE + 1).all()
        matches = []
        for row in rows:
            try:
                data = _read(row)
                if _matches(data, *filters):
                    matches.append((row, data, _events(row)))
            except HTTPException:
                if not any(filters):
                    matches.append((row, None, []))
        current.preload(e["id"] for _, data, _ in matches if data for e in data["evidence"])
        for row, data, events in matches:
            if data:
                item = _release_summary(current, row, data, events)
            else:
                item = {
                    **_summary(row),
                    "title": "出稿记录校验未通过",
                    "docx_sha256": "",
                    "damaged": True,
                    "affected": True,
                    "changes": ["记录损坏，无法核实。"],
                    "last_event_id": 0,
                    "status": "generated",
                }
            if affected is None or item["affected"] == affected:
                items.append(item)
                if len(items) > PAGE_SIZE:
                    return _page(items)
        if len(rows) <= PAGE_SIZE:
            return _page(items)
        before = rows[-1].id


def register(current, identifier, body):
    db = current.db
    release = release_detail(current, identifier)
    if release["status"] == "void" or body.previous_id != release["last_event_id"]:
        raise HTTPException(409, "出稿已作废或登记已更新，请刷新后核对。")
    if body.replacement_id is not None:
        if body.status != "void" or body.replacement_id == identifier:
            raise HTTPException(422, "仅在作废时可选本案的另一份出稿作为替代。")
        replacement = release_detail(current, body.replacement_id)
        if replacement["status"] == "void" or replacement["affected"]:
            raise HTTPException(409, "替代稿已作废或有待核对的引用。")
    row = Event(case_id=current.case_id, release_id=identifier, previous_id=body.previous_id)
    _write(db, row, body.model_dump())
    db.expire_all()
    return release_detail(current, identifier)
