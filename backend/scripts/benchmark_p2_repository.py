"""Reproducible offline SQLite index workload. No generated source is executed.

    python scripts/benchmark_p2_repository.py --check --output report.json
    python scripts/benchmark_p2_repository.py --scale --blocks 2
    python scripts/benchmark_p2_repository.py --scale --check --output large.json

Full standard run: 27 batches per side, staging-order permutation, incremental
edits and independent full reconstruction. --scale measures one cold build and
its update. Default pressure size is 24 blocks per language per batch.

The oracle stores named source identity at construction, independently of any
candidate generator. Recall@10 counts a planted *source* among ten candidates.
A returned interval is reported separately; neither metric proves copying.
"""

import argparse
import json
import platform
import random
import sys
import threading
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import psutil

ROOT = Path(__file__).resolve().parents[1]
SEED = 40771
LANGS = ("c", "py", "js")
EDIT_TYPES = ("rename", "constant", "logging", "mixed")
FAMILIES = (
    ("stock", "received", "reserved", "dispatched", "balance"),
    ("ledger", "credit", "debit", "fees", "amount"),
    ("energy", "samples", "calibration", "loss", "output"),
    ("tickets", "capacity", "booked", "cancelled", "available"),
    ("tariff", "volume", "distance", "fuel", "charge"),
    ("allocation", "limit", "minimum", "used", "remaining"),
    ("shipment", "units", "weight", "rebate", "freight"),
    ("sensor", "raw", "scale", "trim", "reading"),
    ("reward", "visits", "cost", "bonus", "points"),
)
# Arithmetic choices, including noncommutative order, aggregation and rounding.
STEPS = (
    "{x} + {a} * {n} - {b}",
    "({x} + {a}) * {n} + {c}",
    "{x} - ({b} + {c}) * {n}",
    "({x} - {a}) % {n} + {b}",
    "{a} * {b} - {x} + {n}",
    "({a} - {x}) * ({c} + {n})",
    "{x} + ({c} - {b}) % {n}",
    "({x} + {c}) % {n} * {a}",
    "{b} + {a} - {x} % {n}",
    "({x} * {n} - {c}) % ({n} + 1)",
    "({x} + {b} * {n}) - ({c} % {n})",
    "{x} - {b} + ({a} + {n}) % {n}",
)


@dataclass(frozen=True)
class Target:
    lang: str
    variant: str
    # Batch, relative path, name and physical line bounds (1-based, inclusive).
    left: tuple
    right: tuple


@dataclass
class Corpus:
    batches: dict
    targets: list[Target]


def _routine(lang, seed, steps, variant):
    family, a, b, c, x = FAMILIES[seed % len(FAMILIES)]
    name = f"{family}_{seed}"
    if variant == "distractor":
        name = "estimate_" + name
    elif variant in {"rename", "mixed"}:
        name = f"revised_{seed}"
        a, b, c, x = ("base", "delta", "factor", "total")
    params = ", ".join((a, b, c))
    if lang == "py":
        code = [f"def {name}({params}):", f"    {x} = {a} - {b} + {c}"]
    elif lang == "js":
        code = [f"function {name}({params}) {{", f"  let {x} = {a} - {b} + {c};"]
    else:
        code = [
            f"unsigned {name}(unsigned {a}, unsigned {b}, unsigned {c}) {{",
            f"  unsigned {x} = {a} - {b} + {c};",
        ]
    indent = "    " if lang == "py" else "  "
    tail = "" if lang == "py" else ";"
    rng = random.Random(SEED + seed)
    for j in range(steps):
        op = rng.randrange(len(STEPS))
        n = rng.randrange(3, 997)
        if variant == "distractor" and j % 3 == 1:
            # Similar vocabulary and two-thirds of the computation shared.
            op = (op + 5) % len(STEPS)
            n += 1
        elif variant in {"constant", "mixed"} and j == steps // 3:
            n += 17
        expr = STEPS[op].format(a=a, b=b, c=c, x=x, n=n)
        code.append(f"{indent}{x} = {expr}{tail}")
        if variant in {"logging", "mixed"} and j == steps // 2:
            log = {"py": f"print({x})", "js": f"console.log({x});", "c": f"trace({x});"}[lang]
            code.append(indent + log)
    code.append(f"{indent}return {x}{tail}")
    if lang != "py":
        code.append("}")
    return name, code


