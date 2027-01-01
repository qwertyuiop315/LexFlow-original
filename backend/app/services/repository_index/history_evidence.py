"""Case-owned observations from selected positions of a saved P4 trace.

The client sends identifiers, never prose, source coordinates or a claimed match.
Only the selected files can be kept independently of the working index.
"""

import sqlite3
from collections import defaultdict
from hashlib import sha256

from sqlalchemy.orm import object_session

from ... import models
from ...clock import utc_now
from ...utils import from_json, to_json
from ..evidence_cards import digest, edition
from . import catalog, evolution, fingerprints, fragment, matches, store

ENGINE = "repository-history-v1"
MAX_PAIRS = 12
MAX_SOURCES = MAX_PAIRS + 1
PROOF = ("name", "start", "end", "coverage", "method", "matched_tokens", "anchor_tokens", "ranges")
LIMIT = "仅限人工选定的版本和区间。不能认定创作时间、复制方向、代码权属或侵权。"


def _check(valid, message):
    if not valid:
        raise store.Busy(message)


def rows_for(db, case_id):
    return db.query(models.EvidenceArtifact).filter_by(
        case_id=case_id, engine=ENGINE, deleted_at=None
    )


def _union(groups, total):
    """Merge a single origin's spans before counting. End positions are exclusive."""
    result = []
    for a, b in sorted(groups):
        _check(0 <= a < b <= total, "所选词元区间无效")
        if result and result[-1][1] >= a:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def partition(total, hits, upstream, upstream_complete):
    """Sweep disjoint anchor coordinates; one token has one weight regardless of copy count."""
    events = defaultdict(list)
    events[0] = []
    events[total] = []
    for key, spans in [(-1, upstream), *((i, h["anchor_tokens"]) for i, h in enumerate(hits))]:
        for a, b in _union(spans, total):
            events[a].append((key, True))
            events[b].append((key, False))
    active = set()
    covered = shared = repeated = last = 0
    segments = []
    for offset, changes in sorted(events.items()):
        if offset > last:
            positions = sorted(active - {-1})
            count = offset - last
            if positions:
                covered += count
                shared += count if -1 in active else 0
                repeated += count if len(positions) > 1 else 0
            segments.append(
                {"start": last, "end": offset, "hits": positions, "upstream": -1 in active}
            )
        for key, opening in changes:
            if opening:
                active.add(key)
            else:
                active.remove(key)
        last = offset
    return {
        "covered_tokens": covered,
        "total_tokens": total,
        "shared_upstream": shared,
        "unresolved": total - covered,
        "unique_without_upstream": covered - shared if upstream_complete else None,
        "repeated_tokens": repeated,
        "segments": segments,
    }


def _loc(ref, version):
    batch = next(b for b in version["batches"] if b["batch"] == ref["batch"])
    return {
        **ref,
        "version": version["id"],
        "label": version["label"],
        "snapshot_hash": batch["sha256"] or ref["digest"],
    }


def _metadata(trace, sha, selected, retained):
    versions = trace["versions"]
    anchor = trace["anchor"]
    size = anchor["token_count"]
    nodes = {n["id"]: n for n in versions}
    anchor = _loc(anchor, nodes[anchor["version"]])
    wanted = {(p.version, p.position) for p in selected}
    if len(wanted) != len(selected) or not 1 <= len(wanted) <= MAX_PAIRS:
        raise ValueError("请选择 1 至 12 个不同的目标位置")
    if any(k == anchor["version"] for k, _ in wanted):
        raise ValueError("请选择起始材料以外的版本")
    hits = []
    origins = []
    upstream = []
    for node in versions:
        key = node["id"]
        for pos, h in enumerate(node["hits"]):
            if node["side"] == "U":
                upstream.extend(h["anchor_tokens"])
            if (key, pos) in wanted:
                hits.append({**_loc(h, node), "position": pos})
        origins.append(
            {
                **{
                    k: node[k]
                    for k in (
                        "id",
                        "side",
                        "label",
                        "kind",
                        "observed",
                        "commit",
                        "reference",
                        "parents",
                        "missing",
                        "warnings",
                        "limitations",
                    )
                },
                "gap": bool(node["limited"] or node["warnings"]),
                "selected": sum(1 for k, _ in wanted if k == key),
                "available": len(node["hits"]),
            }
        )
    if len(hits) != len(wanted):
        raise ValueError("有目标位置不在所选追踪记录中")
    u_nodes = [n for n in origins if n["side"] == "U"]
    complete = bool(u_nodes) and not any(n["gap"] for n in u_nodes)
    upstream = _union(upstream, size)
    sources = {}
    for ref in (anchor, *hits):
        sources.setdefault(
            ref["digest"],
            {
                k: ref[k]
                for k in (
                    "version",
                    "side",
                    "label",
                    "batch",
                    "path",
                    "name",
                    "digest",
                    "start",
                    "end",
                )
            },
        )
    return {
        **{k: trace[k] for k in ("engine", "matcher", "parser", "index_id", "case_id", "revision")},
        "title": trace["plan"]["title"],
        "sha": sha,
        "retained": retained,
        "anchor": anchor,
        "hits": hits,
        "sources": list(sources.values()),
        "versions": origins,
        "gap": any(n["gap"] for n in origins),
        "upstream": bool(upstream),
        "upstream_complete": complete,
        "upstream_spans": upstream,
        "analysis": partition(size, hits, upstream, complete),
    }


