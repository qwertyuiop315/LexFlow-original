"""A saved set freezes identifiers, source directions and versions, never attorney text.

Only reviewed repository matches and histories with an explicit position are
available here. Other evidence remains individually selectable in the workbench.
"""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from ..collection_models import CounselIssueSet
from ..utils import from_json, to_json
from .case_evidence import find_evidence_gaps
from .current_versions import current_issues
from .evidence_cards import digest
from .lookup import require_case
from .software_research import workspace


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: int = Field(gt=0)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


def _options(db, case_id):
    case = require_case(db, case_id)
    issues = workspace.overview(db, case_id)["issues"]
    reviewed = {item["issue_id"] for item in issues}
    matches = find_evidence_gaps(
        db, case_id, reviewed_issues=[i for i in current_issues(db, case) if i.id in reviewed]
    )
    links = {gap["issue_id"]: gap["matches"] for gap in matches}
    result = {}
    for issue in issues:
        iid = issue["issue_id"]
        # Never suggest an unsupported direction or a pending quote.
        choices = sorted(
            [
                {
                    "id": row["artifact_id"],
                    "review_id": row["review_id"],
                    "version": row["version"],
                    "direction": row["direction"],
                    "name": row["name"],
                }
                for row in links.get(iid, [])
                if row["direction"] in {"supports", "refutes"}
            ],
            key=lambda item: item["id"],
        )
        result[iid] = {
            "issue_id": iid,
            "title": issue["title"],
            "basis": digest(
                [
                    case_id,
                    case.material_version,
                    case.fact_version,
                    case.issue_version,
                    issue["basis"],
                    issue["version"],
                    choices,
                ]
            ),
            "choices": choices,
            "research": issue["version"] if issue["selectable"] else None,
            "sources": [
                {
                    "id": s["review_id"],
                    "title": s["title"],
                    "article": s.get("article", ""),
                    "direction": s["direction"],
                }
                for s in issue["sources"]
            ]
            if issue["selectable"]
            else [],
            "pending": len(issue["pending"]),
            "stale_sources": len(issue["stale"]),
        }
    return result


def _snapshot(case_id, issue, previous, ids, law):
    if not ids and not law:
        raise HTTPException(422, "请至少选择一项已复核的证据或法源研究。")
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "不能重复选择同一证据。")
    chosen = set(ids)
    members = [
        {key: row[key] for key in ("id", "review_id", "version", "direction")}
        for row in issue["choices"]
        if row["id"] in chosen
    ]
    if len(members) != len(ids) or (law and not issue["research"]):
        raise HTTPException(409, "选择中含未采纳、已变更或未关联本争点的材料，请刷新后核对。")
    return {
        "case_id": case_id,
        "issue_id": issue["issue_id"],
        "previous": previous,
        "basis": issue["basis"],
        "members": members,
        "research": issue["research"] if law else None,
    }


def _latest(db, case_id):
    latest = {}
    for row in (
        db.query(CounselIssueSet).filter_by(case_id=case_id).order_by(CounselIssueSet.id.desc())
    ):
        latest.setdefault(row.issue_id, row)
    return latest


def _checked(row, issue):
    payload = from_json(row.snapshot, {})
    try:
        if issue and digest(payload) == row.sha256 and payload["basis"] == issue["basis"]:
            expected = _snapshot(
                row.case_id,
                issue,
                row.previous,
                [m["id"] for m in payload["members"]],
                bool(payload["research"]),
            )
            if payload == expected:
                return expected
    except (KeyError, ValueError, TypeError, HTTPException):
        pass
    return None


def overview(db, case_id):
    opts = _options(db, case_id)
    latest = _latest(db, case_id)
    result = []
    for iid, option in opts.items():
        row = latest.get(iid)
        saved = None
        if row:
            current = _checked(row, option)
            saved = {
                "id": row.id,
                "version": row.sha256,
                "created_at": row.created_at.isoformat() + "Z",
                "stale": not bool(current),
                "evidence_ids": [m["id"] for m in current["members"]] if current else [],
                "include_research": bool(current and current["research"]),
            }
        result.append({**option, "saved": saved})
    return {"issues": result, "unavailable": len(set(latest) - opts.keys())}


def save(db, case_id, body):
    issue = _options(db, case_id).get(body.issue_id)
    if not issue or body.basis != issue["basis"]:
        raise HTTPException(409, "争点或复核版本已变化，请刷新后重新核对。")
    prior = _latest(db, case_id).get(body.issue_id)
    if (prior.id if prior else 0) != body.previous:
        raise HTTPException(409, "本争点已有新集合，请刷新后再保存。")
    payload = _snapshot(case_id, issue, body.previous, body.evidence_ids, body.include_research)
    row = CounselIssueSet(
        case_id=case_id,
        issue_id=body.issue_id,
        previous=body.previous,
        snapshot=to_json(payload),
        sha256=digest(payload),
    )
    db.add(row)
    try:
        db.flush()
        ref = {"id": row.id, "version": row.sha256}
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "其他窗口已更新集合，请刷新后再保存。") from exc
    return ref


def resolve(db, case_id, refs):
    if len({ref.id for ref in refs}) != len(refs):
        raise HTTPException(422, "同一集合只能选用一次。")
    opts = _options(db, case_id)
    latest = {row.id: row for row in _latest(db, case_id).values()}
    selections = []
    research = []
    for ref in refs:
        row = latest.get(ref.id)
        current = (
            _checked(row, opts.get(row.issue_id)) if row and row.sha256 == ref.version else None
        )
        if not current:
            raise HTTPException(409, "集合已更新或所引材料需要重核，未导入任何条目。")
        selections.extend(
            {key: item[key] for key in ("id", "review_id", "version")}
            for item in current["members"]
        )
        if current["research"]:
            research.append({"issue_id": row.issue_id, "version": current["research"]})
    if len(selections) > 12 or len(research) > 6:
        raise HTTPException(
            422, "当前起草最多支持 12 项证据和 6 个研究争点，未导入任何条目。请分批选择或缩小集合。"
        )
    if len({s["id"] for s in selections}) != len(selections):
        raise HTTPException(409, "多个集合中的证据重叠，请分别核对。")
    return {"selections": selections, "research": research}
