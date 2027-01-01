"""Issue-scoped legal research. Only reviewed, unchanged excerpts may reach a draft."""

from datetime import date
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from ... import models
from ...utils import from_json, log_event, to_json
from .. import case_evidence
from ..current_versions import current_facts, current_issues
from ..evidence_cards import digest
from ..lookup import require_case
from ..repository_index.matches import issue_key
from . import corpus, ranking

Decision = models.ResearchDecision
ACTIVE = {"supports", "refutes"}
REVIEWED = {"人工确认", "分析中", "已完成"}


def _conflict(message):
    raise HTTPException(409, message)


def _library():
    try:
        data = corpus.passages()
        if not data:
            raise ValueError()
        return {item["id"]: item for item in data}
    except (ValueError, OSError, TypeError, KeyError) as exc:
        raise HTTPException(503, "本机法源库未通过完整性检查，暂停检索和引用。") from exc


def _original(p):
    # Retrieval scores and suggested spans are not part of the official version.
    return {k: v for k, v in p.items() if k not in {"score", "start", "end", "excerpt", "keywords"}}


def _intact(chosen, current):
    return (
        current is not None
        and _original(chosen) == _original(current)
        and sha256(current["text"].encode()).hexdigest() == chosen["sha256"]
        and 0 <= chosen["start"] < chosen["end"] <= len(current["text"])
        and chosen["excerpt"] == current["text"][chosen["start"] : chosen["end"]]
    )


def _context(case, issue, facts, gap, evidence):
    ids = {str(i) for i in from_json(issue.related_fact_ids, [])}
    legacy = {t for t in from_json(issue.related_facts, []) if isinstance(t, str)}
    links = [
        [f.id, f.human_fact or f.ai_fact, f.fact_version, f.source_document, str(f.created_at)]
        for f in facts
        if f.status == "已确认"
        and (str(f.id) in ids or (not ids and (f.human_fact or f.ai_fact) in legacy))
    ]
    links.sort(key=lambda row: row[0])
    positions = [
        {**p, "name": evidence[p["evidence_id"]].name, "evidence_id": p["evidence_id"]}
        for p in gap["positions"]
        if p["evidence_id"] in evidence
    ]
    linked = [p for p in positions if p["direction"] != "none"] + gap["matches"]
    linked.sort(key=lambda r: (r.get("evidence_id", 0), r.get("artifact_id", 0)))
    related = {direction: [] for direction in ("supports", "refutes", "pending")}
    history = []
    for item in linked:
        if "evidence_id" in item:
            label = "证据表 #" + str(item["evidence_id"])
        else:
            kind = "区间证据"
            if item.get("card_id") == "S28":
                kind = "演变证据"
                history.append(
                    {
                        "case_id": case.id,
                        "artifact_id": item["artifact_id"],
                        "review_id": item["review_id"],
                        "version": item["version"],
                        "direction": item["direction"],
                        "scope": item["scope"],
                    }
                )
            label = f"{kind} #{item['artifact_id']} · 复核 #{item['review_id']}"
        related[item["direction"]].append(f"{label}  {item['name']}")
    missing = list(gap["missing_evidence"])
    if ids - {str(f[0]) for f in links}:
        missing.append("关联事实已变更或尚未确认")
    return {
        "issue_id": issue.id,
        "title": issue.title,
        "description": issue.description or "",
        "basis": digest(
            [
                case.id,
                case.material_version,
                issue_key(issue),
                issue.related_fact_ids,
                issue.related_facts,
                issue.issue_type,
                issue.elements_json,
                issue.burden_of_proof_json,
                issue.analysis_hint,
                links,
                linked,
                missing,
            ]
        ),
        "facts": [f"事实 #{row[0]}  {row[1]}" for row in links],
        **related,
        **({"history_refs": history} if history else {}),
        "gaps": missing,
        "positions": positions if issue.status == "人工确认" else [],
    }


def _load(db, case, targets=None):
    requested = set(targets) if targets is not None else None
    issues = [
        i
        for i in current_issues(db, case)
        if i.status in REVIEWED
        and (requested is None or i.id in requested)
        and (case.workflow_mode != "ai_case" or i.fact_version == case.fact_version)
    ]
    gaps = {
        g["issue_id"]: g
        for g in case_evidence.find_evidence_gaps(db, case.id, reviewed_issues=issues)
    }
    facts = current_facts(db, case)
    evidence = {e.id: e for e in case_evidence.list_evidences(db, case.id)}
    return {i.id: _context(case, i, facts, gaps[i.id], evidence) for i in issues}