def base_for(r):
    count = 1 + len({h["version"] for h in r["hits"]})
    intervals = sum(len(h["ranges"]) for h in r["hits"])
    caveats = [LIMIT]
    if r["gap"]:
        caveats.append("追踪范围有缺口，未检查部分仍待核对。")
    if r["upstream"]:
        caveats.append("共同上游有对应，需核对来源和许可。")
    if not r["upstream_complete"]:
        caveats.append("上游未提供或覆盖不完整。")
    return {
        "schema": "lexflow.software.cards.v1",
        "result_sha256": digest(r),
        "run_id": r["index_id"] + "/" + r["sha"],
        "reading": "仅核验选定位置，未选候选与程序推断的事件不作为采纳结论。",
        "cards": [
            {
                "id": "S28",
                "title": "演变记录选定区间",
                "observation": f"已复核版本 {count} 份，已定位对应区间 {intervals} 段。",
                "support": "仅可说明选定版本存在可回查的源码对应位置。",
                "limit": "".join(caveats),
            }
        ],
    }


def locations_for(payload):
    r = payload["repository_history"]
    return {
        "S28": [
            {
                "side": loc["side"],
                "path": loc["path"],
                "label": loc["label"],
                "start": span[axis][0],
                "end": span[axis][1],
                "file_hash": loc["digest"],
                "snapshot_hash": loc["snapshot_hash"],
            }
            for h in r["hits"]
            for span in h["ranges"]
            for axis, loc in (("left", r["anchor"]), ("right", h))
        ]
    }


def _index_files(idx, r):
    data = {}
    with idx.connect() as conn:
        conn.execute("BEGIN")
        evolution._check(conn, r["revision"])
        for loc in (r["anchor"], *r["hits"]):
            data[loc["digest"]] = idx._source(conn, loc)
    return data


def _store_bytes(db, item, data):
    _check(db.get_bind().dialect.name == "sqlite", "独立留存仅支持本机 SQLite")
    for key, raw in data.items():
        db.add(models.RepositoryHistorySource(artifact_id=item.id, digest=key, data=raw))


def add(db, case_id, body):
    idx = store.Repository(catalog.root(db), case_id, body.index_id)
    with idx.guard():
        stored = evolution.saved(idx, body.sha)
        _check(not stored["stale"], "追踪已过期，请重新选择版本并保存")
        plan = evolution.Trace.model_validate(stored["report"]["plan"])
        with idx.connect() as conn:
            conn.execute("BEGIN")
            trace = evolution._build(conn, idx, plan)
        _check(trace["case_id"] == case_id and digest(trace) == body.sha, "追踪记录与原件复算不符")
        r = _metadata(trace, body.sha, body.selected, body.retained)
        key = digest(r)
        existing = rows_for(db, case_id).filter_by(derived_sha256=key).first()
        if existing:
            return existing
        item = models.EvidenceArtifact(
            case_id=case_id,
            engine=ENGINE,
            created_by="repository-history",
            title=("版本演变 · " + r["title"])[:240],
            artifact_type="comparison",
            source_type="case_material",
            status="pending_review",
            storage_policy="local_case_store" if r["retained"] else "external_reference",
            source_sha256=r["anchor"]["digest"],
            derived_sha256=key,
            payload=to_json({"repository_history": r}),
        )
        db.add(item)
        db.flush()
        if r["retained"]:
            _store_bytes(db, item, _index_files(idx, r))
        db.commit()
        return item


