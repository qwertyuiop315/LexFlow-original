"""Frozen C / Python expression benchmark. No fixture is imported as application code.

    python scripts/benchmark_p0_alignment.py --split dev --version ranges-v3
    python scripts/benchmark_p0_alignment.py --split holdout --version both --details

Timed region: logic.analyze (including parsing), one untimed-by-summary warm-up per
version, excluding the oracle. Micro P/R uses the union of reported exact and
confirmed match intervals. Unassessed positives stay in the recall denominator.
"""

import argparse
import json
import math
import platform
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "p0_alignment_data"
FROZEN = "130cd078d2f39a13d799564a91aa3be2d90d9d201420647ffac1d7a2a9f44949"
CONFIRMATION = "ae9cc55ce3dc9e740599d3b56c8ee8f06bebda7e57d0d4899d08cb696a80605d"
AUDIT = "ae7ffe63d65216c37804e09b5cc742e0bc80cf3c90b2e633e155902b95dbb9c8"
sys.path[:0] = [str(ROOT), str(FIXTURES)]
import audit_set
import confirmation
from corpus import TASKS, cases, frozen_manifest, lex

from app.services.software_p7 import logic

V3, V4 = "ranges-v3", "ranges-v4"
SIDES = ("left", "right")


def load(include_confirmation=False, include_audit=False):
    raw = (FIXTURES / "frozen.json").read_text(encoding="utf8").encode()
    if sha256(raw).hexdigest() != FROZEN or frozen_manifest() != json.loads(raw):
        raise ValueError("Source/label manifest differs from the frozen P0 corpus")
    rows = list(cases())
    if include_confirmation:
        raw = (FIXTURES / "confirmation.json").read_text(encoding="utf8").encode()
        if sha256(raw).hexdigest() != CONFIRMATION or frozen_manifest(
            confirmation.cases
        ) != json.loads(raw):
            raise ValueError("Confirmation fixtures changed")
        if {task[0] for task in TASKS} & {task[0] for task in confirmation.TASKS}:
            raise ValueError("Overlapping projects")
        rows.extend(confirmation.cases())
    if include_audit:
        raw = (FIXTURES / "audit.json").read_text(encoding="utf8").encode()
        if sha256(raw).hexdigest() != AUDIT or frozen_manifest(audit_set.cases) != json.loads(raw):
            raise ValueError("Audit fixtures changed")
        for pos in (0, 1):
            if {t[pos] for t in TASKS + confirmation.TASKS} & {t[pos] for t in audit_set.TASKS}:
                raise ValueError("Overlapping project or task family")
        rows.extend(audit_set.cases())
    if len({tuple(sorted(r["inputs"])) for r in rows}) != len(rows):
        raise ValueError("Duplicate or reverse duplicate snapshot pair")
    if len({row[1] for row in TASKS}) != len(TASKS):
        raise ValueError("Task families must be unique")
    return rows


def canonical(source, positions):
    """Independent v3 digest decoder for this small grammar, never used to set labels.

    v3 reports line numbers, token length and fingerprint. Selecting entire lines
    would give false credit to unmatched portions of those lines.
    """
    names = {
        arg: f"id:p{i}".encode()
        for i, arg in enumerate(
            (b"argx", b"argy", b"argz") if b"argx" in source else (b"x", b"y", b"z")
        )
    }
    encoded = []
    for lo, hi in positions:
        word = source[lo:hi]
        if word[:1].isalpha() and word not in (b"return", b"int", b"if"):
            word = names.setdefault(word, f"id:v{len(names)}".encode())
        encoded.append(sha256(word).digest()[:16])
    return encoded


def exact(pair, side, source, positions, encoded):
    size = pair["tokens"]
    starts = [
        i
        for i in range(len(encoded) - size + 1)
        if 1 + source.count(b"\n", 0, positions[i][0]) == pair[SIDES[side]][1]
        and 1 + source.count(b"\n", 0, positions[i + size - 1][0]) == pair["ends"][side]
        and sha256(b"".join(encoded[i : i + size])).hexdigest() == pair["fingerprint"]
    ]
    if len(starts) != 1:
        raise ValueError(f"Could not uniquely recover v3 interval: {pair}")
    return range(starts[0], starts[0] + size)


