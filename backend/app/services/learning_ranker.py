"""Case-local pairwise LoRA for the P9 shortlist. No network, model downloads or case text in adapters.

Reproducible example for tests: three queries ZX101, ZX102, ZX103. For each,
use a separate document containing e.g. 'ZX101待确认。' as first hit (negative)
and a separate document containing 'ZX101已签收。' as second hit (positive).
Use independent document pairs for each query. No events span the documents.
"""

from __future__ import annotations

import re
from collections import defaultdict
from itertools import product

import numpy as np

from . import dossier_analysis as analysis

# Position is a frozen prior. Do not train the model to reverse a particular
# slot regardless of the text in that slot. All other features are in [0, 1].
_DIM = 16
_RANK = 2
_BASE = np.eye(_DIM) * 0.4
_BASE.flags.writeable = False
_RECEIPT = re.compile(
    "签收|凭证|确认收到|回执|已验收|签章|已签署|已完成|已交付|已支付|已付款|已履行|已确认|一致确认|当庭确认|确认属实"
)
_REPORTED = re.compile("据称|声称|主张|转述|传闻|据说|推测|可能|疑似|备注|草稿")


_DISPUTED = re.compile(
    "伪造|变造|冒签|存疑|待核|真实性异议|未经确认|不属实|并非|尚无|无.{0,6}凭证|未能|未实际"
)


def _affirmed(text):
    # An affirmative expression is a ranking cue, not an authenticity finding.
    # Never borrow the verb from a disputed or hypothetical statement.
    return any(
        _RECEIPT.search(sentence)
        and not any(
            rule.search(sentence)
            for rule in (analysis._DENIAL, analysis._CONDITIONAL, _REPORTED, _DISPUTED)
        )
        for sentence in re.split(r"(?<=[。；;！!？?\n])", text)
    )


def features(query: str, kind: str, quotes: list[str], position: int) -> list[float]:
    query = analysis._normalize(query).strip()
    text = "\n".join(analysis._normalize(q) for q in quotes)

    def coverage(fn):
        terms = set(fn(query))
        return len(terms.intersection(fn(text))) / max(1, len(terms))

    return [
        1.0 / (position + 1),
        float(kind == "relevant"),
        float(kind == "counter"),
        float(kind == "difference"),
        float(query in text),
        coverage(analysis._tokens),
        coverage(analysis._concepts),
        coverage(analysis._measures),
        coverage(analysis._subjects),
        float(bool(analysis._DENIAL.search(text))),
        float(bool(analysis._CONDITIONAL.search(text) or _DISPUTED.search(text))),
        float(_affirmed(text)),
        float(bool(_REPORTED.search(text))),
        float(bool(list(analysis._days(text)))),
        float(bool(list(analysis._amounts(text)))),
        min(len(text) / 260, 1.0),
        min(len(set(analysis._tokens(text))) / 24, 1.0),
    ]


def _adapter(weights):
    if weights is None:
        return np.zeros_like(_BASE)
    try:
        a, b = (np.asarray(weights[k], dtype=float) for k in ("a", "b"))
        if (
            weights["version"] == 1
            and a.shape == (_RANK, _DIM)
            and b.shape == (_DIM, _RANK)
            and np.max(abs(a)) <= 10
            and np.max(abs(b)) <= 10
        ):
            return b @ a
    except (TypeError, KeyError, ValueError, OverflowError):
        pass
    raise ValueError("排序模型参数无效，请回退到默认排序。")


def _predict(rows, delta):
    # Fixed readout on a frozen projection + rank-two update. Subtract the
    # frozen readout so a zero adapter is exactly the original P9 ordering.
    x = rows[:, 1:]
    residual = np.tanh(x @ (_BASE + delta).T) - np.tanh(x @ _BASE.T)
    return rows[:, 0] + residual.sum(axis=1) / 4


def score(weights, x: list[float]) -> float:
    return float(_predict(np.asarray([x]), _adapter(weights))[0])