def report_of(item, payload):
    r = payload.get("repository_history") if isinstance(payload, dict) else None
    _check(
        isinstance(r, dict)
        and item.engine == ENGINE
        and not item.deleted_at
        and item.case_id == r.get("case_id")
        and digest(r) == item.derived_sha256
        and isinstance(r.get("anchor"), dict)
        and item.source_sha256 == r["anchor"].get("digest")
        and type(r.get("retained")) is bool
        and item.storage_policy == ("local_case_store" if r["retained"] else "external_reference"),
        "演变归档与摘要不符，暂停使用",
    )
    return r


def _current(db, item, r):
    _check(item.status not in {"superseded", "invalid"}, "原索引材料已更新，仅供回看")
    _check(
        (r["engine"], r["matcher"], r["parser"])
        == (evolution.VERSION, fragment.VERSION, fingerprints.VERSION),
        "核对规则已更新，请重新追踪后复核",
    )
    idx = store.Repository(catalog.root(db), item.case_id, r["index_id"])
    if idx.path.is_file():
        try:
            saved = evolution.saved(idx, r["sha"])
            _check(not saved["stale"], "原追踪已失效，请重新追踪后复核")
        except (OSError, sqlite3.Error) as exc:
            raise store.Busy("原追踪无法核验") from exc
    else:
        _check(r["retained"], "原索引不存在且未独立留存，补交仅供临时复验")
    return idx


def _expected(r):
    return {ref["digest"] for ref in (r["anchor"], *r["hits"])}


def _retained(db, item, r):
    stored = db.query(
        models.RepositoryHistorySource.digest, models.RepositoryHistorySource.data
    ).filter_by(artifact_id=item.id)
    data = dict(stored.all())
    _check(
        set(data) == _expected(r)
        and all(sha256(raw).hexdigest() == key for key, raw in data.items()),
        "独立留存原件缺失或异常，须补交全部同摘要原件",
    )
    return data


def originals(db, item, r):
    idx = _current(db, item, r)
    return _retained(db, item, r) if r["retained"] else _index_files(idx, r)


def reproduce(r, data):
    """Reparse every *selected* file. Unretained background data is never inferred."""
    _check(
        r["matcher"] == fragment.VERSION
        and r["parser"] == fingerprints.VERSION
        and r["engine"] == evolution.VERSION,
        "规则版本已变化，无法按原规则复验",
    )
    _check(
        set(data) == _expected(r)
        and all(sha256(raw).hexdigest() == key for key, raw in data.items()),
        "请提供清单中的全部同摘要原件",
    )
    anchor = r["anchor"]
    f = fragment.Fragment(anchor["path"], data[anchor["digest"]], anchor["start"], anchor["end"])
    _check(f.token_count == anchor["token_count"] and f.name == anchor["name"], "起始片段已变化")
    scanned = {}
    for h in r["hits"]:
        key = h["path"], h["digest"]
        if key not in scanned:
            scanned[key] = f.scan(h["path"], data[h["digest"]])["hits"]
        _check(
            any(all(hit[k] == h[k] for k in PROOF) for hit in scanned[key]), "原件未能复现已选位置"
        )
    _check(
        r["analysis"]
        == partition(f.token_count, r["hits"], r["upstream_spans"], r["upstream_complete"]),
        "覆盖区间与归档不一致",
    )


def preview(db, item, position):
    r = report_of(item, from_json(item.payload, {}))
    if not 0 <= position < len(r["hits"]):
        raise FileNotFoundError
    data = originals(db, item, r)
    reproduce(r, data)

    def excerpt(loc):
        rows = (
            data[loc["digest"]]
            .decode("utf-8-sig")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .split("\n")
        )
        return "\n".join(rows[loc["start"] - 1 : loc["end"]])

    h = r["hits"][position]
    return {"left": excerpt(r["anchor"]), "right": excerpt(h), "verification": h}