def approximate(span, source, positions):
    lo, hi = span["bytes"]
    indices = [i for i, (a, b) in enumerate(positions) if lo <= a and b <= hi]
    if not indices or len(indices) != span["tokens"]:
        raise ValueError(f"Invalid match token count: {span}")
    if [positions[indices[0]][0], positions[indices[-1]][1]] != [lo, hi]:
        raise ValueError(f"Not a token-aligned half-open range: {span}")
    if span["lines"] != [source.count(b"\n", 0, at) + 1 for at in (lo, hi - 1)]:
        raise ValueError(f"Line/byte disagreement: {span}")
    return indices


def evaluate(row, algorithm):
    snapshots = [
        (f"{name}.{row['lang']}", src.encode())
        for name, src in zip("ABU", row["inputs"], strict=False)
    ]
    start = perf_counter_ns()
    result = logic.analyze(snapshots, True, range_version=algorithm)["expression"]
    elapsed = perf_counter_ns() - start
    if result["version"] != algorithm or len(result["pairs"]) != result["total"]:
        raise ValueError(f"Wrong algorithm or truncated exact matches for {row['id']}")
    alignment = result["alignment"] if algorithm == V4 else {}
    sides = []
    for i, side in enumerate(SIDES):
        path, source = snapshots[i]
        positions = lex(row["inputs"][i], row["lang"])
        tags = row["labels"][i]
        if len(positions) != len(tags):
            raise ValueError(row["id"])
        expected = {j for j, tag in enumerate(tags) if tag == "match"}
        encoded = canonical(source, positions)
        found, near = set(), set()
        for pair in result["pairs"]:
            if pair[side][0] != path:
                raise ValueError(f"Wrong source path: {pair}")
            found.update(exact(pair, i, source, positions, encoded))
        for pair in alignment.get("pairs", []):
            if pair[side][0] != path or pair["sha256"][i] != sha256(source).hexdigest():
                raise ValueError(f"Wrong source digest or path: {row['id']}")
            for edit in pair["edits"]:
                if edit["kind"] == "match":
                    near.update(approximate(edit[side], source, positions))
        if alignment and len(near) != alignment["matched_tokens"][i]:
            raise ValueError(f"Reported token count differs from actual match union: {row['id']}")
        found |= near
        sides.append(
            {
                "gold": len(expected),
                "predicted": len(found),
                "tp": len(expected & found),
                "inserted_counted": sum(tags[j] == "insert" for j in found),
                "changed_counted": sum(tags[j] == "change" for j in found),
            }
        )
    return {
        **{key: row[key] for key in ("id", "kind", "group", "lang")},
        "elapsed_ns": elapsed,
        "exact_partial": result["partial"],
        "alignment_partial": alignment.get("partial"),
        "alignment_candidates": alignment.get("candidates", 0),
        "segments": len(result["pairs"]) + len(alignment.get("pairs", [])),
        "emitted": any(s["predicted"] for s in sides),
        "left": sides[0],
        "right": sides[1],
    }


def ratio(n, d):
    return round(n / d, 6) if d else None


def summarize(rows):
    times = sorted(row["elapsed_ns"] for row in rows)
    partial = sum(r["exact_partial"] and r["alignment_partial"] is not False for r in rows)
    counts = {
        "pairs": len(rows),
        "emitted_pairs": sum(r["emitted"] for r in rows),
        "alignment_considered_pairs": sum(r["alignment_candidates"] > 0 for r in rows),
        "exact_partial": sum(r["exact_partial"] for r in rows),
        "alignment_partial": sum(r["alignment_partial"] is True for r in rows),
        "no_complete_layer": partial,
        "no_complete_layer_rate": ratio(partial, len(rows)),
        "any_partial_rate": ratio(
            sum(bool(r["exact_partial"] or r["alignment_partial"]) for r in rows), len(rows)
        ),
        "median_ms": round(median(times) / 1e6, 4),
        "p95_ms": round(times[math.ceil(0.95 * len(times)) - 1] / 1e6, 4),
        "total_ms": round(sum(times) / 1e6, 4),
    }
    for side in SIDES:
        totals = {key: sum(row[side][key] for row in rows) for key in rows[0][side]}
        counts[side] = {
            **totals,
            "precision": ratio(totals["tp"], totals["predicted"]),
            "recall": ratio(totals["tp"], totals["gold"]),
        }
    return counts


