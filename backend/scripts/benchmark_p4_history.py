"""Frozen Python history benchmark. Never import or execute downloaded code.

Use --fetch once with an explicit cache outside the repository. Subsequent runs
are offline and check the manifest, Git parents, files, intervals and definitions.
No API server, application workspace or production database is required.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import sqlite3
import sys
import time
import tokenize
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
MANIFEST = BACKEND / "tests/p4_history_cases.json"
PIN = "d0bdc3520582afbb92f195d3dbfd74df09a09e62bdf96f2eb71c6493423f47bb"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def get(url):
    import httpx

    # Only pinned public GitHub API and raw-file URLs constructed from the manifest.
    reply = httpx.get(url, timeout=30, follow_redirects=True)
    reply.raise_for_status()
    return reply.content


def store(path, data):
    with path.open("xb") as out:
        out.write(data)


def load(cache, fetch):
    source = MANIFEST.read_text(encoding="utf-8")
    ensure(sha(source.encode()) == PIN, "留测清单发生变化，不能沿用原来的成绩。")
    graph = json.loads(source)
    blobs = {}
    files = {}
    for key, item in graph["snapshots"].items():
        name, commit = item["repo"], item["commit"]
        meta = cache / (commit + ".json")
        if fetch:
            remote = json.loads(get(f"https://api.github.com/repos/{name}/git/commits/{commit}"))
            pair = {"commit": remote["sha"], "parents": [x["sha"] for x in remote["parents"]]}
            ensure(pair == {k: item[k] for k in pair}, f"{key} 的提交或父节点顺序异常")
            if not meta.exists():
                store(meta, json.dumps(pair).encode())
        confirm = json.loads(meta.read_text(encoding="utf-8"))
        ensure(
            confirm == {"commit": commit, "parents": item["parents"]}, f"{key} 的提交元数据不一致"
        )
        files[key] = {}
        for path, desc in item["files"].items():
            digest = desc["sha256"]
            local = cache / digest
            if fetch:
                # Check every path at its own commit, even when two raw bodies are identical.
                data = get(f"https://raw.githubusercontent.com/{name}/{commit}/{path}")
                ensure(sha(data) == digest, f"下载的 {key}:{path} 内容与清单不一致")
                if not local.exists():
                    store(local, data)
            if digest not in blobs:
                blobs[digest] = local.read_bytes()
            raw = blobs[digest]
            ensure(
                sha(raw) == digest
                and len(raw) == desc["bytes"]
                and len(raw.splitlines()) == desc["lines"],
                f"缓存损坏 {key}:{path}",
            )
            files[key][path] = raw
    return graph, files


def identity(entry):
    return (entry["path"], entry["name"], *entry["function"])


def anchors(graph, files):
    """Independent oracle using CPython's AST/tokenizer, not either matcher."""
    definitions = {}
    active = {}
    for key, paths in files.items():
        for path, raw in paths.items():
            tree = ast.parse(raw)
            definitions[key, path] = {
                (n.name, n.lineno, n.end_lineno)
                for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            active[key, path] = {
                token.start[0]
                for token in tokenize.tokenize(io.BytesIO(raw).readline)
                if token.type in {tokenize.NAME, tokenize.NUMBER, tokenize.STRING, tokenize.OP}
                and token.string not in {"(", ")", "[", "]", "{", "}", ",", ":", ";"}
            }

    def check(key, region):
        path, name, first, last = identity(region)
        lo, hi = region["lines"]
        part = b"\n".join(files[key][path].splitlines()[lo - 1 : hi])
        ensure(
            (name, first, last) in definitions[key, path]
            and first <= lo <= hi <= last
            and sha(part) == region["sha256"],
            f"{key}:{path} 函数或区间不符",
        )
        return part

    for task in graph["cases"]:
        snippet = check(task["source"], task["anchor"])
        for target in task["targets"]:
            key = target["version"]
            for region in target["expected"]:
                ensure(check(key, region) in snippet, "标注的保留区间不在源片段中")
                a, b = region["lines"]
                ensure(active[key, region["path"]].intersection(range(a, b + 1)), "区间没有有效行")
            for region in target["controls"]:
                check(key, region)
    return active, definitions


def stats():
    return {
        "scanned_files": 0,
        "candidate_positions": 0,
        "proof_checks": 0,
        "automatic_checks": 0,
        "followup_checks": 0,
        "errors": [],
        "same_path_missing": 0,
    }


def p2(source, destinations, same_path):
    """Recreate P2 independently for a single A file and each B file.

    Recheck all ten retrieved candidates, including those P2 normally defers.
    This intentionally gives the whole-function baseline additional checks.
    """
    from app.services.repository_index import fingerprints as fp
    from app.services.repository_index import search

    anchor, lhs = source
    path = anchor["path"]
    out = []
    met = stats()
    if same_path and path not in destinations:
        met["same_path_missing"] = 1
        return out, met, None
    left = fp.extract(path, lhs)
    if left["partial"]:
        met["errors"].extend(left["issues"])
    for name, rhs in destinations.items():
        if same_path and name != path:
            continue
        met["scanned_files"] += 1
        right = fp.extract(name, rhs)
        if right["partial"]:
            met["errors"].extend(right["issues"])
        with closing(sqlite3.connect(":memory:")) as db:
            db.row_factory = sqlite3.Row
            db.execute(
                "CREATE TABLE files(id INTEGER PRIMARY KEY,side TEXT,batch TEXT,path TEXT,digest TEXT,cache_key TEXT)"
            )
            search.create(db)
            initialized = set()
            for i, (side, p, data, result) in enumerate(
                [("A", path, lhs, left), ("B", name, rhs, right)], 1
            ):
                digest = sha(data)
                db.execute(
                    "INSERT INTO files VALUES (?,?,?,?,?,?)", (i, side, side, p, digest, digest)
                )
                if digest not in initialized:
                    search.index(db, digest, result["functions"])
                    initialized.add(digest)
            search.prepare(db)
            item = next(
                (
                    r
                    for r in search.query(db, 1, 10)
                    if [r["function"]["start"], r["function"]["end"]] == anchor["function"]
                    and r["function"]["name"] == anchor["name"]
                ),
                None,
            )
        if not item:
            met["errors"].append("P2 未收录锚点函数")
            continue
        if item["partial"]:
            met["errors"].extend(item["issues"])
        found = False
        for rank, entry in enumerate(item["candidates"]):
            met["proof_checks"] += 1
            met["candidate_positions"] += 1
            met["followup_checks" if found or rank >= 3 else "automatic_checks"] += 1
            fn = entry["function"]
            proof = fp.verify(path, lhs, item["function"], name, rhs, fn)
            if proof:
                found = True
                out.append(
                    {
                        **proof,
                        "path": name,
                        "name": fn["name"],
                        "start": fn["start"],
                        "end": fn["end"],
                    }
                )
    return out, met, None


def p4(source, destinations):
    from app.services.repository_index.fragment import Fragment

    anchor, lhs = source
    met = stats()
    try:
        f = Fragment(anchor["path"], lhs, *anchor["lines"])
    except ValueError as exc:
        met["errors"].append(str(exc))
        return [], met, None
    out = []
    for name, rhs in destinations.items():
        result = f.scan(name, rhs)
        met["scanned_files"] += 1
        met["errors"].extend(result["gaps"])
        out.extend({**hit, "path": name} for hit in result["hits"])
    # The public scan API exposes matching positions, not internal proof attempts.
    for field in ("proof_checks", "automatic_checks", "followup_checks", "candidate_positions"):
        met[field] = None
    return out, met, f.coverage(out)


def score(case, target, hits, active, threshold):
    """Credit only paired anchors and target lines in the labelled function."""
    key = target["version"]
    left_start, left_end = case["anchor"]["lines"]
    matched = defaultdict(set)
    for hit in hits:
        f = (hit["path"], hit["name"], hit["start"], hit["end"])
        for span in hit["ranges"]:
            lo, hi = span["left"]
            if hi >= left_start and lo <= left_end:
                a, b = span["right"]
                matched[f].update(range(a, b + 1))
    positive = {identity(e) for e in target["expected"]}
    negative = {identity(e) for e in target["controls"]}
    labels = []
    for exp in target["expected"]:
        lo, hi = exp["lines"]
        oracle = active[key, exp["path"]].intersection(range(lo, hi + 1))
        located = oracle.intersection(matched.get(identity(exp), set()))
        labels.append(
            {
                "position": identity(exp),
                "lines": [lo, hi],
                "target_lines": len(oracle),
                "located": len(located),
                "hit": len(located) / len(oracle) >= threshold,
            }
        )
    return {
        "target_intervals": len(labels),
        "found_intervals": sum(r["hit"] for r in labels),
        "target_lines": sum(r["target_lines"] for r in labels),
        "found_lines": sum(r["located"] for r in labels),
        "hard_negatives": len(negative),
        "false_positive_controls": len(matched.keys() & negative),
        "no_target_pairs": int(not positive),
        "false_positive_pairs": int(not positive and bool(matched)),
        "results_to_inspect": len(matched),
        "off_target_positions": len(matched.keys() - positive),
        "raw_proof_positions": len(hits),
        "proof_ranges": sum(len(hit["ranges"]) for hit in hits),
        "anchor_ranges": sum(
            1
            for hit in hits
            for part in hit["ranges"]
            if part["left"][1] >= left_start and part["left"][0] <= left_end
        ),
        "intervals": labels,
        "controls_triggered": sorted(matched.keys() & negative),
        "off_target": sorted(matched.keys() - positive),
    }


def aggregate(rows):
    sums = Counter()
    for row in rows:
        sums.update({k: v for k, v in row.items() if type(v) is int})

    def rate(a, b):
        return round(sums[a] / sums[b], 5) if sums[b] else None

    return {
        **sums,
        "version_pairs": len(rows),
        "missed_intervals": sums["target_intervals"] - sums["found_intervals"],
        "interval_recall": rate("found_intervals", "target_intervals"),
        "line_recall": rate("found_lines", "target_lines"),
        "hard_negative_fpr": rate("false_positive_controls", "hard_negatives"),
        "negative_pair_fpr": rate("false_positive_pairs", "no_target_pairs"),
        "partial_pairs": sum(bool(row["errors"]) for row in rows),
        "elapsed_ms": round(sum(row["elapsed_ms"] for row in rows), 2),
    }


def measure(method, graph, files, active, definitions):
    rows = []
    for case in graph["cases"]:
        anchor = case["anchor"]
        source = (anchor, files[case["source"]][anchor["path"]])
        for target in case["targets"]:
            version = target["version"]
            destinations = files[version]
            start = time.perf_counter()
            if method == "fragment":
                hits, m, coverage = p4(source, destinations)
            else:
                hits, m, coverage = p2(source, destinations, method == "p2_same_path")
            elapsed = 1000 * (time.perf_counter() - start)
            metrics = score(case, target, hits, active, graph["threshold"])
            rows.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "source": case["source"],
                    "version": version,
                    "available_files": len(destinations),
                    "available_positions": sum(len(definitions[version, p]) for p in destinations),
                    "elapsed_ms": round(elapsed, 4),
                    "anchor_coverage": coverage,
                    **m,
                    **metrics,
                    "hits": [
                        {
                            k: h[k]
                            for k in (
                                "path",
                                "name",
                                "start",
                                "end",
                                "method",
                                "ranges",
                                "matched_tokens",
                            )
                        }
                        for h in hits
                    ],
                }
            )
    return {
        "summary": aggregate(rows),
        "categories": {
            cat: aggregate([row for row in rows if row["category"] == cat])
            for cat in sorted({r["category"] for r in rows})
        },
        "details": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument(
        "--fetch", action="store_true", help="从公开 GitHub 下载清单指定文件并核验父提交"
    )
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument(
        "--method", choices=("p2_same_path", "p2_each_file", "fragment", "all"), default="all"
    )
    parser.add_argument("--out", type=Path)
    opts = parser.parse_args()
    cache = opts.cache.resolve()
    for path in [cache, *([opts.out.resolve()] if opts.out else [])]:
        ensure(not path.is_relative_to(BACKEND.parent), "请将缓存和输出放在仓库外。")
    cache.mkdir(parents=True, exist_ok=True)
    graph, files = load(cache, opts.fetch)
    active, definitions = anchors(graph, files)
    if opts.validate_only:
        print(f"{len(graph['cases'])} anchors, {len(files)} snapshots, {PIN}")
        return
    from app.services.repository_index import fingerprints as fp
    from app.services.repository_index import search

    methods = (
        ("p2_same_path", "p2_each_file", "fragment") if opts.method == "all" else (opts.method,)
    )
    versions = {"fingerprints": fp.VERSION, "search": search.VERSION}
    if "fragment" in methods:
        from app.services.repository_index.fragment import VERSION

        versions["fragment"] = VERSION
    output = {
        "manifest_sha256": PIN,
        "rules": versions,
        "python": sys.version.split()[0],
        "methods": {},
    }
    for method in methods:
        # Warm up the tokenizer/parser on a separate, synthetic function.
        sample = b"def sample(q, unit):\n    base = q * unit\n    return base + (base // 4) * 5\n"
        warm = ({"path": "warm.py", "function": [1, 3], "lines": [2, 3], "name": "sample"}, sample)
        start = time.perf_counter()
        if method == "fragment":
            p4(warm, {"warm.py": sample})
        else:
            p2(warm, {"warm.py": sample}, True)
        elapsed = round(1000 * (time.perf_counter() - start), 2)
        result = measure(method, graph, files, active, definitions)
        result["warmup_ms"] = elapsed
        if method == "fragment":
            goals = graph["goals"]
            r = result["summary"]
            result["gates"] = {
                "interval_recall": r["interval_recall"] >= goals["interval_recall"],
                "hard_negative_fpr": r["hard_negative_fpr"] <= goals["hard_negative_fpr"],
            }
        output["methods"][method] = result
        print(method, json.dumps(result["summary"], ensure_ascii=False), flush=True)
    if opts.out:
        store(opts.out, json.dumps(output, ensure_ascii=False, indent=2).encode())


if __name__ == "__main__":
    main()