def recheck(db, item, uploads, restore):
    r = report_of(item, from_json(item.payload, {}))
    if len(uploads) != len(_expected(r)):
        raise ValueError("请按文件摘要去重，补交清单上的全部文件")
    data = {}
    for upload in uploads:
        raw = upload.file.read(fingerprints.MAX_BYTES + 1)
        if len(raw) > fingerprints.MAX_BYTES:
            raise ValueError("单个源码文件不得超过 512 KiB")
        data[sha256(raw).hexdigest()] = raw
    reproduce(r, data)
    if restore:
        _check(r["retained"], "本次归档未授权独立留存源码")
        _current(db, item, r)
        # Acquire a write claim before replacing any original. Respect a concurrent
        # deletion, update or withdrawal, even if this request started earlier.
        changed = (
            db.query(models.EvidenceArtifact)
            .filter_by(
                id=item.id,
                deleted_at=None,
                payload=item.payload,
                status=item.status,
                derived_sha256=item.derived_sha256,
            )
            .update({"updated_at": utc_now()}, synchronize_session=False)
        )
        _check(changed == 1, "归档已更新，请重新核对")
        db.query(models.RepositoryHistorySource).filter_by(artifact_id=item.id).delete()
        _store_bytes(db, item, data)
        db.commit()
    return {"verified": True, "restored": restore}


def _issue(db, item, identifier, key):
    issue = (
        db.query(models.CaseIssue)
        .filter_by(id=identifier, case_id=item.case_id, status="人工确认")
        .first()
    )
    _check(
        issue and matches.issue_key(issue) == key, "所关联争点已变化，须重新选择或解除关联并复核"
    )
    return issue


def _receipt(rev, meta):
    proof = {k: v for k, v in meta.items() if k != "receipt"}
    return digest(
        [
            rev.artifact_id,
            rev.id,
            rev.decision,
            rev.reviewer,
            rev.note,
            rev.reviewed_at.isoformat(timespec="microseconds"),
            proof,
        ]
    )


def _history(item, payload):
    entries = payload.get("explanation_reviews", {})
    previous = 0
    last = None
    _check(isinstance(entries, dict) and len(entries) == len(item.reviews), "历史复核记录缺失")
    for rev in item.reviews:
        meta = entries.get(str(rev.id), {})
        _check(
            isinstance(meta, dict)
            and meta.get("previous") == previous
            and meta.get("receipt") == _receipt(rev, meta),
            "历史复核记录与归档不符",
        )
        previous = rev.id
        last = meta
    return last


def decision(db, item, body):
    before = item.payload
    payload = from_json(before, {})
    r = report_of(item, payload)
    _history(item, payload)
    card = edition(base_for(r))
    _check(
        body.sha256 == card["sha256"]
        and body.previous == (item.reviews[-1].id if item.reviews else 0),
        "复核版本已变化，请刷新后再提交",
    )
    adopting = body.decision == "confirmed"
    if adopting:
        if sorted(body.checked) != list(range(len(r["hits"]))):
            raise ValueError("请逐一对照并确认全部所选位置")
        if body.issue_id is not None and body.direction == "pending":
            raise ValueError("关联争点时请明确支持或反向，待核材料不应采纳")
        reproduce(r, originals(db, item, r))
    entry = {
        "tip": card["tip"],
        "sha256": card["sha256"],
        "reason": body.reason,
        "previous": body.previous,
        "checked": sorted(body.checked) if adopting else [],
    }
    if body.issue_id is not None and adopting:
        linked = _issue(db, item, body.issue_id, body.issue_key)
        entry["issue"] = {
            "id": linked.id,
            "key": body.issue_key,
            "title": linked.title,
            "direction": body.direction,
        }
    rev = models.EvidenceReview(
        artifact_id=item.id, decision=body.decision, reviewer=body.reviewer, note=body.note
    )
    db.add(rev)
    db.flush()
    entry["receipt"] = _receipt(rev, entry)
    payload.setdefault("explanation_reviews", {})[str(rev.id)] = entry
    status = "confirmed" if adopting else "pending_review"
    changed = (
        db.query(models.EvidenceArtifact)
        .filter_by(
            id=item.id,
            deleted_at=None,
            payload=before,
            status=item.status,
            derived_sha256=item.derived_sha256,
        )
        .update(
            {
                "payload": to_json(payload),
                "updated_at": utc_now(),
                "status": status if item.status != "superseded" else "superseded",
            },
            synchronize_session=False,
        )
    )
    if changed != 1:
        db.rollback()
        raise store.Busy("复核记录已变化，请刷新")
    db.commit()
    db.refresh(item)


