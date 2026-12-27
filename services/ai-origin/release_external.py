"""Separate scoring of an external code test set. Source labels are joined after predictions."""

import csv
import sys
import json
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from release_eval import (
    predict,
    stats,
    result,
    key,
    split,
    canonical,
    digest,
    read,
    P,
    unique_pair,
)

TEST_SHA = "d6385634ba8fc1c7c945021bdd0789786eab54d7421a50a4009be0b32220d8d6"


def external(data):
    seen = set()
    for lang in ("py", "c"):
        train, prior = split(lang)
        seen.update(key(t) for t, _ in train + prior)
    excluded = Counter()
    samples = {}
    truth = {}
    csv.field_size_limit(2000000)
    path = data / "test.csv"
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != TEST_SHA:
            raise ValueError("test.csv")
    with path.open(encoding="utf8", newline="") as stream:
        for r in csv.DictReader(stream):
            lang = {"C": "c", "Python": "py"}.get(r["language"])
            if not lang:
                continue
            text = r["code"]
            k = key(text)
            if not text.strip() or k in seen:
                excluded[lang] += 1
                continue
            seen.add(k)
            samples[k] = (lang, text)
            truth[k] = (r["source"], r["variant"])
    predictions = {k: predict(samples[k][1], samples[k][0]) for k in sorted(samples)}
    seal = digest(canonical(predictions))
    print("prediction SHA-256", seal, flush=True)
    controls = defaultdict(Counter)
    groups = defaultdict(Counter)
    total = defaultdict(Counter)
    for k, pred in predictions.items():
        lang = samples[k][0]
        model, variant = truth[k]
        human = model == "Human"
        bucket = result(not human, pred)
        total[lang][bucket] += 1
        if human:
            controls[lang][bucket] += 1
        else:
            groups[lang, model, variant][bucket] += 1
    return dict(
        source_sha256=TEST_SHA,
        prediction_sha256=seal,
        excluded=dict(excluded),
        overall={k: stats(c) for k, c in total.items()},
        groups={
            "/".join(g): stats(c + controls[g[0]]) for g, c in sorted(groups.items())
        },
    )


def blend(data):
    train, prior = split("cn")
    seen = {key(x) for x, _ in train + prior}
    counts = defaultdict(Counter)
    for domain, sha in P["hc3_sha256"].items():
        for row in read(data / (domain + ".jsonl"), sha):
            a, b = [
                next((x for x in row[k] if x and x.strip()), None)
                for k in ("human_answers", "chatgpt_answers")
            ]
            if not unique_pair(a, b, seen):
                continue
            a, b = [" ".join(t.split()) for t in (a, b)]
            n = min(len(a), len(b), 400) // 4 * 4
            if n < 80:
                continue
            for i in (1, 2, 3):
                pivot = n * i // 4
                value = predict(a[: n - pivot] + b[:pivot], "txt")
                counts[str(i * 25)][{None: "abstain", 0: "low", 1: "high"}[value]] += 1
    return dict(counts)


if __name__ == "__main__":
    data = Path(sys.argv[2])
    report = external(data)
    report["blends"] = blend(data)
    Path(sys.argv[3]).write_text(json.dumps(report, indent=2) + "\n")
    print(report["overall"], report["blends"])
