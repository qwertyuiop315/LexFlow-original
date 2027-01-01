"""Recipient-scoped, separately authorized transfer of numeric ranking preferences.

No corpus, adapter or individual row is copied to a recipient. A version pins a
recipe and a digest of the grants. Refit in memory only while grants are live.
"""

import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import product
from uuid import uuid4

import numpy as np
from fastapi import HTTPException

from ..clock import utc_now
from ..utils import to_json
from . import learning_ranker as ranker
from .outbound_guard import PLACEHOLDER, exposed_identifiers

RECIPE = "loo-2"
INVALID = "来源授权、脱敏材料或样本已变化，请清除版本后重新评测。"


def live(t):
    # Old unrestricted grants have no explicit audience or expiry. Fail closed.
    if not (t.get("grant") and t.get("audience") and t.get("expires_at")):
        return False
    try:
        return (
            datetime.fromisoformat(t["granted_at"].removesuffix("Z"))
            <= utc_now()
            < datetime.fromisoformat(t["expires_at"].removesuffix("Z"))
        )
    except (TypeError, ValueError, AttributeError, KeyError):
        return False


def revoke(t):
    for field in ("grant", "audience", "expires_at", "granted_at"):
        t.pop(field, None)


def check_copies(texts):
    for text in texts:
        normalized = PLACEHOLDER.sub(" ", unicodedata.normalize("NFKC", text))
        cleaned = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
        compact = re.sub(r"(?<=\d)[\s‐‑–—-]+(?=\d)", "", cleaned)
        if exposed_identifiers([cleaned, compact]) or re.search(
            r"[\w.+-]\s*@\s*[\w-]+\s*\.\s*[a-zA-Z]", cleaned
        ):
            raise HTTPException(422, "脱敏副本疑似残留联系方式或敏感号码，请复核后再授权。")


def consent(data, body, audience, *, revoke_only=False):
    t = data.setdefault("transfer", {})
    if not body.confirmed:
        raise HTTPException(422, "请明确确认跨案学习授权范围。")
    if revoke_only and (
        (body.contribute and (not live(t) or audience)) or (body.receive and not t.get("receive"))
    ):
        raise HTTPException(409, "请先重建案卷记忆才能新增授权。")
    if body.contribute:
        if not data.get("learning"):
            raise HTTPException(403, "请先开启本案学习并核对标注。")
        if audience:
            now = utc_now()
            t.update(
                grant=uuid4().hex,
                audience=audience,
                granted_at=now.isoformat() + "Z",
                expires_at=(now + timedelta(days=body.days)).isoformat() + "Z",
            )
        elif not live(t):
            raise HTTPException(422, "请指定接收案件与授权天数。")
    else:
        revoke(t)
    t["receive"] = body.receive
    if not body.receive:
        t.pop("model", None)
    t["confirmed_at"] = utc_now().isoformat() + "Z"


def overview(data, valid=False):
    t = data.get("transfer", {})
    model = t.get("model", {})
    active = live(t)
    return {
        "contribute": active,
        "expired": bool(t.get("grant")) and not active,
        "recipients": sorted(int(k) for k in t.get("audience", {})),
        "expires_at": t.get("expires_at"),
        "receive": bool(t.get("receive")),
        "version": model.get("version", 0),
        "donors": model.get("donors", []),
        "status": ("invalid" if model and not valid else model.get("status", "empty")),
        "metrics": model.get("metrics") if valid else None,
    }


def collect(donors, read, pin=None):
    # Check the permission before consulting any source documents. Expose no
    # distinction between a missing, deleted, stale or unauthorized source.
    grants, batches = [], []
    try:
        for donor in donors:
            grant, samples = read(donor)
            if not grant:
                raise ValueError
            grants.append(grant)
            batches.append(samples)
    except (HTTPException, KeyError, TypeError, ValueError):
        raise HTTPException(409, INVALID) from None
    stamp = sha256(to_json([RECIPE, donors, grants]).encode()).hexdigest()
    if pin is not None and stamp != pin:
        raise HTTPException(409, INVALID)
    return stamp, batches


def _batch(samples, seen):
    groups = defaultdict(list)
    sources = set()
    for i, sample in enumerate(samples):
        groups[sample["question"]].append(i)
        sources.update(sample["sources"])
    if not sources.isdisjoint(seen):
        raise HTTPException(422, "不同来源案含重复引文，请改选互相独立的案件。")
    seen.update(sources)
    pairs, mass = [], []
    for group in groups.values():
        pos = [i for i in group if samples[i]["positive"]]
        neg = [i for i in group if not samples[i]["positive"]]
        valid = [
            (i, j)
            for i, j in product(pos, neg)
            if set(samples[i]["sources"]).isdisjoint(samples[j]["sources"])
        ]
        pairs.extend(valid)
        mass.extend(
            (2 if samples[i]["hard"] or samples[j]["hard"] else 1) / len(valid) for i, j in valid
        )
    if not pairs:
        raise HTTPException(422, "每个来源案至少需要一对同题且引文独立的正负标注。")
    matrix = np.asarray([s["x"] for s in samples], dtype=float)
    if matrix.shape != (len(samples), 17) or not np.all((matrix >= 0) & (matrix <= 1)):
        raise HTTPException(409, INVALID)
    # Only numeric features, local pair indices and normalized weights reach fit.
    return matrix, np.asarray(pairs), np.asarray(mass) / sum(mass)


def prepare(batches):
    seen = set()
    return [_batch(samples, seen) for samples in batches]


def fit(folds):
    rows, pairs, mass = [], [], []
    offset = 0
    for x, indices, importance in folds:
        rows.append(x)
        pairs.append(indices + offset)
        mass.append(importance)
        offset += len(x)
    a, b = ranker._fit(np.concatenate(rows), np.concatenate(pairs), np.concatenate(mass))
    return {"a": a, "b": b, "version": 1}


def evaluate(folds):
    # Macro average, one vote per source case, never split a case by row.
    baseline, candidate = [], []
    for k, (rows, pairs, _) in enumerate(folds):
        model = fit(folds[:k] + folds[k + 1 :])
        pos, neg = pairs.T
        for dest, weights in ((baseline, None), (candidate, model)):
            values = ranker._predict(rows, ranker._adapter(weights))
            dest.append(float(np.mean(values[pos] > values[neg])))
    before, after = float(np.mean(baseline)), float(np.mean(candidate))
    passed = (
        after >= 0.75
        and after > before
        and all(a >= b for a, b in zip(candidate, baseline, strict=True))
    )
    n = sum(len(pairs) for _, pairs, _ in folds)
    return {
        "train_pairs": n,
        "cases": len(folds),
        "min_delta": min(a - b for a, b in zip(candidate, baseline, strict=True)),
        "test_pairs": n,
        "baseline": before,
        "candidate": after,
        "passed": passed,
        "reason": "逐案留出，平均准确率达到 75%，优于基线且各案均未退步。"
        if passed
        else "逐案留出需达到 75%，严格优于基线，且各案均不能退步。",
    }