def build(*, scale=False, blocks=1, exact_percent=25):
    batches = {}
    targets = []
    for batch in range(1, 28):
        ba, bb = f"{batch:02}", f"{28 - batch:02}"
        afiles, bfiles = {}, {}
        for group, lang in enumerate(LANGS):
            for block in range(blocks):
                seed = batch * 10000 + group * 1000 + block
                # Keep modules manageable; the longest functions exercise truncation.
                if block % 8 == 0:
                    part = f"part{block // 8}/" if block else ""
                    apath = f"src/area{batch}/{part}compute.{lang}"
                    bpath = f"archive/shelf{bb}/{part}module.{lang}"
                    arows, brows = [], []
                steps = 22
                if scale:
                    steps = (91, 139, 211, 267)[block % 4] if block < blocks - blocks % 4 else 177
                # Fix A01 -> B27, including a verbatim sentinel in every language.
                scenario = "copy"
                if (
                    not (batch == 1 and block == 0)
                    and random.Random(seed).randrange(100) >= exact_percent
                ):
                    scenario = EDIT_TYPES[(batch + group + block) % len(EDIT_TYPES)]

                def add(rows, which, number, path, lang=lang, seed=seed, steps=steps):
                    name, source = _routine(lang, seed, steps, which)
                    first = len(rows) + 1
                    rows.extend(source)
                    return number, path, name, first, len(rows)

                left = add(arows, "original", ba, apath)
                if (seed + group) % 2 == 0:
                    add(brows, "distractor", bb, bpath)
                right = add(brows, scenario, bb, bpath)
                if (seed + group) % 2 == 1:
                    add(brows, "distractor", bb, bpath)
                targets.append(Target(lang, scenario, left, right))
                if (block + 1) % 8 == 0 or block + 1 == blocks:
                    afiles[apath] = ("\n".join(arows) + "\n").encode()
                    bfiles[bpath] = ("\n".join(brows) + "\n").encode()
        batches["A", ba] = afiles
        batches["B", bb] = bfiles
    # This unpaired query is excluded from recall; candidates for it are reported.
    batches["A", "27"]["probe/aliases.py"] = (
        b"def inventory_aliases(catalog):\n"
        b"    names = set()\n"
        b"    for entry in catalog.values():\n"
        b"        label = entry.get('alias', '').strip()\n"
        b"        if label and label.isalpha():\n"
        b"            names.add(label.casefold())\n"
        b"    return sorted(names)\n"
    )
    return Corpus(batches, targets)


def update(corpus):
    batches = dict(corpus.batches)
    changes = {}
    for key in (("A", "02"), ("B", "10"), ("A", "12"), ("B", "03")):
        files = dict(batches[key])
        if key == ("A", "02"):
            path = "src/area2/compute.js"
            files[path] = files[path].replace(b" = ", b" = 9 + ", 1)
        elif key == ("B", "10"):
            old = "archive/shelf10/module.py"
            files["moved/index.py"] = files.pop(old)
        else:
            files.clear()
        changes[key] = files
        if files:
            batches[key] = files
        else:
            del batches[key]
    targets = []
    for t in corpus.targets:
        if t.left[0] == "12" or t.right[0] == "03":
            continue
        if t.right[1] == "archive/shelf10/module.py":
            t = replace(t, right=("10", "moved/index.py", *t.right[2:]))
        if t.left[1] == "src/area2/compute.js" and t.left[3] == 1:
            t = replace(t, variant="edited")
        targets.append(t)
    return Corpus(batches, targets), changes


def inventory(corpus):
    rows = []
    lines = total = 0
    for (side, batch), files in sorted(corpus.batches.items()):
        for path, blob in sorted(files.items()):
            lines += len(blob.splitlines())
            total += len(blob)
            rows.append((side, batch, path, sha256(blob).hexdigest()))
    labels = [(t.lang, t.variant, t.left, t.right) for t in corpus.targets]
    fingerprint = sha256(json.dumps([rows, labels], separators=(",", ":")).encode()).hexdigest()
    return {
        "sha256": fingerprint,
        "batches": len(corpus.batches),
        "files": len(rows),
        "lines": lines,
        "source_bytes": total,
        "labeled_queries": len(labels),
    }


def identity(row):
    return row["batch"], row["path"], row["name"], row["start"], row["end"]


def signatures(results):
    """Canonical candidates and intervals. Never use SQLite row IDs or ranking ties as identities."""
    candidates = set()
    intervals = set()
    queries = set()
    for row in results:
        src = identity(row["left"])
        queries.add(src)
        for candidate in row["candidates"]:
            pair = src, identity(candidate["right"])
            candidates.add(pair)
            proof = candidate.get("verification") or {}
            for item in proof.get("ranges", []):
                intervals.add((*pair, proof["method"], tuple(item["left"]), tuple(item["right"])))
    return queries, candidates, intervals