def report(rows):
    rewrites = [r for r in rows if r["group"] == "positive" and r["kind"] != "rename"]
    return {
        "all": summarize(rows),
        "rewrite": summarize(rewrites),
        "rewrite_by_language": {
            lang: summarize([r for r in rewrites if r["lang"] == lang]) for lang in ("c", "py")
        },
        "by_group": {
            group: summarize([r for r in rows if r["group"] == group])
            for group in ("positive", "control", "upstream")
        },
        "by_kind": {
            kind: summarize([r for r in rows if r["kind"] == kind])
            for kind in sorted({r["kind"] for r in rows})
        },
        "missed_positive_ids": [
            r["id"] for r in rows if r["group"] == "positive" and not r["emitted"]
        ],
        "unexpected_output_ids": [
            r["id"] for r in rows if r["group"] != "positive" and r["emitted"]
        ],
    }


def compare(before, after):
    delta = {}
    for side in SIDES:
        a = before["rewrite"][side]
        b = after["rewrite"][side]
        gain = b["recall"] - a["recall"]
        precision = None
        if b["precision"] is not None and a["precision"] is not None:
            precision = b["precision"] - a["precision"]
        delta[side] = {
            "recall_gain_pp": round(gain * 100, 4),
            "precision_gain_pp": None if precision is None else round(precision * 100, 4),
            "recall_pass": (
                2 * (b["gold"] - b["tp"]) <= a["gold"] - a["tp"]
                if 10 * a["tp"] > 9 * a["gold"]
                else 10 * (b["tp"] - a["tp"]) >= a["gold"]
            ),
            "precision_pass": precision is not None
            and (
                100 * (b["tp"] * a["predicted"] - a["tp"] * b["predicted"])
                >= -a["predicted"] * b["predicted"]
            ),
            "no_insertions_counted": after["all"][side]["inserted_counted"] == 0,
            "no_upstream_counted": after["by_group"]["upstream"][side]["predicted"] == 0,
        }
    return delta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--split", choices=["dev", "holdout", "confirmation", "audit", "all"], default="dev"
    )
    parser.add_argument("--version", choices=[V3, V4, "both"], default=V3)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--check", action="store_true", help="Return nonzero if a v4 acceptance gate fails"
    )
    args = parser.parse_args()
    if args.check and args.version != "both":
        parser.error("--check requires --version both")
    rows = load(args.split in ("all", "confirmation", "audit"), args.split in ("all", "audit"))
    versions = [V3, V4] if args.version == "both" else [args.version]
    result = {
        "manifest_sha256_lf": FROZEN,
        "confirmation_manifest_sha256_lf": CONFIRMATION,
        "audit_manifest_sha256_lf": AUDIT,
        "corpus": "Synthetic C and Python functions. Rewrites exclude pure renames. No private or third-party code.",
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "packages": {
            name: version(name) for name in ("tree-sitter", "tree-sitter-c", "tree-sitter-python")
        },
        "source_sha256_lf": {
            path.name: sha256(path.read_text(encoding="utf8").encode()).hexdigest()
            for path in sorted(Path(logic.__file__).parent.glob("*.py"))
            if path.stem in ("logic", "expression", "alignment")
        },
        "warmup_ms": {},
        "splits": {},
    }
    for algorithm in versions:
        result["warmup_ms"][algorithm] = evaluate(rows[0], algorithm)["elapsed_ns"] / 1e6
    for split in (
        ("dev", "holdout", "confirmation", "audit") if args.split == "all" else [args.split]
    ):
        part = result["splits"][split] = {}
        for algorithm in versions:
            measured = [evaluate(r, algorithm) for r in rows if r["split"] == split]
            part[algorithm] = report(measured)
            if args.details:
                part[algorithm]["rows"] = measured
        if len(versions) == 2:
            part["rewrite_comparison"] = compare(part[V3], part[V4])
    raw = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_bytes(raw.encode())
    else:
        print(raw, end="")
    if args.check and not all(
        side[metric]
        for split in result["splits"].values()
        for side in split["rewrite_comparison"].values()
        for metric in (
            "recall_pass",
            "precision_pass",
            "no_insertions_counted",
            "no_upstream_counted",
        )
    ):
        raise SystemExit("P0 acceptance gates failed")


if __name__ == "__main__":
    main()
