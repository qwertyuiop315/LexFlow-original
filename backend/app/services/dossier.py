"""Local case memory. Rehydrate all citations from the current authorized copies.

Only offsets, derived fields and bounded conversation history are persisted.
A single revision fences every tab, including clear, review and rebuild.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from .. import models
from ..clock import utc_now
from ..dossier_models import CaseDossier
from ..utils import log_event, to_json
from . import (
    agent_deliberation,
    agent_review,
    case_learning,
    dossier_analysis,
)
from . import transfer_learning as transfer_rank
from .facts.segments import plan
from .llm.config import get_active_provider
from .lookup import require_case
from .redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material
from .secret_store import SecretStoreError

SCHEMA = "dossier-2"
PASSAGE_SIZE = 800
TURN_LIMIT = 20
STALE = "材料、脱敏副本或已确认事实发生变化，请重新建立案卷记忆。"
BLOCKED = "请先在材料与脱敏中核对每份材料，确认当前版本的脱敏副本。"
CHANGED = "案卷记忆已更新，请刷新后重试。"
DAMAGED = "案卷记忆未通过完整性检查，请清除后重新建立。"


def digest(value: str):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class Source:
    snapshot: str
    docs: dict
    facts: dict

    @property
    def characters(self):
        return sum(len(text) for _, text in self.docs.values())


def _source(db, case):
    try:
        material = confirmed_redacted_material(db, case)
    except RedactionInputRequiredError:
        # Redaction errors may include the original filename.
        raise HTTPException(409, BLOCKED) from None
    docs = {
        ref["document_id"]: (ref["redaction_version"], text)
        for ref, text in zip(material.references, material.documents, strict=True)
    }
    # Reviewed text may include later edits containing identifying details.
    # It contributes only to change detection. Associate it via verified quotes.
    rows = (
        db.query(models.CaseFact)
        .filter_by(
            case_id=case.id,
            material_version=case.material_version,
            fact_version=case.fact_version,
            status="已确认",
        )
        .order_by(models.CaseFact.id)
        .all()
    )
    facts = {f.id: [] for f in rows}
    links = (
        db.query(models.FactSource)
        .join(models.CaseFact, models.CaseFact.id == models.FactSource.fact_id)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.status == "已确认",
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.material_version == case.material_version,
        )
        .order_by(models.FactSource.id)
        .all()
    )
    for link in links:
        if link.document_id not in docs or link.fact_id not in facts or not link.source_text:
            continue
        facts[link.fact_id].append((link.document_id, link.source_text, link.relation_type))
    version = digest(
        to_json(
            [
                SCHEMA,
                case.id,
                case.material_version,
                case.fact_version,
                material.references,
                [digest(text) for text in material.documents],
                [
                    (f.id, f.updated_at.isoformat(), digest(f.human_fact or f.ai_fact), facts[f.id])
                    for f in rows
                ],
            ]
        )
    )
    return Source(version, docs, facts)


def _passages(source, ranges):
    result = []
    heads = dict.fromkeys(source.docs, 0)
    for index, (doc, start, end) in enumerate(ranges, 1):
        version, text = source.docs[doc]
        if start != heads[doc] or not start < end <= len(text):
            raise ValueError("non-contiguous range")
        result.append(
            {
                "id": index,
                "document_id": doc,
                "version": version,
                "start": start,
                "end": end,
                "text": text[start:end],
            }
        )
        heads[doc] = end
    if any(heads[doc] != len(text) for doc, (_, text) in source.docs.items()):
        raise ValueError("incomplete range")
    # A long clause can be split inside a word, date or identifier. Provide
    # a citable window only at hard cuts within the same confirmed copy.
    # These auxiliary windows never count toward coverage or duplicate events.
    for left, right in zip(result[:-1], result[1:], strict=True):
        if left["document_id"] != right["document_id"]:
            continue
        doc = left["document_id"]
        version, text = source.docs[doc]
        seam = left["end"]
        if text[seam - 1] in "。！？!?；;\n\r" or text[seam - 1].isspace() or text[seam].isspace():
            continue
        a, b = max(0, seam - 128), min(len(text), seam + 128)
        result.append(
            {
                "id": len(result) + 1,
                "document_id": doc,
                "version": version,
                "start": a,
                "end": b,
                "text": text[a:b],
                "seam": seam - a,
            }
        )
    return result


def _checksum(row):
    return digest(to_json([row.case_id, row.revision, row.snapshot, row.payload]))


def _load(db, case_id, revision=None, lock=False, dependencies=()):
    if lock:
        # Never keep a database write lock during ranking or event extraction.
        db.rollback()
        if db.get_bind().dialect.name == "sqlite":
            db.execute(
                update(models.Case)
                .where(models.Case.id == case_id, models.Case.deleted_at.is_(None))
                .values(fact_version=models.Case.fact_version)
                .execution_options(synchronize_session=False)
            )
        else:
            # Use the same lock order for overlapping training and revocation.
            db.query(models.Case).filter(models.Case.id.in_([case_id, *dependencies])).order_by(
                models.Case.id
            ).with_for_update().all()
    case = require_case(db, case_id)
    row = db.get(CaseDossier, case_id)
    if revision is not None and revision != (row.revision if row else "empty"):
        raise HTTPException(409, CHANGED)
    return case, row


def _ready(db, case_id, revision):
    case, row = _load(db, case_id, revision)
    if not row:
        raise HTTPException(409, "请先建立案卷记忆。")
    source = _source(db, case)
    if row.snapshot != source.snapshot:
        raise HTTPException(409, STALE)
    if row.checksum != _checksum(row):
        raise HTTPException(409, DAMAGED)
    try:
        data = json.loads(row.payload)
        return row, source, data, _passages(source, data["ranges"])
    except (ValueError, TypeError, KeyError, IndexError):
        raise HTTPException(409, DAMAGED) from None


def _range(passages, pid):
    if not 1 <= pid <= len(passages):
        raise HTTPException(404, "本次记忆中没有该片段。")
    return passages[pid - 1]


def _quote(passages, ref):
    p = _range(passages, ref["passage_id"])
    lo, hi = ref["start"], ref["end"]
    if not p["start"] <= lo < hi <= p["end"]:
        raise HTTPException(409, DAMAGED)
    return dict(
        ref,
        document_id=p["document_id"],
        version=p["version"],
        quote=p["text"][lo - p["start"] : hi - p["start"]],
    )


def _empty(row=None, message="尚未建立案卷记忆。"):
    data = {}
    learning = case_learning.overview()
    if row and row.checksum == _checksum(row):
        # Expose the revoke control even when the underlying copy is no longer available.
        data = json.loads(row.payload)
        learning["enabled"] = "learning" in data
    return {
        "feedback_count": len(data.get("evidence_feedback", [])),
        "learning": learning,
        "transfer": transfer_rank.overview(data),
        "status": "stale" if row else "empty",
        "revision": row.revision if row else "empty",
        "message": message,
        "documents": 0,
        "characters": 0,
        "segments": 0,
        "created_at": None,
        "events": [],
        "conflicts": [],
        "entities": [],
        "limited": False,
        "turns": [],
        "agent_reports": [],
        "reviewed_facts": 0,
    }


def _view(db, row, source, data, passages):
    events = [_quote(passages, e) for e in data["events"]]
    turns = []
    for turn in data["turns"]:
        hits = [_quote(passages, h) for h in turn["hits"]]
        answer = turn["preface"]
        if hits:
            extracts = []
            for h in hits[:3]:
                text = h["quote"]
                extracts.append(
                    f"材料 #{h['document_id']}「{text[:130]}{'…' if len(text) > 130 else ''}」"
                )
            answer += "\n" + "\n".join(extracts)
        turns.append({"query": turn["query"], "hits": hits, "answer": answer})
    reports = [_hydrate_report(r, passages) for r in data.get("agent_reports", [])]
    return {
        "transfer": transfer_rank.overview(data, bool(_live_batches(db, row.case_id, data))),
        "learning": case_learning.overview(data.get("learning"), reports),
        "status": "ready",
        "revision": row.revision,
        "message": "仅检索本案已确认的脱敏副本。时间线和分歧均为待核线索。",
        "documents": len(source.docs),
        "characters": source.characters,
        "segments": len(data["ranges"]),
        "created_at": row.created_at.isoformat() + "Z",
        "events": events,
        "conflicts": data["conflicts"],
        "entities": data["entities"],
        "limited": data["limited"],
        "turns": turns,
        "evidence_feedback": [
            _feedback_view(passages, item) for item in data.get("evidence_feedback", [])
        ],
        "feedback_count": len(data.get("evidence_feedback", [])),
        "agent_reports": reports,
        "reviewed_facts": len(source.facts),
    }


def state(db, case_id):
    _, row = _load(db, case_id)
    if not row:
        return _empty()
    try:
        return _view(db, *_ready(db, case_id, row.revision))
    except HTTPException as error:
        if error.status_code != 409:
            raise
        return _empty(row, error.detail)


def _save(db, case_id, revision, source, data, passages, *, building=False, pin=False, audit=None):
    model = data.get("transfer", {}).get("model") if pin else None
    case, row = _load(
        db, case_id, revision, lock=True, dependencies=model["donors"] if model else ()
    )
    if model and not _live_batches(db, case_id, data):
        raise HTTPException(409, transfer_rank.INVALID)
    if _source(db, case).snapshot != source.snapshot:
        raise HTTPException(409, STALE)
    if not row:
        row = CaseDossier(case_id=case_id)
        db.add(row)
    if building:
        row.created_at = utc_now()
    row.snapshot = source.snapshot
    row.revision = uuid4().hex
    row.payload = to_json(data)
    row.checksum = _checksum(row)
    result = _view(db, row, source, data, passages)
    if model and result["transfer"]["status"] == "invalid":
        raise HTTPException(409, transfer_rank.INVALID)
    if audit == "evidence_feedback":
        log_event(
            db,
            case_id,
            audit,
            "已获授权保存本案材料核对反馈",
            {"count": len(data["evidence_feedback"])},
        )
    if model and audit:
        log_event(
            db,
            case_id,
            "transfer_" + audit,
            "已完成逐案留出评测" if audit == "train" else "已启用跨案排序版本",
            {
                "version": model["version"],
                "source_count": len(model["donors"]),
                "status": model["status"],
            },
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, CHANGED) from None
    return result


def build(db, case_id, revision):
    case, row = _load(db, case_id, revision)
    source = _source(db, case)
    if row and row.snapshot == source.snapshot and row.checksum == _checksum(row):
        return _view(db, *_ready(db, case_id, revision))
    db.rollback()
    ranges = [
        (doc, a, b) for doc, (_, text) in source.docs.items() for a, b in plan(text, PASSAGE_SIZE)
    ]
    passages = _passages(source, ranges)
    graph = dossier_analysis.analyze(passages[: len(ranges)])
    for event in graph["events"]:
        if _quote(passages, event)["quote"] != event.pop("quote"):
            raise HTTPException(409, "时间线引文无法回查，未保存本次结果。")
    for pair in graph["conflicts"]:
        if not (
            0 <= pair["left"] < len(graph["events"]) and 0 <= pair["right"] < len(graph["events"])
        ):
            raise HTTPException(409, DAMAGED)
        pair.update(decision="open", note="")
    for entity in graph["entities"]:
        for pid in entity["passage_ids"]:
            _range(passages, pid)
    data = dict(graph, ranges=ranges, turns=[])
    return _save(db, case_id, revision, source, data, passages, building=True)


def passage(db, case_id, revision, passage_id):
    _, source, _, passages = _ready(db, case_id, revision)
    p = _range(passages, passage_id)
    _, text = source.docs[p["document_id"]]
    return dict(
        p,
        previous=text[max(0, p["start"] - 300) : p["start"]],
        next=text[p["end"] : p["end"] + 300],
    )


def _excerpt(p, terms, query):
    text = p["text"]
    if "seam" in p:
        return p["start"], p["end"]
    anchor = dossier_analysis.evidence_anchor(text, terms, query)
    lo = max(0, anchor - 90)
    hi = min(len(text), lo + 260)
    # Keep the matched clause, including qualifiers that follow the keyword.
    if lo:
        bound = max(text.rfind(mark, lo, anchor) for mark in ("。", "！", "？", "\n"))
        if bound >= 0:
            lo = bound + 1
    if hi < len(text):
        bound = max(text.rfind(mark, anchor, hi) for mark in ("。", "！", "？", "\n"))
        if bound >= 0:
            hi = bound + 1
    return p["start"] + lo, p["start"] + hi


def _references(data, passages, query):
    ranked = dossier_analysis.search(passages, query, limit=8)
    hits = []
    seen = set()
    for hit in ranked:
        pid = hit["passage_id"]
        p = _range(passages, pid)
        a, b = _excerpt(p, hit["terms"], query)
        key = (p["document_id"], a, b)
        if key in seen:
            continue
        hits.append(dict(hit, start=a, end=b))
        seen.add(key)
    # Surface a conflicting passage even if it missed the lexical top eight.
    linked = []
    pending = False
    for pair in data["conflicts"]:
        if pair["decision"] == "distinct":
            continue
        left, right = (data["events"][pair[k]] for k in ("left", "right"))
        for event, other in ((left, right), (right, left)):
            if not any(
                h["passage_id"] == event["passage_id"]
                and h["start"] < event["end"]
                and h["end"] > event["start"]
                for h in hits
            ):
                continue
            pending |= pair["decision"] == "open"
            op = other["passage_id"]
            if len(linked) < 2 and not any(
                h["passage_id"] == op and h["start"] <= other["start"] and h["end"] >= other["end"]
                for h in hits + linked
            ):
                linked.append(
                    {
                        "passage_id": op,
                        "start": other["start"],
                        "end": other["end"],
                        "score": 0.0,
                        "terms": [],
                    }
                )
    return (hits[:1] + linked + hits[1:])[:8], pending


def ask(db, case_id, revision, query):
    _, source, data, passages = _ready(db, case_id, revision)
    db.rollback()
    prefix = ""
    search_query = query
    last = data["turns"][-1] if data["turns"] else None
    if (
        last
        and last["hits"]
        and re.fullmatch(
            r"(?:那|这|还有|有无|有没有|再看|再查|请看|其他|相关|相反|更多|别的|相应|的|个|哪些|材料|记录|依据|证据|原文|条款|反证|说法|约定|争议|呢|吗|[？?，,。\s])+",
            query,
        )
    ):
        search_query = last["search_query"]
        prefix = "沿用上轮检索条件。"
    hits, pending = _references(data, passages, search_query)
    if prefix and re.search("反证|相反", query):
        # Keep the original question's scope, lead with linked dissent if found.
        dissent = [e for e in data["events"] if e["stance"] == "否定或异议"]

        def opposed(hit):
            return any(
                hit["passage_id"] == event["passage_id"]
                and hit["start"] < event["end"]
                and hit["end"] > event["start"]
                for event in dissent
            )

        hits.sort(key=opposed, reverse=True)
        prefix += (
            "优先列出含否定或异议的片段。"
            if any(map(opposed, hits))
            else "命中片段中未标出明确异议，仍需人工核查。"
        )
    if hits:
        preface = prefix + "以下是本案中相关的脱敏原文，请结合上下文核对。"
        if pending:
            preface += "相关记录存在待核分歧，请先对照双方说法。"
        related = []
        for fact_id, links in source.facts.items():
            if any(
                doc == h["document_id"] and quote in h["quote"]
                for doc, quote, _ in links
                for h in (_quote(passages, hit) for hit in hits)
            ):
                related.append(str(fact_id))
        if related:
            preface += "可对照已确认事实编号 " + "、".join(related[:8]) + "。"
    else:
        preface = (
            "本次检索没有找到足够相关的依据。可更换关键词或补充材料，不能据此认定全案不存在该事实。"
        )
    data["turns"] = (
        data["turns"]
        + [{"query": query, "search_query": search_query, "preface": preface, "hits": hits}]
    )[-TURN_LIMIT:]
    return _save(db, case_id, revision, source, data, passages)


def review(db, case_id, revision, index, decision, note):
    _, source, data, passages = _ready(db, case_id, revision)
    if not 0 <= index < len(data["conflicts"]):
        raise HTTPException(404, "没有该分歧记录。")
    data.pop("agent_reports", None)
    data.pop("learning", None)
    data.pop("transfer", None)
    data["conflicts"][index].update(decision=decision, note=note)
    return _save(db, case_id, revision, source, data, passages)


def clear(db, case_id, revision):
    _, row = _load(db, case_id, revision, lock=True)
    if row:
        db.delete(row)
    db.commit()
    return _empty()


def _hydrate_report(report, passages):
    return dict(
        report,
        findings=[
            dict(item, refs=[_quote(passages, ref) for ref in item["refs"]])
            for item in report["findings"]
        ],
    )


def collaborate(db, case_id, revision, query, mode):
    _, source, data, passages = _ready(db, case_id, revision)
    db.rollback()
    report = agent_review.run(passages, data, query)
    findings = report["findings"]
    pairs = sum(item["kind"] == "difference" for item in findings)
    dissent = sum(item["kind"] == "counter" for item in findings)
    summary = (
        f"列出 {len(findings)} 组线索，含 {pairs} 组差异对照、{dissent} 组单列异议。请逐项核实。"
        if findings
        else "本次未找到足够依据，无法作出判断。请更换关键词或补充材料。"
    )
    report.update(query=query, mode=mode, summary=summary)
    model = data.get("transfer", {}).get("model")
    batches = (
        _live_batches(db, case_id, data)
        if mode == "local" and model and model["status"] == "active"
        else None
    )
    if batches:
        db.rollback()
        weights = transfer_rank.fit(transfer_rank.prepare(batches))
        case_learning.reorder(weights, report, _hydrate_report(report, passages))
        report["transfer_version"] = model["version"]
    elif data.get("learning"):
        case_learning.order(data, report, _hydrate_report(report, passages))

    def recheck(previous):
        # Never hold a database transaction across a provider call. Verify the
        # latest source and pin the same destination before each disclosure.
        db.rollback()
        case, _ = _load(db, case_id, revision)
        if _source(db, case).snapshot != source.snapshot:
            raise HTTPException(409, STALE)
        try:
            current = get_active_provider(db=db)
        except (ValueError, SecretStoreError):
            raise HTTPException(409, "无法读取模型配置，请检查设置。") from None
        if not current.api_key:
            raise HTTPException(409, "未配置模型服务，请检查设置或使用本地审查。")
        if previous is not None and previous != current:
            raise HTTPException(409, "模型配置已变更，本轮已停止。")
        db.rollback()
        return current

    if mode == "model":
        groups = [
            {"group": index, "quotes": [_quote(passages, ref)["quote"] for ref in item["refs"]]}
            for index, item in enumerate(report["findings"], 1)
        ]
        agent_deliberation.deliberate(db, report, groups, recheck, data, passages)
    report["created_at"] = utc_now().isoformat() + "Z"
    data["agent_reports"] = (data.get("agent_reports", []) + [report])[-5:]
    return _save(db, case_id, revision, source, data, passages, pin="transfer_version" in report)


def _revoke_learning(db, case_id, revision):
    # Withdrawal never requires re-authorizing a redacted copy, even if stale.
    _, row = _load(db, case_id, revision, lock=True)
    if not row:
        raise HTTPException(409, "请先建立案件记忆。")
    if row.checksum != _checksum(row):
        raise HTTPException(409, DAMAGED)
    data = json.loads(row.payload)
    data.pop("learning", None)
    transfer_rank.revoke(data.get("transfer", {}))
    row.payload = to_json(data)
    row.revision = uuid4().hex
    row.checksum = _checksum(row)
    db.commit()
    return state(db, case_id)


def learn(db, case_id, action, body):
    if action == "consent":
        if not body.confirmed:
            raise HTTPException(422, "请明确确认本案学习授权变更。")
        if not body.enabled:
            return _revoke_learning(db, case_id, body.revision)
    _, source, data, passages = _ready(db, case_id, body.revision)
    db.rollback()
    report = None
    if action == "label" and 0 <= body.report_index < len(data.get("agent_reports", [])):
        report = _hydrate_report(data["agent_reports"][body.report_index], passages)
    samples_changed = case_learning.apply(data, action, body, report)
    t = data.get("transfer", {})
    if samples_changed and t.get("grant"):
        t["grant"] = uuid4().hex
    if action in ("promote", "rollback") and body.version:
        t.pop("model", None)
    return _save(db, case_id, body.revision, source, data, passages)


def _recipient_key(case):
    if case is None or case.created_at is None:
        raise HTTPException(409, "接收案件不存在或缺少创建时间。")
    return digest(to_json([case.id, case.created_at.isoformat()]))


def _audience(db, case_id, body):
    if body.recipients is None and body.days is None:
        return None
    ids = body.recipients or []
    if (
        not body.contribute
        or not ids
        or not body.days
        or case_id in ids
        or len(set(ids)) != len(ids)
        or min(ids) < 1
        or max(ids) > 2147483647
    ):
        raise HTTPException(422, "提供特征时须指定 1 至 8 个不同的其他案件和 1 至 365 天有效期。")
    cases = (
        db.query(models.Case)
        .filter(models.Case.id.in_(ids), models.Case.deleted_at.is_(None))
        .all()
    )
    if len(cases) != len(ids):
        raise HTTPException(409, "请核对接收案件是否存在并可用。")
    return {str(c.id): _recipient_key(c) for c in cases}


def _collect(db, case_id, donors, pin=None):
    recipient = _recipient_key(require_case(db, case_id))

    def read(donor):
        case, row = _load(db, donor)
        if not row or row.checksum != _checksum(row):
            raise ValueError
        data = json.loads(row.payload)
        t = data["transfer"]
        if not transfer_rank.live(t) or t["audience"].get(str(case_id)) != recipient:
            raise ValueError
        grant = t["grant"]
        if row.snapshot != _source(db, case).snapshot:
            raise ValueError
        return grant, list(data["learning"]["samples"].values())

    return transfer_rank.collect(donors, read, pin)


def _live_batches(db, case_id, data):
    t = data.get("transfer", {})
    model = t.get("model")
    if not model or not t.get("receive"):
        return None
    try:
        return _collect(db, case_id, model["donors"], model["pin"])[1]
    except HTTPException:
        return None


def transfer(db, case_id, action, body):
    if action in ("consent", "clear"):
        case, row = _load(db, case_id, body.revision, lock=True)
        if not row or row.checksum != _checksum(row):
            raise HTTPException(409, DAMAGED)
        data = json.loads(row.payload)
        if action == "clear":
            data.get("transfer", {}).pop("model", None)
        else:
            try:
                source = _source(db, case)
                stale = row.snapshot != source.snapshot
            except HTTPException:
                stale = True
            audience = _audience(db, case_id, body)
            transfer_rank.consent(data, body, audience, revoke_only=stale)
            if audience:
                transfer_rank.check_copies(text for _, text in source.docs.values())
        row.payload = to_json(data)
        row.revision = uuid4().hex
        row.checksum = _checksum(row)
        t = data.get("transfer", {})
        log_event(
            db,
            case_id,
            "transfer_" + action,
            "已更新跨案学习授权" if action == "consent" else "已清除跨案排序版本",
            {
                "receive": bool(t.get("receive")),
                "contribute": transfer_rank.live(t),
                "recipient_count": len(t.get("audience", {})),
                "expires_at": t.get("expires_at"),
            },
        )
        db.commit()
        return state(db, case_id)
    _, source, data, passages = _ready(db, case_id, body.revision)
    t = data.get("transfer", {})
    if not t.get("receive"):
        raise HTTPException(403, "请先明确授权本案接收跨案排序。")
    if any(v["status"] == "active" for v in data.get("learning", {}).get("versions", [])):
        raise HTTPException(409, "请先将本案排序回滚至基线。")
    model = t.get("model")
    if action == "train":
        if model:
            raise HTTPException(409, "请先清除当前跨案版本。")
        donors = sorted(body.donors)
        if (
            len(set(donors)) != len(donors)
            or case_id in donors
            or not 0 < donors[0] <= donors[-1] <= 2147483647
        ):
            raise HTTPException(422, "请选择互不相同的其他案件编号。")
        stamp, batches = _collect(db, case_id, donors)
        db.rollback()
        metrics = transfer_rank.evaluate(transfer_rank.prepare(batches))
        data["transfer_seq"] = data.get("transfer_seq", 0) + 1
        t["model"] = {
            "version": data["transfer_seq"],
            "donors": donors,
            "pin": stamp,
            "metrics": metrics,
            "status": "candidate" if metrics["passed"] else "failed",
        }
    elif action == "promote":
        if (
            not model
            or model["version"] != body.version
            or model["status"] != "candidate"
            or not model["metrics"]["passed"]
        ):
            raise HTTPException(409, "请选择通过评测的候选版本。")
        model["status"] = "active"
    return _save(db, case_id, body.revision, source, data, passages, pin=True, audit=action)


def _check_input(text, *, question=False):
    from .dpo_data import _check_text

    # The generic training scanner interprets everything after 项目 as a name.
    # Only relax that context for a complete, identifier-free scheduling question.
    # Keep actual names, numbers, custom free text and training data on the strict path.
    if question and re.fullmatch(
        r"(?:[A-Z甲乙丙丁本该])?项目的?(?:约定的?)?(?:交付|验收|付款|竣工|开工|结算)"
        r"(?:日期|时间|期限)(?:约定)?(?:为|是|在)?(?:何时|哪天|哪一天|什么时候|多久|几天)[？?]?",
        text,
    ):
        text = text.replace("项目", "事项", 1)
    try:
        _check_text(text)
    except ValueError:
        raise HTTPException(422, "请检查问题与修订内容，使用脱敏称谓并去除敏感标识。") from None


def evidence_search(db, case_id, body):
    _check_input(body.query, question=True)
    _, _, data, passages = _ready(db, case_id, body.revision)
    hits, _ = _references(data, passages, body.query)
    from .p17_argument import counter_passages

    hits.extend(counter_passages(body.query, passages, hits))
    # Return complete selected segments so the lawyer sees precisely what will be checked.
    return [
        _quote(passages, {"passage_id": p["id"], "start": p["start"], "end": p["end"]})
        for p in (_range(passages, hit["passage_id"]) for hit in hits)
    ]


def _extract_candidate(query, evidence):
    # A short verbatim sentence is a suggestion, never a verified fact by itself.
    sentences = [
        (key, chunk.strip())
        for key, text in evidence.items()
        for chunk in re.split(r"[。；;！？!?\n\r]", text)
        if 1 < len(chunk.strip()) <= 220
    ]
    terms = {query[i : i + 2] for i in range(len(query) - 1)}
    if not sentences:
        return "材料不足"
    key, text = max(sentences, key=lambda item: sum(term in item[1] for term in terms))
    if not any(term in text for term in terms):
        return "材料不足"
    return f"{text}[{key}]"


def _feedback_view(passages, item):
    return {**item, "spans": [_quote(passages, ref) for ref in item["spans"]]}


def evidence_check(db, case_id, body, *, save=False):
    from . import p13_evidence, p13_local, p14_inference

    if save and not body.confirmed:
        raise HTTPException(422, "保存本案反馈需要逐次确认授权。")
    _check_input(body.query, question=True)
    if len(set(body.passages)) != len(body.passages):
        raise HTTPException(422, "请勿重复选择材料。")
    _, source, data, passages = _ready(db, case_id, body.revision)
    selected = {f"E{i}": _range(passages, pid) for i, pid in enumerate(body.passages, 1)}
    evidence = {k: p["text"] for k, p in selected.items()}
    db.rollback()
    candidate = body.answer
    mode = "manual"
    if candidate is None:
        try:
            # Flatten line breaks for the chat template only. Verify against original offsets.
            candidate = p13_local.generate_candidate(
                body.query, {k: " ".join(v.splitlines()) for k, v in evidence.items()}
            )
        except ValueError:
            raise HTTPException(
                503, "本地模型暂时不可用，请检查配置、材料长度或稍后重试。"
            ) from None
        mode = "local"
        if candidate is None:
            candidate = _extract_candidate(body.query, evidence)
            mode = "extract"
    else:
        _check_input(candidate)
    result = p13_evidence.verify(body.query, evidence, candidate)
    try:
        result = p14_inference.supplement(body.query, selected, candidate, result)
    except ValueError:
        raise HTTPException(503, "本地核验模型不可用，请检查配置。") from None
    refs = []
    for span in result["spans"]:
        p = selected[span["key"]]
        ref = {
            "key": span["key"],
            "passage_id": p["id"],
            "start": p["start"] + span["start"],
            "end": p["start"] + span["end"],
        }
        if _quote(passages, ref)["quote"] != span["text"]:
            raise HTTPException(409, DAMAGED)
        refs.append(ref)
    record = {
        "query": body.query,
        "answer": result["answer"],
        "spans": refs,
        "relation": result["relation"],
        "status": result["status"],
        "reason": result["reason"],
        "passages": body.passages,
    }
    if not save:
        # The model may take minutes. Re-open the current authorized copies before releasing text.
        _, _, _, current = _ready(db, case_id, body.revision)
        return dict(_feedback_view(current, record), mode=mode)
    if result["status"] == "withheld" or (result["status"] == "review_required" and not refs):
        raise HTTPException(422, "修订内容未通过材料核对。请重新确认原文或选用材料不足。")
    feedback = data.setdefault("evidence_feedback", [])
    if len(feedback) >= 20:
        raise HTTPException(409, "本案反馈已达 20 条，请先撤销并清除旧反馈。")
    feedback.append(dict(record, confirmed_at=utc_now().isoformat() + "Z"))
    return _save(db, case_id, body.revision, source, data, passages, audit="evidence_feedback")


def evidence_revoke(db, case_id, revision):
    # A stale or withdrawn redaction must not prevent withdrawal of feedback.
    _, row = _load(db, case_id, revision, lock=True)
    if not row or row.checksum != _checksum(row):
        raise HTTPException(409, DAMAGED)
    data = json.loads(row.payload)
    count = len(data.pop("evidence_feedback", []))
    row.payload = to_json(data)
    row.revision = uuid4().hex
    row.checksum = _checksum(row)
    log_event(db, case_id, "evidence_revoke", "已撤销本案材料核对反馈", {"count": count})
    db.commit()
    return state(db, case_id)


def evidence_joint(db, case_id, body):
    from . import p14_joint

    if len(set(body.passages)) != len(body.passages):
        raise HTTPException(422, "请勿重复选择材料。")
    _, source, _, passages = _ready(db, case_id, body.revision)
    selected = {}
    for index, pid in enumerate(body.passages, 1):
        p = _range(passages, pid)
        text = source.docs[p["document_id"]][1]
        stops = "。！？!?；;\n\r"
        selected[f"E{index}"] = dict(
            p,
            cut_left=p["start"] > 0 and text[p["start"] - 1] not in stops,
            cut_right=p["end"] < len(text) and text[p["end"] - 1] not in stops,
        )
    db.rollback()
    result = p14_joint.analyze(selected, body.topic)
    _, _, _, current = _ready(db, case_id, body.revision)
    for node in result["nodes"]:
        span = node["span"]
        ref = {k: span[k] for k in ("key", "passage_id", "start", "end")}
        quote = _quote(current, ref)
        if quote["quote"] != span["quote"] or quote["document_id"] != span["document_id"]:
            raise HTTPException(409, DAMAGED)
        node["span"] = quote
    return result


def _fact_units(text, before, after):
    from .p15_reason import calculate

    if re.search(
        r"(?:约|近|不低于|不少于|至少|超过|不足|至多|不超过|最多|逾|低于|多于|高于|小于|大于|预计|估计)(?:为|达)?$",
        before.rstrip(),
    ) or re.match(r"以上|以下|左右|上下|之内|以内", after.lstrip()):
        return []
    # Use the same parser for display eligibility and calculation.
    units = []
    for unit in ("元", "万元", "亿元", "天", "个月"):
        try:
            calculate(text, text, "difference", unit)
        except ValueError:
            continue
        units.append(unit)
    return units


def _located_fact(body, source, selected, item):
    """Both sentence and number must reproduce from one selected, confirmed passage."""
    p = selected.get(item["key"])
    a, b, start, end = (item[k] for k in ("quote_start", "quote_end", "start", "end"))
    if (
        not p
        or not 0 <= a <= start < end <= b <= len(p["text"])
        or p["text"][a:b] != item["quote"]
        or p["text"][start:end] != item["text"]
    ):
        raise HTTPException(409, DAMAGED)
    lo, hi = p["start"] + a, p["start"] + b
    document = source.docs[p["document_id"]][1]
    stops = "。！？!?；;\n\r"
    cut = (not a and lo > 0 and document[lo - 1] not in stops) or (
        b == len(p["text"]) and hi < len(document) and document[hi - 1] not in stops
    )
    fact = {
        "span": {"key": item["key"], "passage_id": p["id"], "start": lo, "end": hi},
        "start": p["start"] + start,
        "end": p["start"] + end,
        "cut": cut,
        "units": []
        if cut or item["approximate"]
        else _fact_units(item["text"], p["text"][a:start], p["text"][end:b]),
        **{k: item[k] for k in ("text", "actor", "event", "stage")},
    }
    fact["id"] = digest(to_json([source.snapshot, body.revision, body.query, body.passages, fact]))
    return fact


def _selected_facts(body, source, selected, ranked):
    # A hard-cut window can repeat a value already present in a normal passage.
    # Keep distinct locations, prefer complete sentences, and cap after deduplication.
    unique = {}
    truncated = False
    for item in ranked:
        p = selected.get(item["key"])
        if not p:
            raise HTTPException(409, DAMAGED)
        key = (p["document_id"], p["start"] + item["start"], p["start"] + item["end"])
        if key not in unique and len(unique) >= 40:
            truncated = True
            continue
        fact = _located_fact(body, source, selected, item)
        if key not in unique or (unique[key][0]["cut"] and not fact["cut"]):
            unique[key] = (fact, item)
    return list(unique.values()), truncated


def evidence_facts(db, case_id, body, *, calculate=False):
    from . import p15_facts, p15_reason

    _check_input(body.query, question=True)
    if len(set(body.passages)) != len(body.passages):
        raise HTTPException(422, "请勿重复选择材料。")
    if calculate and (not body.confirmed or body.left == body.right):
        raise HTTPException(422, "请分别选择两处数值并确认原文。")
    _, source, _, passages = _ready(db, case_id, body.revision)
    selected = {f"E{i}": _range(passages, pid) for i, pid in enumerate(body.passages, 1)}
    db.rollback()
    ranked = p15_facts.rank(body.query, {k: p["text"] for k, p in selected.items()})
    pairs, truncated = _selected_facts(body, source, selected, ranked)
    facts = [fact for fact, _ in pairs]
    result = {"facts": facts, "truncated": truncated}
    if calculate:
        by_id = {f["id"]: f for f in facts}
        if body.left not in by_id or body.right not in by_id:
            raise HTTPException(422, "数值不在当前候选中，请重新提取。")
        left, right = by_id[body.left], by_id[body.right]
        if body.unit not in left["units"] or body.unit not in right["units"]:
            raise HTTPException(422, "两处原句须完整，数值须明确且单位兼容。")
        left_doc = selected[left["span"]["key"]]["document_id"]
        right_doc = selected[right["span"]["key"]]["document_id"]
        if left_doc == right_doc and max(left["start"], right["start"]) < min(
            left["end"], right["end"]
        ):
            raise HTTPException(422, "两处数值位置重叠，请重新选择。")
        try:
            value = p15_reason.calculate(left["text"], right["text"], body.operation, body.unit)
        except ValueError:
            raise HTTPException(422, "请检查所选数值的单位、顺序和运算方式。") from None
        result["calculation"] = {
            "value": value,
            "left": body.left,
            "right": body.right,
            "operation": body.operation,
            "unit": body.unit,
        }
    # Re-open current copies even when the selection and answers are never persisted.
    _, _, _, current = _ready(db, case_id, body.revision)
    for fact, item in pairs:
        span = _quote(current, fact["span"])
        if span["quote"] != item["quote"]:
            raise HTTPException(409, DAMAGED)
        fact["span"] = span
    return result


def evidence_graph(db, case_id, body):
    from . import p15_facts, p16_graph, p17_graph

    _check_input(body.query, question=True)
    if len(set(body.passages)) != len(body.passages):
        raise HTTPException(422, "请勿重复选择材料。")
    _, source, _, passages = _ready(db, case_id, body.revision)
    selected = {f"E{i}": _range(passages, pid) for i, pid in enumerate(body.passages, 1)}
    db.rollback()
    ranked = [
        item
        for item in p15_facts.rank(body.query, {k: p["text"] for k, p in selected.items()})
        if item["kind"] in ("amount", "date")
    ]
    pairs, truncated = _selected_facts(body, source, selected, ranked)
    facts = []
    for fact, item in pairs:
        fact.update(kind=item["kind"], approximate=item["approximate"])
        fact["span"] = _quote(passages, fact["span"])
        facts.append(fact)
    result = p16_graph.build(facts)
    scope = digest(to_json([case_id, source.snapshot, body.revision, body.query, body.passages]))
    result.update(p17_graph.cross_review(result["events"], scope, body.cross))
    _, _, _, current = _ready(db, case_id, body.revision)
    for node in result["events"]:
        span = node["span"]
        if _quote(current, span) != span:
            raise HTTPException(409, DAMAGED)
    return {**result, "truncated": truncated}


def evidence_argument(db, case_id, body):
    from . import p17_argument as engine
    from .p12_governance import digest

    _check_input(body.query, question=True)
    if body.draft:
        _check_input(body.draft)
    if len(set(body.passages)) != len(body.passages):
        raise HTTPException(422, "请勿重复选择材料。")
    _, source, _, passages = _ready(db, case_id, body.revision)
    spans = {}
    seen = set()
    for pid in body.passages:
        p = _range(passages, pid)
        text = source.docs[p["document_id"]][1]
        for offset, sentence in engine.sentences(
            p["text"],
            cut_left=p["start"] > 0 and text[p["start"] - 1] not in engine.STOP,
            cut_right=p["end"] < len(text) and text[p["end"] - 1] not in engine.STOP,
        ):
            lo = p["start"] + offset
            if (p["document_id"], lo) in seen:
                continue
            seen.add((p["document_id"], lo))
            if len(spans) >= 40:
                raise HTTPException(422, "超过 40 个原句，请缩小选段。")
            key = f"S{len(spans) + 1}"
            spans[key] = _quote(
                passages, {"key": key, "passage_id": pid, "start": lo, "end": lo + len(sentence)}
            )
    if not spans:
        raise HTTPException(422, "选段没有完整原句，请更换选段。")
    db.rollback()
    token = digest([case_id, body.revision, body.query, body.passages, spans])
    if (body.draft or body.roles or body.selection is not None) and body.selection != token:
        raise HTTPException(422, "选段或问题已变化，请重新打开论证核对。")
    try:
        result = engine.outline(
            body.query, {k: v["quote"] for k, v in spans.items()}, body.roles, body.draft
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    _, _, _, current = _ready(db, case_id, body.revision)
    if any(_quote(current, span) != span for span in spans.values()):
        raise HTTPException(409, DAMAGED)
    return {**result, "sources": spans, "selection": token}


def evidence_layers(db, case_id, body):
    from . import p18_long

    _check_input(body.query, question=True)
    _, _, data, passages = _ready(db, case_id, body.revision)
    db.rollback()
    result = p18_long.analyze(body.query, passages, data)
    _, _, _, current = _ready(db, case_id, body.revision)
    for hit in result["items"]:
        p = _range(passages, hit.pop("passage_id"))
        ref = {"passage_id": p["id"], "start": p["start"], "end": p["end"]}
        span = _quote(passages, ref)
        if _quote(current, ref) != span:
            raise HTTPException(409, DAMAGED)
        hit["span"] = span
    return result
