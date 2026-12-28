"""Read-only extension with a separate process budget and no model dependencies."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .ancestry import ancestry
from .library import INDEX


def scan(snapshot):
    name, data = snapshot
    env = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    with tempfile.TemporaryDirectory() as directory:
        response = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("worker.py")), name],
            input=data,
            capture_output=True,
            cwd=directory,
            env=env,
            timeout=25,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    return json.loads(response.stdout)


def analyze(snapshots, origins):
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(scan, snapshots))
    index = INDEX.read_bytes()
    catalog = json.loads(index)
    hits = []
    partial = False
    for side, item in zip(("A", "B", "上游"), results, strict=False):
        partial |= bool(item["skipped"] or item["files_skipped"])
        for path, i, *count in item["excluded"] + item["matches"]:
            ref = catalog[i]
            hits.append(
                {
                    "side": side,
                    "path": path,
                    "package": ref["package"],
                    "license": ref["license"],
                    "source": ref["path"],
                    "sha256": ref["sha256"],
                    "exact": not count,
                    "shared": count[0] if count else None,
                }
            )
    total = sum(len(item["excluded"]) for item in results)
    library = {
        "digest": hashlib.sha256(index).hexdigest(),
        "packages": len({item["package"] for item in catalog}),
        "files": len(catalog),
        "checked": sum(item["js"] for item in results),
        "excluded": total,
        "hits": hits,
    }
    rows = []
    for group, label in [("cfg", "函数内控制流 CFG"), ("dfg", "定义与使用关系 DFG")]:
        a, b = [set(item[group]) for item in results[:2]]
        up = set(results[2][group]) if len(results) == 3 else set()
        common = (a & b) - up
        score = (
            round(len(common) / len((a | b) - up), 6) if a - up and b - up and not partial else None
        )
        samples = [
            " ↔ ".join(
                f"{path}:{line}（{size} 条边）"
                for path, line, size in [item[group][key] for item in results[:2]]
            )
            for key in sorted(common)[:6]
        ]
        rows.append(
            {
                "label": label,
                "left": len(a),
                "right": len(b),
                "excluded": len(a & b & up),
                "remaining": len(common),
                "similarity": score,
                "samples": samples,
            }
        )
    coverage = [
        {
            "functions": item["count"],
            "skipped": item["skipped"],
            "files_skipped": item["files_skipped"],
        }
        for item in results
    ]
    return {
        "version": "p0-v1",
        "git": ancestry(origins),
        "library": library,
        "rows": rows,
        "coverage": coverage,
        "partial": partial,
    }


def attach(report, snapshots, origins):
    try:
        report["advanced"] = analyze(snapshots, origins)
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        report["advanced"] = {"error": "增强分析未完成，本次仅提供基础比较结果。"}