def _read(row, basis, library):
    payload = from_json(row.snapshot, {})
    out = {
        "review_id": row.id,
        "time": row.created_at.isoformat() + "Z",
        "source_id": row.source_id,
        "previous": row.previous,
        "issue_id": row.issue_id,
    }
    try:
        source = payload["source"]
        if (
            digest(payload) != row.sha256
            or source["id"] != row.source_id
            or [row.case_id, row.issue_id, row.previous]
            != [payload["case_id"], payload["issue_id"], payload["previous"]]
        ):
            raise ValueError
        stale = payload["basis"] != basis or not _intact(source, library.get(row.source_id))
    except (KeyError, TypeError, ValueError, IndexError):
        return {
            **out,
            "direction": "invalid",
            "stale": True,
            "note": "记录校验失败，需重新检索原文。",
            "reviewer": "未知",
            "query": "",
        }
    return {**out, **payload, "stale": stale}


def _collect(db, case, library, targets=None):
    issues = _load(db, case, targets)
    history = {i: [] for i in issues}
    if issues:
        rows = (
            db.query(Decision)
            .filter(Decision.case_id == case.id, Decision.issue_id.in_(list(issues)))
            .order_by(Decision.id.desc())
        )
        for row in rows:
            history[row.issue_id].append(_read(row, issues[row.issue_id]["basis"], library))
    for i, item in issues.items():
        latest = {}
        for h in history[i]:
            latest.setdefault(h["source_id"], h)
        sources = []
        stale = []
        for key, h in sorted(latest.items()):
            if h["direction"] == "withdrawn":
                continue
            if h["stale"]:
                stale.append(key)
            elif h["direction"] in ACTIVE:
                sources.append(
                    {
                        **h["source"],
                        **{
                            k: h[k]
                            for k in (
                                "review_id",
                                "direction",
                                "reviewer",
                                "note",
                                "query",
                                "cutoff",
                            )
                        },
                    }
                )
            elif h["direction"] == "pending":
                item["pending"].append(h["source"]["title"] + " " + h["source"]["article"])
        item.update(history=history[i], sources=sources, stale=stale)
        # Include the most recent decision even after withdrawal. Re-selecting
        # identical words later must never revive the previous draft.
        item["version"] = digest(
            [
                item["basis"],
                sources,
                stale,
                [(k, h["review_id"], h["direction"]) for k, h in sorted(latest.items())],
            ]
        )
        item["selectable"] = bool(sources) and not stale
    return issues


def overview(db, case_id):
    case = require_case(db, case_id)
    lib = _library()
    return {
        "issues": list(_collect(db, case, lib).values()),
        "mode": ranking.DEFAULT_MODE,
        "edition": corpus.VERSION,
        "available_facts": [
            {"id": str(f.id), "text": f.human_fact or f.ai_fact}
            for f in current_facts(db, case)
            if f.status == "已确认"
        ],
        "laws": sum(r["kind"] == "law" for r in lib.values()),
        "cases": sum(r["kind"] == "case" for r in lib.values()),
    }


def selected(db, case_id, selections):
    if not selections:
        return []
    case = require_case(db, case_id)
    ids = [s.issue_id for s in selections]
    if len(ids) != len(set(ids)) or len(ids) > 6:
        raise HTTPException(422, "每次最多选择六个不同争点")
    context = _collect(db, case, _library(), ids)
    result = []
    for s in selections:
        item = context.get(s.issue_id)
        if not item or not item["selectable"] or s.version != item["version"]:
            _conflict("争点、材料或法源复核已变化，请回到争点研究重新核对。")
        result.append(
            {
                k: item[k]
                for k in (
                    "issue_id",
                    "title",
                    "version",
                    "facts",
                    "supports",
                    "refutes",
                    "pending",
                    "gaps",
                    "sources",
                    "history_refs",
                )
                if k in item
            }
        )
    return result


def _hits(library, query, cutoff):
    candidates = [
        p for p in library.values() if not cutoff or date.fromisoformat(p["date"]) <= cutoff
    ]
    if not candidates:
        return []
    hits = ranking.rank(query, candidates, limit=10)
    result = []
    for hit in hits:
        entry = library[hit["id"]]
        excerpt = {**entry, **{k: hit[k] for k in ("start", "end", "excerpt")}}
        if not _intact(excerpt, entry):
            raise HTTPException(503, "法源库摘录定位异常，已停止引用")
        result.append({**excerpt, "score": hit["score"], "version_key": digest(excerpt)})
    return result


