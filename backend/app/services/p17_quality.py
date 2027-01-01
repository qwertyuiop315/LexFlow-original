"""Deterministic scheduling of already admitted pairs. Never adds or drops rows."""

from collections import Counter, defaultdict
from itertools import groupby

from .p12_governance import _key, digest
from .p14_governance import ERRORS

POLICY = "lexflow-p17-deficit-schedule-v1"


def difficulty(row):
    """Lexical review cues, not judgements of model error or legal correctness."""
    good, bad = (_key(row[name]) for name in ("chosen", "rejected"))
    if good == bad:
        return "citation_only"
    if good == "材料不足":
        return "unsupported_answer"
    if bad == "材料不足":
        return "over_abstention"
    a, b = Counter(good), Counter(bad)
    if a == b:
        return "order_sensitive"
    if 8 * sum((a & b).values()) >= 3 * (len(good) + len(bad)):
        return "near_wording"
    return "other"


def _runs(rows):
    return max(sum(1 for _ in g) for _, g in groupby(rows, key=lambda r: r["error_kind"]))


def schedule(rows):
    """Smooth weighted round-robin, stable within class; dev never steers order."""
    train = [r for r in rows if r["split"] == "train"]
    dev = [r for r in rows if r["split"] == "dev"]
    if (
        not train
        or not dev
        or len(train) + len(dev) != len(rows)
        or len({r["id"] for r in rows}) != len(rows)
    ):
        raise ValueError("训练及开发样本须非空、唯一且分区明确。")
    queues = defaultdict(list)
    for r in reversed(train):
        if r["error_kind"] not in ERRORS:
            raise ValueError("错误类别未知。")
        queues[r["error_kind"]].append(r)
    n = len(train)
    counts = {k: len(v) for k, v in queues.items()}
    emitted = Counter()
    order = []
    for step in range(1, n + 1):
        eligible = (k for k in ERRORS if queues.get(k))
        key = max(eligible, key=lambda k: step * counts[k] - n * emitted[k])
        order.append(queues[key].pop())
        emitted[key] += 1

    def distribution(group):
        kinds = Counter(r["error_kind"] for r in group)
        families = Counter(r["family_id"] for r in group)
        return {
            "kinds": dict(kinds),
            "missing_kinds": [k for k in ERRORS if not kinds[k]],
            "cues": dict(Counter(difficulty(r) for r in group)),
            "largest_family": max(families.values()),
            "majority_family": 2 * max(families.values()) > len(group),
            "majority_kind": 2 * max(kinds.values()) > len(group),
        }

    scheduled = order + dev
    return scheduled, {
        "policy": POLICY,
        "ordered_sha256": digest(scheduled),
        "train": distribution(train),
        "dev": distribution(dev),
        "longest_run_before": _runs(train),
        "longest_run_after": _runs(order),
        "hard_candidates": [
            {"row_sha256": digest(r), "cue": difficulty(r)}
            for r in train
            if difficulty(r) != "other"
        ],
    }