def differences(first, second):
    report = {}
    for kind, a, b in zip(("queries", "candidates", "intervals"), first, second, strict=True):
        changed = sorted(a ^ b)
        report[kind] = {
            "difference": len(changed),
            "examples": changed[:5],
            "left": len(a),
            "right": len(b),
        }
    return report


def _score(summary):
    return {
        "queries": summary["queries"],
        "top1": summary["top1"],
        "top10": summary["top10"],
        "recall_at_10": round(summary["top10"] / summary["queries"], 6)
        if summary["queries"]
        else None,
        "with_ranges": summary["with_ranges"],
        "absent": summary["absent"],
        "empty": summary["empty"],
    }


def evaluate(targets, results):
    rows = {identity(row["left"]): row for row in results}
    invalid_ranges = 0
    for row in results:
        for candidate in row["candidates"]:
            proof = candidate.get("verification") or {}
            for interval in proof.get("ranges", []):
                for side, loc in (("left", row["left"]), ("right", candidate["right"])):
                    start, end = interval[side]
                    if not loc["start"] <= start <= end <= loc["end"]:
                        invalid_ranges += 1
    languages = {lang: Counter() for lang in LANGS}
    variants = {name: Counter() for name in ("copy", *EDIT_TYPES, "edited")}
    total = Counter()
    sentinel = []
    missed = []
    for target in targets:
        row = rows.get(target.left)
        ranked = row["candidates"][:10] if row else []
        match = next(
            (
                (i, item)
                for i, item in enumerate(ranked, 1)
                if identity(item["right"]) == target.right
            ),
            None,
        )
        rank, hit = match if match else (None, {})
        proof = hit.get("verification") or {}
        intervals = proof.get("ranges", [])
        metrics = {
            "queries": 1,
            "top1": int(rank == 1),
            "top10": int(bool(rank)),
            "with_ranges": int(bool(intervals)),
            "absent": int(row is None),
            "empty": int(row is not None and not ranked),
        }
        for bucket in total, languages[target.lang], variants[target.variant]:
            bucket.update(metrics)
        if not rank:
            missed.append(
                {
                    "left": target.left,
                    "expected": target.right,
                    "variant": target.variant,
                    "candidate_count": len(ranked),
                    "query_present": row is not None,
                }
            )
        if target.left[1] == f"src/area1/compute.{target.lang}" and target.left[3] == 1:
            sentinel.append(
                {
                    "left": target.left,
                    "expected": target.right,
                    "rank": rank,
                    "ranges": len(intervals),
                }
            )
    probe = next((row for row in results if row["left"]["name"] == "inventory_aliases"), None)
    return {
        "overall": _score(total),
        "languages": {k: _score(v) for k, v in languages.items()},
        "variants": {k: _score(v) for k, v in variants.items()},
        "batch_01_to_27": sentinel,
        "unmatched_probe_candidates": len(probe["candidates"]) if probe else None,
        "result_rows": len(results),
        "out_of_bounds_ranges": invalid_ranges,
        "observed_no_candidates": sum(not row["candidates"] for row in results),
        "missed": missed,
    }


def _memory(process):
    usage = process.memory_info().rss
    for child in process.children(recursive=True):
        try:
            usage += child.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return usage


@contextmanager
def monitor():
    """Sample process + children RSS. Includes the in-memory fixtures and prior results."""
    process = psutil.Process()
    stop = threading.Event()
    info = {"start_rss_bytes": _memory(process)}

    def sample():
        while True:
            info["peak_rss_bytes"] = max(info.get("peak_rss_bytes", 0), _memory(process))
            if stop.wait(0.05):
                return

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield info
    finally:
        stop.set()
        thread.join()
        info["peak_rss_bytes"] = max(info["peak_rss_bytes"], _memory(process))


