"""Bounded, case-scoped index of sampled hashes and artifact identifiers."""

from array import array
from collections import OrderedDict
from threading import Lock

from sqlalchemy import func, select

from ... import models
from ...utils import from_json
from ..software_comparison import verify
from ..software_insights import estimate

_cache = OrderedDict()
lock = Lock()
MAX_REPORTS = 10000


def search(db, case_ids, query, signature):
    model = models.EvidenceArtifact
    review = models.EvidenceReview
    latest = (
        select(review.decision)
        .where(review.artifact_id == model.id)
        .order_by(review.id.desc())
        .limit(1)
        .correlate(model)
        .scalar_subquery()
    )
    scoped = (
        db.query(model)
        .filter(
            func.coalesce(latest, "") != "rejected",
            model.case_id.in_(case_ids),
            model.status.in_(["pending_review", "confirmed"]),
            model.deleted_at.is_(None),
            model.engine == "os-compare-v1",
            model.created_by == "software-comparison",
            model.artifact_type == "comparison",
        )
        .order_by(model.id.desc())
    )
    db_key = id(db.get_bind())
    rows = (
        scoped.with_entities(model.id, model.case_id, model.derived_sha256)
        .limit(MAX_REPORTS + 1)
        .all()
    )
    truncated = len(rows) > MAX_REPORTS
    ids = {row.id: (row.case_id, row.derived_sha256) for row in rows[:MAX_REPORTS]}
    # Store complete 64-bit fingerprints to avoid collisions on the short prefixes of bottom-k sketches.
    requested = {int(k, 16) for k in signature["keys"]}
    candidates = set()
    invalid = 0
    pending = []
    for artifact_id, (case_id, digest) in ids.items():
        key = (db_key, case_id, artifact_id, digest)
        if key not in _cache:
            pending.append(artifact_id)
    for start in range(0, len(pending), 64):
        for row in scoped.filter(model.id.in_(pending[start : start + 64])):
            try:
                payload = from_json(row.payload, {})
                verify(row, payload)
                entries = [
                    (
                        p["sha256"],
                        array(
                            "Q", (int(k, 16) for k in (p.get("sketch") or {}).get("keys", [])[:256])
                        ),
                    )
                    for p in payload["software_report"]["profiles"][:2]
                ]
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                invalid += 1
                continue
            _cache[db_key, row.case_id, row.id, row.derived_sha256] = entries
    for artifact_id, (case_id, digest) in ids.items():
        for sha, buckets in _cache.get((db_key, case_id, artifact_id, digest), []):
            if sha == query or not requested.isdisjoint(buckets):
                candidates.add(artifact_id)
                break
    while len(_cache) > MAX_REPORTS:
        _cache.popitem(last=False)
    matches = []
    ordered = sorted(candidates, reverse=True)
    for start in range(0, len(ordered), 64):
        for row in scoped.filter(model.id.in_(ordered[start : start + 64])):
            try:
                payload = from_json(row.payload, {})
                verify(row, payload)
                for p in payload["software_report"]["profiles"][:2]:
                    exact = p["sha256"] == query
                    score = 1 if exact else estimate(signature, p.get("sketch"))
                    if score:
                        matches.append(
                            {
                                "case_id": row.case_id,
                                "artifact_id": row.id,
                                "name": p["name"],
                                "exact": exact,
                                "score": score,
                            }
                        )
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                invalid += 1
    matches.sort(key=lambda item: (-item["score"], -item["exact"], -item["artifact_id"]))
    return {
        "scanned": len(ids),
        "invalid": invalid,
        "truncated": truncated,
        "rebuilt": len(pending),
        "matches": matches[:30],
    }
