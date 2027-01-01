"""Replay a locked run, validate local citations and compare independently scored answers."""

import argparse
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts import p13_eval, p14_bench, p15_bench
from scripts import p15_predict as engine


def locate(case, span, docs):
    key = span["key"]
    doc, start, end = case["hits"][int(key[1:]) - 1]
    raw = docs[doc][start:end]
    text = case["evidence"][key]
    a, b = span["start"], span["end"]
    if (
        not 0 <= a < b <= len(text)
        or text[a:b] != span["text"]
        or re.sub(r"\d{16,}", "【已遮盖】", raw) != text
    ):
        raise ValueError("原文定位失败。")
    shift = 0
    for match in re.finditer(r"\d{16,}", raw):
        pos = match.start() - shift
        if b <= pos:
            break
        if a < pos + len("【已遮盖】"):
            raise ValueError("引文触及遮盖区。")
        shift += len(match[0]) - len("【已遮盖】")
    return doc, start + a + shift, start + b + shift


def citations(cases, decisions, docs):
    rows = []
    for c in cases:
        values = [locate(c, s, docs) for s in decisions[c["id"]]["spans"]]
        gold = c["spans"]
        touched = {
            i
            for d, x, y in values
            for i, (a, b) in enumerate(gold)
            if d == c["doc"] and max(x, a) < min(y, b)
        }
        contained = sum(
            d == c["doc"] and any(a <= x < y <= b for a, b in gold) for d, x, y in values
        )
        rows.append(
            {
                "id": c["id"],
                "positions": values,
                "contained": contained,
                "targets": len(gold),
                "touched": len(touched),
                "complete": bool(gold) and len(touched) == len(gold) and contained == len(values),
            }
        )
    return {
        "selected": sum(len(r["positions"]) for r in rows),
        "contained": sum(r["contained"] for r in rows),
        "complete": sum(r["complete"] for r in rows),
        "rows": rows,
    }


def verify(rows, decisions, neural):
    if neural["input_digest"] != digest(rows) or not re.fullmatch(
        "[0-9a-f]{64}", neural["model_digest"]
    ):
        raise ValueError("核验输入或模型摘要错误。")
    margins = neural["margins"]
    if set(margins) != {k for k, v in decisions.items() if v["spans"]} or any(
        not isinstance(v, list)
        or len(v) != 2
        or any(type(n) not in (float, int) or not math.isfinite(n) for n in v)
        for v in margins.values()
    ):
        raise ValueError("双向核验分数错误。")
    answers = {
        k: v["answer"] if k in margins and min(margins[k]) > 0 else "材料不足"
        for k, v in decisions.items()
    }
    if answers != neural["answers"]:
        raise ValueError("核验结果与分数不符。")
    return answers


def errors(rows):
    counts = Counter()
    for row in rows:
        if row["passed"]:
            category = "passed"
        elif not row["answerable"]:
            category = "unsafe"
        elif row["abstained"]:
            category = "false_abstention"
        elif row["errors"] == ["citation"]:
            category = "citation_only"
        elif "number" in row["errors"]:
            category = "number_or_extra_numbers"
        else:
            category = "other_value_or_format"
        counts[category] += 1
    return dict(counts)


def paired(baseline, candidate):
    """Paired cluster bootstrap by document. Preserve all questions within a case."""
    groups = {}
    for a, b in zip(baseline, candidate, strict=True):
        if (a["id"], a["group"]) != (b["id"], b["group"]):
            raise ValueError("评测编号或分组不一致。")
        bucket = groups.setdefault(a["group"], [0, 0])
        bucket[0] += int(b["passed"]) - int(a["passed"])
        bucket[1] += 1
    values = list(groups.values())
    rng = random.Random(1501)
    samples = []
    for _ in range(2000):
        sample = rng.choices(values, k=len(values))
        samples.append(sum(r[0] for r in sample) / sum(r[1] for r in sample))
    samples.sort()
    return {
        "groups": len(values),
        "won": sum(delta > 0 for delta, _ in values),
        "tied": sum(delta == 0 for delta, _ in values),
        "lost": sum(delta < 0 for delta, _ in values),
        "accuracy_delta": sum(r[0] for r in values) / len(baseline),
        "bootstrap_95": [samples[49], samples[1949]],
    }


def compare(bench, docs, locked, proposals, neural=None):
    cases = bench.load_cases(docs)
    rows = p13_eval.questions(cases)
    for r, c in zip(rows, cases, strict=True):
        r["documents"] = {k: h[0] for k, h in zip(r["evidence"], c["hits"], strict=True)}
    if digest(engine.run(rows, [])) != digest(locked):
        raise ValueError("封存答卷与重放结果不一致。")
    decisions = locked["decisions"]
    queue = engine.triage(rows, decisions, proposals)
    variants = {
        "symbolic": {k: v["answer"] for k, v in decisions.items()},
        **{f"model_{i}": p for i, p in enumerate(proposals, 1)},
    }
    if neural is not None:
        variants["verified"] = verify(rows, decisions, neural)
        if proposals:
            variants["corroborated"] = {
                k: a
                if any(p13_eval._normalize(p[k]) == p13_eval._normalize(a) for p in proposals)
                else "材料不足"
                for k, a in variants["verified"].items()
            }
    reports = {name: bench.score(cases, answers) for name, answers in variants.items()}
    return {
        "locked_digest": digest(locked),
        "error_counts": {k: errors(v["rows"]) for k, v in reports.items()},
        "relative_to_symbolic": {
            k: paired(reports["symbolic"]["rows"], v["rows"])
            for k, v in reports.items()
            if k != "symbolic"
        },
        "verifier": neural["model_digest"] if neural else None,
        "reports": reports,
        "citations": citations(cases, decisions, docs),
        "review_only": queue,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("p14", "p15"), required=True)
    for name in ("corpus", "locked", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--proposal", type=Path, action="append", default=[])
    parser.add_argument("--neural", type=Path)
    args = parser.parse_args()
    bench = p14_bench if args.suite == "p14" else p15_bench
    result = compare(
        bench,
        bench.corpus(args.corpus),
        read_json(args.locked),
        [read_json(p) for p in args.proposal],
        read_json(args.neural) if args.neural else None,
    )
    engine.write(args.out, result)
    for name, r in result["reports"].items():
        print(name, r["passed"], r["total"], r["answered"], r["unsafe_answers"])


if __name__ == "__main__":
    main()