def verify(item, payload):
    db = object_session(item)
    _check(db is not None, "请在案件中核对这份记录")
    r = report_of(item, payload)
    _check(
        item.status == "confirmed" and item.reviews and item.reviews[-1].decision == "confirmed",
        "尚无有效的采纳决定",
    )
    meta = _history(item, payload)
    base = base_for(r)
    current = edition(base)
    _check(
        meta["sha256"] == current["sha256"]
        and meta["tip"] == current["tip"]
        and meta["checked"] == list(range(len(r["hits"]))),
        "采纳时的记录与当前版本不一致",
    )
    if issue := meta.get("issue"):
        _issue(db, item, issue["id"], issue["key"])
    try:
        originals(db, item, r)
    except (sqlite3.Error, OSError) as exc:
        raise store.Busy("未能核对已选原件，暂停引用") from exc
    return base


def render(db, item):
    payload = from_json(item.payload, {})
    r = report_of(item, payload)
    latest = _history(item, payload)
    reviews = [
        {
            "id": rev.id,
            "reviewer": rev.reviewer,
            "note": rev.note,
            "decision": rev.decision,
            "time": rev.reviewed_at,
            **payload["explanation_reviews"][str(rev.id)],
        }
        for rev in item.reviews
    ]
    missing = False
    can_check = True
    warning = None
    try:
        _current(db, item, r)
        if r["retained"]:
            try:
                _retained(db, item, r)
            except store.Busy:
                missing = True
                raise
        else:
            originals(db, item, r)
    except (ValueError, OSError, sqlite3.Error) as exc:
        warning = str(exc) if isinstance(exc, store.Busy) else "原件暂时不可读取，暂停引用"
        can_check = False
    if can_check and latest and item.status == "confirmed" and (link := latest.get("issue")):
        try:
            _issue(db, item, link["id"], link["key"])
        except store.Busy as exc:
            warning = str(exc)
    return {
        "id": item.id,
        "title": item.title,
        "status": item.status,
        "card": edition(base_for(r)),
        "reviews": reviews,
        "report": r,
        "digest": item.derived_sha256,
        "warning": warning,
        "missing": missing,
        "can_check": can_check,
        "created": item.created_at,
    }


def public(db, item):
    payload = from_json(item.payload, {})
    base = verify(item, payload)
    r = payload["repository_history"]
    reproduce(r, originals(db, item, r))
    # Explicit allowlist. Paths, labels, times, source digests, case/issue ids
    # and all free text from the reviewer remain internal.
    aliases = {r["anchor"]["version"]: 1}
    files = {}
    points = []
    for h in r["hits"]:
        n = aliases.setdefault(h["version"], len(aliases) + 1)
        file = files.setdefault((h["version"], h["batch"], h["path"]), len(files) + 1)
        points.append({"version": n, "file": file, "method": h["method"], "ranges": h["ranges"]})
    latest = _history(item, payload)
    a = r["analysis"]
    release = {
        "schema": "lexflow.history.statement.v1",
        "anchor": {"version": 1, "lines": [r["anchor"]["start"], r["anchor"]["end"]]},
        "positions": points,
        "observation": base["cards"][0]["observation"],
        "limit": base["cards"][0]["limit"],
        "direction": latest.get("issue", {}).get("direction", "unlinked"),
        "reason": latest["reason"],
        "coverage": {
            "selected": a["covered_tokens"],
            "total": a["total_tokens"],
            "also_in_upstream": a["shared_upstream"],
            "upstream_complete": r["upstream_complete"],
        },
        "note": "仅核对所选位置。版本编号仅作区分，不代表时间顺序。共同上游统计来自追踪快照，不对未选原件重新鉴定。",
    }
    return {"statement": release, "sha256": digest(release)}


def invalidate(db, case_id, idx):
    """Preserve invalidation across a later deletion of the external index."""
    revision = idx.summary()["revision"]
    for item in rows_for(db, case_id).filter(models.EvidenceArtifact.status != "superseded"):
        payload = from_json(item.payload, {})
        r = payload.get("repository_history") if isinstance(payload, dict) else None
        if not isinstance(r, dict) or r.get("index_id") != idx.id:
            continue
        stale = r.get("revision") != revision
        if not stale:
            try:
                stale = evolution.saved(idx, r["sha"])["stale"]
            except (OSError, KeyError, TypeError, ValueError):
                stale = True
        if stale:
            item.status = "superseded"
            item.updated_at = utc_now()
    db.commit()