def phase(idx, root, corpus, changes, *, shuffle=False):
    order = sorted(changes)
    if shuffle:
        random.Random(SEED).shuffle(order)
    with monitor() as memory:
        start = perf_counter()
        for side, batch in order:
            idx.stage(side, batch, changes[side, batch])
        staged = perf_counter()
        idx.run()
        built = perf_counter()
        stats = idx.summary()["stats"]
        results = idx.results()
        loaded = perf_counter()
    stats = {
        key: stats[key]
        for key in (
            "files",
            "functions",
            "truncated",
            "reused",
            "no_candidates",
            "fingerprints",
            "adaptive",
        )
    }
    stats["truncation_rate"] = (
        round(stats["truncated"] / stats["functions"], 6) if stats["functions"] else None
    )
    report = {
        "stage_calls": len(order),
        "stage_s": round(staged - start, 6),
        "run_s": round(built - staged, 6),
        "load_s": round(loaded - built, 6),
        "total_s": round(loaded - start, 6),
        "disk_bytes": sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
        **memory,
        "index": stats,
        "retrieval": evaluate(corpus.targets, results),
    }
    return report, signatures(results)


def run(*, scale=False, blocks=None, exact_percent=None):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.services.repository_index import store

    blocks = blocks if blocks is not None else (24 if scale else 1)
    exact_percent = exact_percent if exact_percent is not None else (85 if scale else 25)
    if not 1 <= blocks <= 24 or not 0 <= exact_percent <= 100:
        raise ValueError("blocks must be 1..24 and exact_percent 0..100")
    original = build(scale=scale, blocks=blocks, exact_percent=exact_percent)
    revised, changes = update(original)
    info = inventory(original)
    phases, diffs = {}, {}
    with TemporaryDirectory(prefix="lexflow-p2-") as folder:

        def fresh(name, serial):
            root = Path(folder) / name
            root.mkdir()
            return store.Repository(root, 1, f"{serial:032x}"), root

        active = fresh("active", 1)
        phases["cold"], cold = phase(*active, original, original.batches)
        if not scale:
            phases["shuffled"], reordered = phase(
                *fresh("shuffle", 2), original, original.batches, shuffle=True
            )
            diffs["cold_vs_shuffled"] = differences(cold, reordered)
        phases["incremental"], updated = phase(*active, revised, changes)
        if not scale:
            phases["full"], full = phase(*fresh("rebuilt", 3), revised, revised.batches)
            diffs["incremental_vs_full"] = differences(updated, full)
    checks = {
        "sentinels": all(
            len(p["retrieval"]["batch_01_to_27"]) == 3
            and all(row["rank"] is not None for row in p["retrieval"]["batch_01_to_27"])
            for p in phases.values()
        ),
        "all_queries_indexed": all(
            p["retrieval"]["overall"]["absent"] == 0 for p in phases.values()
        ),
        "labeled_targets_found": all(
            p["retrieval"]["overall"]["recall_at_10"] == 1 for p in phases.values()
        ),
        "verified_sentinels": all(
            row["ranges"] > 0 for p in phases.values() for row in p["retrieval"]["batch_01_to_27"]
        ),
        "updates_reused": phases["incremental"]["index"]["reused"] > 0,
        "reported_locations_in_bounds": all(
            p["retrieval"]["out_of_bounds_ranges"] == 0 for p in phases.values()
        ),
        "no_deleted_positions": not any(left[0] == "12" for left in updated[0])
        and not any(
            right[0] == "03" or right[1] == "archive/shelf10/module.py" for _, right in updated[1]
        ),
    }
    for kind, entries in diffs.items():
        checks[kind] = all(v["difference"] == 0 for v in entries.values())
    if scale and blocks == 24:
        checks["million_source_lines"] = info["lines"] >= 1_000_000
    return {
        "workload": "repository-batches-v1",
        "seed": SEED,
        "scale": scale,
        "blocks": blocks,
        "target_exact_percent": exact_percent,
        "python": platform.python_version(),
        "memory_basis": "Process tree RSS sampled every 50 ms during stage, run and read; includes fixtures.",
        "disk_basis": "All regular files in each index root after reading results.",
        "initial": info,
        "updated": inventory(revised),
        "phases": phases,
        "differences": diffs,
        "checks": checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scale", action="store_true", help="long functions, cold + incremental only"
    )
    parser.add_argument(
        "--blocks", type=int, choices=range(1, 25), help="functions per A file; default 1, scale 24"
    )
    parser.add_argument(
        "--exact-percent", type=int, help="target percent unchanged, plus fixed sentinels (0..100)"
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.exact_percent is not None and not 0 <= args.exact_percent <= 100:
        parser.error("--exact-percent must be between 0 and 100")
    report = run(scale=args.scale, blocks=args.blocks, exact_percent=args.exact_percent)
    if args.output:
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    for name, data in report["phases"].items():
        print(name, data["retrieval"]["overall"], data["index"], data["total_s"], "s")
    print(report["checks"])
    if args.check and not all(report["checks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
