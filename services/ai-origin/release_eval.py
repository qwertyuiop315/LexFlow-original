"""Offline acceptance. Input corpora never leave this process or enter case storage."""

import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from documents import analyze, validate
from train_style import key, split
from style_model import ROOT, load
from provider import digest, canonical

POLICY = ROOT / "release_policy.json"
P = json.loads(POLICY.read_bytes())


def rate(n, d):
    if not d:
        return None
    z = 1.95996398454
    p = n / d
    center = (p + z * z / (2 * d)) / (1 + z * z / d)
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * d)) / d) / (1 + z * z / d)
    return [round(x, 7) for x in (p, max(0, center - half), min(1, center + half))]


def stats(c):
    tp, fp, tn, fn, ah, ag = [
        c[k] for k in ("tp", "fp", "tn", "fn", "abstain_human", "abstain_ai")
    ]
    decided = tp + tn + fp + fn
    n = decided + ah + ag
    fpr = rate(fp, fp + tn)
    recall = rate(tp, tp + fn + ag)
    coverage = rate(decided, n)
    passed = bool(
        min(fp + tn + ah, tp + fn + ag) >= P["min_per_class"]
        and fpr
        and fpr[2] <= P["max_decided_fpr_upper95"]
        and recall[1] >= P["min_all_recall_lower95"]
        and coverage[1] >= P["min_decision_coverage_lower95"]
    )
    return dict(
        n=n,
        counts=dict(c),
        decided_fpr=fpr,
        all_fpr=rate(fp, fp + tn + ah),
        decided_fnr=rate(fn, tp + fn),
        all_recall=recall,
        coverage=coverage,
        abstention=rate(ah + ag, n),
        metrics_pass=passed,
    )


def classify(value):
    if value is None:
        return None
    if not 0 <= value <= 1:
        raise ValueError("invalid score")
    return 1 if value >= P["high"] else 0 if value <= P["low"] else None


def result(label, pred):
    if pred is None:
        return "abstain_ai" if label else "abstain_human"
    return ("tp" if label else "fp") if pred else ("fn" if label else "tn")


def predict(text, lang):
    try:
        validate(text.encode())
    except ValueError:
        return None
    doc = analyze(text.encode(), "sample." + lang)["document"]
    if lang in ("txt", "py", "c") and not doc["model_sha256"]:
        raise ValueError("missing model or disabled scoring")
    if doc["generation_coverage"] is not None:
        raise ValueError("unvalidated coverage")
    if lang == "txt":
        return max(
            (classify(u["score"]) for u in doc["units"] if not u["reason"]),
            default=None,
        )
    return classify(doc["file_score"])


def unique_pair(a, b, seen):
    if not a or not b or not a.strip() or not b.strip():
        return False
    keys = {key(a), key(b)}
    if len(keys) < 2 or keys & seen:
        return False
    seen.update(keys)
    return True


def mixed(a, b):
    # Keep true line ranges for each source even when answers have several lines.
    a, b = [x.replace("\r\n", "\n").replace("\r", "\n") for x in (a, b)]
    units = analyze((a + "\n" + b).encode(), "sample.txt")["document"]["units"]
    boundary = a.count("\n") + 1
    return [
        max(
            (
                classify(u["score"])
                for u in units
                if not u["reason"] and (u["start"] > boundary) == second
            ),
            default=None,
        )
        for second in (False, True)
    ]


def read(path, expected, git=False):
    raw = path.read_bytes()
    actual = (
        hashlib.sha1(("blob %d\0" % len(raw)).encode() + raw).hexdigest()
        if git
        else digest(raw)
    )
    if actual != expected:
        raise ValueError(path.name)
    return [json.loads(x) for x in raw.splitlines()]


def evaluate(data):
    counters = defaultdict(Counter)
    audit = Counter()
    trace = hashlib.sha256()

    def add(group, text, label, pred):
        counters[group][result(label, pred)] += 1
        trace.update(canonical([group, key(text), pred, label]))

    if (
        digest(POLICY.read_bytes())
        != "81d7dd10465d7b520bdce61e275ade4f7959e1455c28aed512843ef26c6b4be2"
    ):
        raise ValueError("policy changed")
    train, prior = split("cn")
    seen = {key(x) for x, _ in train + prior}
    for name, sha in P["hc3_sha256"].items():
        for r in read(data / (name + ".jsonl"), sha):
            a, b = [
                next((x for x in r[k] if x and x.strip()), None)
                for k in ("human_answers", "chatgpt_answers")
            ]
            if not unique_pair(a, b, seen):
                audit[name + "_excluded"] += 1
                continue
            for label, text in enumerate((a, b)):
                pred = predict(text, "txt")
                add(name, text, label, pred)
                add(
                    "short" if sum("一" <= ch <= "鿿" for ch in text) < 80 else "long",
                    text,
                    label,
                    pred,
                )
            for label, pred in enumerate(mixed(a, b)):
                add("mixed_" + name, (a, b)[label], label, pred)
    for lang, sha in P["lpcode_blobs"].items():
        rows = read(
            data / (("task1-" if lang == "cpp" else "task2-") + lang + ".jsonl"),
            sha,
            True,
        )
        if lang == "cpp":
            seen = set()
            for r in rows:
                if r["label"] != 1:
                    continue
                for label, text in enumerate((r["human_src"], r["llm_src"])):
                    if key(text) in seen:
                        continue
                    seen.add(key(text))
                    add("cpp_control", text, label, predict(text, lang))
            continue
        train, prior = split(lang)
        train_keys = {key(x) for x, _ in train}
        prior_keys = {key(x) for x, _ in prior}
        seen = set()
        controls = {}
        for r in rows:
            a, b = r["human_src"], r["llm_src"]
            ka, kb = key(a), key(b)
            if ka in train_keys or kb in train_keys or ka == kb:
                audit[lang + "_train_or_unchanged"] += 1
                continue
            if kb in prior_keys or kb in seen:
                audit[lang + "_prior_or_duplicate"] += 1
                continue
            if ka not in controls:
                controls[ka] = predict(a, lang)
                audit[lang + "_reused_controls"] += int(ka in prior_keys)
            seen.add(kb)
            group = lang + "_" + r["paraphrased_by"]
            add(group, a, 0, controls[ka])
            add(group, b, 1, predict(b, lang))
    return dict(
        policy_sha256=digest(POLICY.read_bytes()),
        models={k: load(k)[1] for k in ("cn", "py", "c")},
        trace_sha256=trace.hexdigest(),
        audit=dict(audit),
        groups={k: stats(v) for k, v in counters.items()},
        author_project_isolation="unverified",
        release="experimental",
    )


if __name__ == "__main__":
    report = evaluate(Path(sys.argv[2]))
    Path(sys.argv[3]).write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    for k, v in report["groups"].items():
        print(k, v["n"], v["counts"])