def _split(samples, current):
    if len(samples) > 240:
        raise ValueError("每案最多使用 240 条标注。")
    rows = sorted(samples, key=lambda s: (s["topic"], sorted(s["sources"]), s["positive"], s["x"]))
    groups = defaultdict(list)
    owners = defaultdict(set)
    for i, sample in enumerate(rows):
        topic = sample["topic"]
        if not topic or not sample["sources"] or not all(sample["sources"]):
            raise ValueError("样本缺少问题或引文标识。")
        for source in sample["sources"]:
            owners[source].add(topic)
        groups[topic].append(i)

    # Even a topic lacking a pair may connect otherwise unrelated samples.
    # Keep whole connected components together, including transitive links.
    pairs = {}
    for topic, indices in groups.items():
        pos = [i for i in indices if rows[i]["positive"]]
        neg = [i for i in indices if not rows[i]["positive"]]
        valid = [
            (i, j)
            for i, j in product(pos, neg)
            if rows[i].get("question") == rows[j].get("question")
            and set(rows[i]["sources"]).isdisjoint(rows[j]["sources"])
        ]
        if valid:
            pairs[topic] = valid
    seen_topics = set(current["topics"]) if current else set()
    seen_sources = set(current["sources"]) if current else set()
    components = []
    remaining = set(groups)
    for topic in sorted(groups):
        if topic not in remaining:
            continue
        stack = {topic}
        members, sources = set(), set()
        while stack:
            key = stack.pop()
            members.add(key)
            remaining.remove(key)
            for i in groups[key]:
                for source in rows[i]["sources"]:
                    sources.add(source)
                    stack.update(owners[source] & remaining)
        if members & pairs.keys():
            components.append((members, sources))
    eligible = [
        (m, s) for m, s in components if seen_topics.isdisjoint(m) and seen_sources.isdisjoint(s)
    ]
    if len(components) < 3 or not eligible:
        raise ValueError(
            "需要至少 3 组不共享引文的独立问题，每组含正负标注，且至少 1 组未用于历史训练。"
        )
    holdout = set().union(*(m for m, _ in eligible[: max(1, len(components) // 5)]))
    for members, sources in components:
        if members.isdisjoint(holdout):
            seen_topics.update(members)
            seen_sources.update(sources)
    train_pairs, test_pairs, importance = [], [], []
    for topic, group in pairs.items():
        if topic in holdout:
            test_pairs.extend(group)
        else:
            train_pairs.extend(group)
            # Equal total influence per question before the difficult-pair boost.
            importance.extend(
                (2.0 if rows[i]["hard"] or rows[j]["hard"] else 1.0) / len(group) for i, j in group
            )
    return rows, train_pairs, test_pairs, importance, sorted(seen_topics), sorted(seen_sources)


def _fit(rows, pairs, importance):
    # Fit only on training rows. Each run starts from the frozen base, so
    # removing a sample does not import its gradient from a previous adapter.
    ids, indices = np.unique(np.asarray(pairs), return_inverse=True)
    pos, neg = indices.reshape(-1, 2).T
    x = rows[ids, 1:]
    mass = np.asarray(importance) / sum(importance)
    frozen = x @ _BASE.T
    prior = rows[ids, 0] - np.tanh(frozen).sum(axis=1) / 4
    a = np.random.default_rng(100).normal(0, 0.15, (_RANK, _DIM))
    b = np.zeros((_DIM, _RANK))
    for _ in range(100):
        hidden = np.tanh(frozen + (x @ a.T) @ b.T)
        values = prior + hidden.sum(axis=1) / 4
        # Derivative of weighted log(1 + exp(score_neg - score_pos)).
        g = mass / (1 + np.exp(values[pos] - values[neg]))
        dy = np.bincount(neg, g, minlength=len(x)) - np.bincount(pos, g, minlength=len(x))
        dw = (dy[:, None] * (1 - hidden**2)).T @ x / 4
        a, b = 0.998 * a - 0.4 * (b.T @ dw), 0.998 * b - 0.4 * (dw @ a.T)
    return a.tolist(), b.tolist()


def train(samples: list[dict], current_weights=None) -> dict:
    rows, training, test, importance, topics, sources = _split(samples, current_weights)
    matrix = np.asarray([sample["x"] for sample in rows], dtype=float)
    if matrix.shape != (len(rows), _DIM + 1) or not np.all((matrix >= 0) & (matrix <= 1)):
        raise ValueError("样本特征无效，请重新标注。")
    a, b = _fit(matrix, training, importance)
    weights = {"a": a, "b": b, "version": 1, "topics": topics, "sources": sources}
    pos, neg = np.asarray(test).T

    def accuracy(model):
        values = _predict(matrix, _adapter(model))
        return float(np.mean(values[pos] > values[neg]))

    baseline, current, candidate = map(accuracy, (None, current_weights, weights))
    passed = candidate >= 0.75 and candidate > max(current, baseline)
    return {
        "weights": weights,
        "metrics": {
            "train_pairs": len(training),
            "test_pairs": len(test),
            "baseline": baseline,
            "current": current,
            "candidate": candidate,
            "passed": passed,
            "reason": "留出集偏好准确率达到 75% 且优于默认及当前版本。"
            if passed
            else "需在留出集达到 75% 且严格优于默认及当前版本。",
        },
    }
