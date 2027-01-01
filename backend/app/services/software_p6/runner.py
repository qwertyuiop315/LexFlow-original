"""Repeatable evaluation of shipped analyzers. No case files or arbitrary programs."""

import json
import platform
import statistics
import sys
import tracemalloc
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from importlib import metadata
from math import ceil
from pathlib import Path
from time import perf_counter_ns, process_time_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [
    str(HERE),
    str(ROOT / "software_p3"),
    str(ROOT / "software_p2"),
    str(ROOT / "software_p1"),
]
import correspondence as engine  # noqa: E402
import fixtures  # noqa: E402
from calibration import rates  # noqa: E402


def digest(value):
    return sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def ratio(a, b):
    return round(a / b, 6) if b else None


def metrics(rows):
    c = Counter(r["outcome"] for r in rows)
    tp, fp, fn, tn = [c[k] for k in ("TP", "FP", "FN", "TN")]
    result = {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "total": len(rows),
        "skipped": c["NA"],
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "fpr": ratio(fp, fp + tn),
        "coverage": ratio(tp + fp + fn + tn, len(rows)),
    }
    if tp + fn and tn + fp:
        intervals = rates(
            [
                (int(r["outcome"] in ("TP", "FP")), int(r["positive"]))
                for r in rows
                if r["outcome"] != "NA"
            ],
            1,
        )
        for k in ("precision_interval", "recall_interval"):
            result[k] = intervals[k]
    return result


def run_case(case, professional=False):
    start = perf_counter_ns()
    result = engine.analyze(case.inputs)
    if professional and case.target == "singles":
        import logic

        extra = logic.analyze(case.inputs)
        result["partial"] = extra["partial"]
        result["singles"] = extra["matched"]
    elapsed = perf_counter_ns() - start
    status = "NA"
    if not result["partial"] and all(s["found"] for s in result["sides"]):
        predicted = result[case.target] > 0
        status = ("T" if predicted == case.positive else "F") + ("P" if predicted else "N")
    return {
        "id": case.id,
        "language": case.language,
        "family": case.family,
        "positive": case.positive,
        "outcome": status,
        "target": case.target,
        "hits": result[case.target],
        "elapsed_ns": elapsed,
        "excluded": [s["excluded"] for s in result["sides"][:2]],
        "inputs": [
            {"name": name, "sha256": sha256(blob).hexdigest()} for name, blob in case.inputs
        ],
    }


def workload():
    # Compare trusted implementations against a separately derived arithmetic oracle.
    numbers = tuple(range(-2048, 2049))
    expected = tuple(49 * x + 27 for x in numbers)
    funcs = {
        "分步计算": lambda: tuple((x * 17 + 9) * 3 - x * 2 for x in numbers),
        "合并计算": lambda: tuple(49 * x + 27 for x in numbers),
        "偏差对照": lambda: tuple(49 * x + 28 for x in numbers),
    }
    records = []
    for name, fn in funcs.items():
        actual = fn()
        records.append(
            {
                "name": name,
                "output": digest(actual),
                "mismatches": sum(x != y for x, y in zip(actual, expected, strict=False)),
                "samples_ns": [],
            }
        )
    for i in range(10):
        for j in [0, 1] if i % 2 == 0 else [1, 0]:
            start = perf_counter_ns()
            value = funcs[records[j]["name"]]()
            elapsed = perf_counter_ns() - start
            if value != expected:
                raise ValueError("output changed")
            if i >= 2:
                records[j]["samples_ns"].append(elapsed)
    for row in records:
        times = row["samples_ns"]
        row["median_ns"] = int(statistics.median(times)) if times else None
    return {
        "count": len(numbers),
        "input": digest(numbers),
        "expected": digest(expected),
        "runs": records,
    }


def model_probe():
    import os

    import semantic

    inputs = fixtures.retrieval()
    model = Path(os.environ.get("LEXFLOW_CODE_MODEL", semantic.TOOLS / "software-model"))
    try:
        result = semantic.infer(inputs, model, expanded=True)
    except (OSError, ValueError, ImportError, RuntimeError):
        return {"status": "unavailable"}
    expected = {1: 2, 4: 3, 7: 1}
    found = {p["left"][1]: p for p in result["pairs"]}
    rows = [
        {
            "source": n,
            "target": t,
            "actual": found[n]["right"][1] if n in found else None,
            "score": found[n]["score"] if n in found else None,
        }
        for n, t in expected.items()
    ]
    return {
        "status": "ok",
        "suite": digest([(n, sha256(blob).hexdigest()) for n, blob in inputs]),
        "model": result["model"],
        "revision": result["revision"],
        "hashes": result["hashes"],
        "rows": rows,
        "correct": sum(r["actual"] == r["target"] for r in rows),
    }


def run(professional=False):
    cases = list(fixtures.cases())
    versions = {}
    for package in ["tree-sitter"] + [
        "tree-sitter-" + g for g in sorted(set(engine.GRAMMARS.values()))
    ]:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    files = [
        Path(engine.__file__),
        ROOT / "software_worker.py",
        ROOT / "software_dialects.py",
        ROOT / "software_lineage.py",
        ROOT / "software_p2" / "semantic.py",
        ROOT / "software_p1" / "calibration.py",
        Path(__file__),
        Path(fixtures.__file__),
    ]
    if professional:
        sys.path.insert(0, str(ROOT / "software_p7"))
        files.extend([ROOT / "software_p7" / "logic.py", ROOT / "software_p0" / "flow.py"])
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    # Warm up parser loading outside timing. Missing grammars remain explicit abstentions.
    for case in cases:
        if case.id.endswith("-0"):
            run_case(case, professional)
    tracemalloc.start()
    start = perf_counter_ns()
    cpu = process_time_ns()
    rows = [run_case(case, professional) for case in cases]
    cpu = process_time_ns() - cpu
    wall = perf_counter_ns() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    samples = sorted(r["elapsed_ns"] for r in rows)
    report = {
        "schema": "lexflow.benchmark.v1",
        "engine": "P7" if professional else "P3",
        "time": datetime.now(UTC).isoformat(),
        "toolchain": {
            "python": platform.python_version(),
            "system": platform.system(),
            "arch": platform.machine(),
            "versions": versions,
        },
        "hashes": hashes,
        "suite": digest([[r[k] for k in ("id", "inputs", "positive", "target")] for r in rows]),
        "rows": rows,
        "summary": metrics(rows),
        "timing": {
            "wall_ns": wall,
            "cpu_ns": cpu,
            "python_peak": peak,
            "median_ns": int(statistics.median(samples)),
            "p95_ns": samples[ceil(len(samples) * 0.95) - 1],
        },
        "behavior": workload(),
    }
    for field in ("language", "family"):
        report[field] = {
            v: metrics([r for r in rows if r[field] == v]) for v in sorted({r[field] for r in rows})
        }
    report["outcomes"] = digest([(r["id"], r["outcome"], r["hits"], r["excluded"]) for r in rows])
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            model_probe() if "--model" in sys.argv else run("--professional" in sys.argv),
            allow_nan=False,
        )
    )
