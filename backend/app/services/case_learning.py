"""Opt-in, case-scoped preference learning. Stored inside the versioned dossier.

All features and labels refer to source-checked report groups. Neither this module
nor the optimizer has a network client, an ORM session or a process-wide model.
"""

import re
import unicodedata
from collections import defaultdict
from hashlib import sha256

from fastapi import HTTPException

from ..clock import utc_now
from ..utils import to_json
from . import learning_ranker as ranker

MAX_LABELS = 240
MAX_VERSIONS = 10


def _stamp():
    return utc_now().isoformat() + "Z"


def _cluster(value):
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return sha256(re.sub(r"\s+", "", normalized).encode()).hexdigest()


def _identity(query, finding):
    # Labels distinguish case-sensitive and whitespace-sensitive code. Only the
    # anti-leakage split uses a looser identity for similar text.
    quotes = sorted(ref["quote"] for ref in finding["refs"])
    key = sha256(to_json([query, quotes]).encode()).hexdigest()
    return key, _cluster(query), sorted({_cluster(quote) for quote in quotes})


def _x(query, finding, position):
    return ranker.features(
        query, finding["kind"], [ref["quote"] for ref in finding["refs"]], position
    )


def _priority(finding):
    if finding.get("disputed") or "各方意见不一致" in finding["reason"]:
        return "模型意见分歧"
    if finding["kind"] == "difference" and "待核对" in finding["reason"]:
        return "差异待核对"
    if finding["kind"] == "counter":
        return "反向线索"
    return ""


def _active(store):
    return next((v for v in store["versions"] if v["status"] == "active"), None)


def order(data, report, hydrated):
    """Rank before assigning model group numbers. Never remove or synthesize a hit."""
    store = data.get("learning")
    active = _active(store) if store else None
    if not active:
        return
    report["rank_version"] = active["id"]
    reorder(active["weights"], report, hydrated)


def reorder(weights, report, hydrated):
    scores = []
    for i, (item, view) in enumerate(zip(report["findings"], hydrated["findings"], strict=True)):
        item["original_position"] = i + 1
        scores.append(ranker.score(weights, _x(report["query"], view, i)))
    indices = sorted(range(len(scores)), key=lambda i: -scores[i])
    if len(indices) > 1:
        # Prioritize the closest pair relative to the report's own score range.
        gaps = [(scores[a] - scores[b], a, b) for a, b in zip(indices, indices[1:], strict=False)]
        gap, first, second = min(gaps)
        if gap <= 0.1 * (max(scores) - min(scores)):
            for i in (first, second):
                report["findings"][i]["uncertain"] = True
    report["findings"] = [report["findings"][i] for i in indices]


def overview(store=None, reports=()):
    samples = store["samples"] if store else {}
    visible = set()
    for report in reports:
        report.setdefault("rank_version", 0)
        for i, finding in enumerate(report["findings"]):
            finding.setdefault("original_position", i + 1)
            key, _, _ = _identity(report["query"], finding)
            visible.add(key)
            finding["label"] = samples.get(key, {}).get("label")
            finding["priority"] = (
                ""
                if finding["label"]
                else (_priority(finding) or ("排序接近" if finding.get("uncertain") else ""))
            )
    grouped = defaultdict(list)
    for sample in samples.values():
        grouped[sample["question"]].append(sample)
    # A two-source comparison and a single hit from that comparison must
    # not create a preference pair against the same evidence.
    pairs = [
        sum(
            set(p["sources"]).isdisjoint(n["sources"])
            for p in group
            if p["positive"]
            for n in group
            if not n["positive"]
        )
        for group in grouped.values()
    ]
    positive = sum(s["positive"] for s in samples.values())
    versions = store["versions"] if store else []
    return {
        "enabled": bool(store),
        "positive": positive,
        "negative": len(samples) - positive,
        "hard": sum(s["hard"] for s in samples.values()),
        "topics": sum(bool(n) for n in pairs),
        "pairs": sum(pairs),
        "active": next((v["id"] for v in versions if v["status"] == "active"), 0),
        "versions": [
            {k: v[k] for k in ("id", "created_at", "status", "metrics")} for v in versions
        ],
        "archive": [
            {"id": key, "label": s["label"], "created_at": s["created_at"]}
            for key, s in samples.items()
            if key not in visible
        ],
    }


def _expire_candidates(store):
    store["versions"] = [v for v in store["versions"] if v["status"] != "candidate"]


def _forget(store, key):
    if key not in store["samples"]:
        raise HTTPException(404, "本案中没有该标注。")
    del store["samples"][key]
    store["versions"].clear()


def _label(store, report, index, label) -> bool:
    if not report or not 0 <= index < len(report["findings"]):
        raise HTTPException(404, "本案中没有该报告或引文组。")
    finding = report["findings"][index]
    key, topic, sources = _identity(report["query"], finding)
    samples = store["samples"]
    if label is None:
        _forget(store, key)
        return True
    if key in samples:
        if samples[key]["label"] == label:
            return False
        _forget(store, key)
    if len(samples) >= MAX_LABELS:
        raise HTTPException(409, "已达 240 条标注上限，请先删除不再需要的样本。")
    _expire_candidates(store)
    samples[key] = {
        "topic": topic,
        "question": sha256(report["query"].encode()).hexdigest(),
        "sources": sources,
        "label": label,
        "created_at": _stamp(),
        "positive": label == "accept",
        "hard": label == "correct" or bool(_priority(finding)) or bool(finding.get("uncertain")),
        "x": _x(report["query"], finding, finding.get("original_position", index + 1) - 1),
    }
    return True


def _train(data, store):
    active = _active(store)
    try:
        result = ranker.train(
            list(store["samples"].values()), active["weights"] if active else None
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    _expire_candidates(store)
    data["version_seq"] = data.get("version_seq", 0) + 1
    versions = store["versions"]
    if len(versions) >= MAX_VERSIONS:
        versions.remove(next(v for v in versions if v["status"] != "active"))
    passed = result["metrics"]["passed"]
    versions.append(
        {
            "id": data["version_seq"],
            "created_at": _stamp(),
            "metrics": result["metrics"],
            "status": "candidate" if passed else "rejected",
            "weights": result["weights"] if passed else None,
        }
    )


def _activate(store, version, promote):
    active = _active(store)
    if not promote and not version and not active:
        raise HTTPException(409, "当前已使用基线排序。")
    if promote or version:
        selected = next((v for v in store["versions"] if v["id"] == version), None)
        expected = "candidate" if promote else "retired"
        if not selected or selected["status"] != expected or not selected["metrics"]["passed"]:
            raise HTTPException(409, "版本不符合启用条件，请刷新并核对评测结果。")
        selected["status"] = "active"
    if active:
        active["status"] = "retired"
    _expire_candidates(store)


def apply(data, action, body, report=None) -> bool:
    """Report whether the samples pinned by cross-case grants changed."""
    if action == "consent":
        data.setdefault("learning", {"samples": {}, "versions": []})
        return False
    store = data.get("learning")
    if not store:
        raise HTTPException(403, "请先明确授权本案本地排序学习。")
    if action == "label":
        return _label(store, report, body.finding_index, body.label)
    elif action == "forget":
        _forget(store, body.id)
        return True
    elif action == "train":
        _train(data, store)
    elif action in ("promote", "rollback"):
        _activate(store, body.version, action == "promote")
    else:
        raise ValueError("Unknown learning operation")
    return False