def _refinements(library, query, cutoff):
    """Offer narrower follow-up terms, never turn an abstention into a citation."""
    q = query.casefold()
    matches = set()
    for p in library.values():
        if cutoff and date.fromisoformat(p["date"]) > cutoff:
            continue
        for term in p["keywords"]:
            value = term.casefold()
            if value == q or len(value) < 3:
                continue
            # Exact phrases and compound terms split by an intervening noun.
            if value in q or (
                not value.isascii() and len(value) == 4 and value[:2] in q and value[2:] in q
            ):
                matches.add(term)
    return sorted(matches, key=lambda t: (t.casefold() not in q, -len(t), t))[:4]


def search(db, case_id, issue_id, body):
    case = require_case(db, case_id)
    item = _load(db, case, [issue_id]).get(issue_id)
    if not item:
        raise HTTPException(404, "找不到本案当前已确认的争点")
    if body.basis != item["basis"]:
        _conflict("争点或关联材料已更新，请刷新后检索")
    lib = _library()
    hits = _hits(lib, body.query, body.cutoff)
    return {
        "items": hits,
        "mode": ranking.DEFAULT_MODE,
        "abstained": not hits,
        "refinements": [] if hits else _refinements(lib, body.query, body.cutoff),
    }


def decide(db, case_id, issue_id, body):
    case = require_case(db, case_id)
    library = _library()
    item = _collect(db, case, library, [issue_id]).get(issue_id)
    if not item:
        raise HTTPException(404, "找不到本案当前已确认的争点")
    prior = next((r for r in item["history"] if r["source_id"] == body.source_id), None)
    if item["basis"] != body.basis or (prior["review_id"] if prior else 0) != body.previous:
        _conflict("争点、证据或复核决定已更新，请刷新后再提交")
    base = {
        "case_id": case_id,
        "issue_id": issue_id,
        "title": item["title"],
        "basis": item["basis"],
        "previous": body.previous,
        "direction": body.direction,
        "reviewer": body.reviewer,
        "note": body.note,
    }
    if (body.start is None) != (body.end is None):
        raise HTTPException(422, "如需调整摘录，请同时提供起止位置")
    if body.direction == "withdrawn":
        if not prior or prior["direction"] in {"withdrawn", "invalid"}:
            _conflict("该来源尚未复核或已撤回")
        source = prior["source"]
        base.update(query=prior.get("query", ""), cutoff=prior.get("cutoff"), source=source)
    else:
        if not body.query or not body.version_key or not body.confirmed:
            raise HTTPException(422, "请检索并核对官方出处、原文和日期后再提交")
        hit = next(
            (h for h in _hits(library, body.query, body.cutoff) if h["id"] == body.source_id), None
        )
        if not hit or hit["version_key"] != body.version_key:
            _conflict("候选法源不在当前结果中或版本已更新，请重新检索")
        source = library[body.source_id].copy()
        start = body.start if body.start is not None else hit["start"]
        end = body.end if body.end is not None else hit["end"]
        excerpt = source["text"][start:end]
        if (
            not 0 <= start < end <= len(source["text"])
            or len(excerpt.strip()) < 4
            or len(excerpt) > 1500
        ):
            raise HTTPException(422, "请在当前原文中选取 4 至 1500 个字符")
        source.update(start=start, end=end, excerpt=excerpt)
        if (
            body.direction in ACTIVE
            and sum(s["id"] != body.source_id for s in item["sources"]) >= 8
        ):
            raise HTTPException(422, "每个争点最多同时采纳八条来源，请先整理已有摘录")
        base.update(
            query=body.query, cutoff=body.cutoff.isoformat() if body.cutoff else None, source=source
        )
    row = Decision(
        case_id=case_id,
        issue_id=issue_id,
        source_id=body.source_id,
        previous=body.previous,
        snapshot=to_json(base),
        sha256=digest(base),
    )
    try:
        db.add(row)
        db.flush()
        log_event(
            db,
            case_id,
            "issue_research_review",
            "复核争点法源",
            {
                "issue_id": issue_id,
                "review_id": row.id,
                "source_id": body.source_id,
                "direction": body.direction,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "已有新的复核记录，请刷新后再提交") from exc
    return {"id": row.id}
