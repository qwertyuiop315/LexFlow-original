"""Measure an isolated TestClient and its actual document subprocesses. Run with psutil on the launcher only."""

import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
MIB = 1 << 20


def size(path):
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except FileNotFoundError:
            pass
    return total


def run(home):
    os.environ["LEXFLOW_ORIGIN_DATA"] = str(home)
    os.environ["LEXFLOW_ORIGIN_REMOTE_DISABLED"] = "1"
    os.environ["LEXFLOW_ORIGIN_KEY"] = uuid4().hex
    from fastapi.testclient import TestClient
    from contextlib import closing
    import main

    headers = {
        "x-origin-owner": "a" * 64,
        "x-origin-key": os.environ["LEXFLOW_ORIGIN_KEY"],
    }
    timings = {}
    cases = {
        "txt": "".join(
            f"记录{j} "
            + "本次为公开展览整理所有参展作品的草稿和修订时间，便于参观者查阅材料。"
            * 24
            + "\n"
            for j in range(8)
        ),
        "py": "".join(
            f"def total_{i}(rows):\n    amount = 0\n    for row in rows:\n        if row > 0:\n            amount += row\n    return amount\n\n"
            for i in range(35)
        ),
        "c": "".join(
            f"int sum_{i}(int n) {{\n int s=0;\n for(int j=0;j<n;j++) {{\n  s+=j;\n }}\n return s;\n}}\n"
            for i in range(60)
        ),
    }
    with TestClient(main.app, headers=headers) as c:
        for ext, source in cases.items():
            samples = []
            for i in range(20):
                data = (source + (" " * i)).encode()
                begin = time.perf_counter()
                m = (
                    c.post("/materials?document=1", content=data)
                    .raise_for_status()
                    .json()
                )
                job = (
                    c.post(
                        "/runs",
                        json=dict(
                            material_id=m["id"],
                            operation_id=str(uuid4()),
                            filename="test." + ext,
                        ),
                    )
                    .raise_for_status()
                    .json()
                )
                url = "/runs/" + job["id"]
                while c.get(url).raise_for_status().json()["state"] in (
                    "queued",
                    "running",
                ):
                    if time.perf_counter() - begin > 30:
                        raise TimeoutError
                    time.sleep(0.02)
                report = c.get(url + "/results").raise_for_status().json()
                if (
                    report["source_sha256"] != m["sha"]
                    or not report["document"]["model_sha256"]
                ):
                    raise RuntimeError("invalid result")
                doc = report["document"]
                if doc["file_score"] is None and not any(
                    u["score"] is not None for u in doc["units"]
                ):
                    raise RuntimeError("workload did not exercise scoring")
                samples.append(round((time.perf_counter() - begin) * 1000, 2))
            timings[ext] = dict(
                base_bytes=len(source.encode()),
                samples_ms=samples,
                p50_ms=statistics.median(samples),
                p95_ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            )
    before = size(home)
    with closing(main.connect()) as db:
        db.execute("UPDATE jobs SET created=0")
        db.execute("UPDATE materials SET created=0")
        main.collect(db)
        rows = {
            table: db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
            for table in (
                "jobs",
                "materials",
                "documents",
                "combined_reports",
                "grants",
            )
        }
    return dict(
        timings=timings,
        remaining_rows=rows,
        remaining_materials=len(list(home.glob("*.docdata"))),
        remaining_parts=len(list(home.glob("*.part"))),
        before_cleanup_bytes=before,
        after_cleanup_bytes=size(home),
        cloud_calls=0,
        actual_cost_usd=0,
    )


def benchmark(runtime):
    import psutil

    peak = disk = 0
    with tempfile.TemporaryDirectory(prefix="origin-benchmark-") as directory:
        home = Path(directory)
        with subprocess.Popen(
            [str(runtime), "-B", __file__, "--worker", directory],
            stdout=subprocess.PIPE,
            env={**os.environ, "PYTHONUTF8": "1"},
        ) as child:
            proc = psutil.Process(child.pid)
            while child.poll() is None:
                try:
                    peak = max(
                        peak,
                        sum(
                            p.memory_info().rss
                            for p in [proc, *proc.children(recursive=True)]
                        ),
                    )
                except psutil.NoSuchProcess:
                    pass
                disk = max(disk, size(home))
                time.sleep(0.025)
            if child.wait():
                raise RuntimeError("benchmark failed")
            report = json.loads(child.stdout.read())
    env = runtime.parent.parent
    install = dict(
        environment=size(env),
        aic=(env.parent / "aic").stat().st_size,
        models=size(ROOT / "models"),
        python=sum(
            p.stat().st_size
            for p in ROOT.glob("*.py")
            if not p.name.startswith(("test_", "release_", "train_", "evaluate_"))
        ),
    )
    report.update(
        install_bytes=install,
        peak_rss_mib=round(peak / MIB, 2),
        peak_temp_mib=round(max(disk, report["before_cleanup_bytes"]) / MIB, 2),
        install_mib=round(sum(install.values()) / MIB, 2),
    )
    policy = json.loads((ROOT / "release_policy.json").read_bytes())
    report["resource_pass"] = (
        all(
            report[k] <= policy["max_temp_mib" if k == "peak_temp_mib" else "max_" + k]
            for k in ("peak_rss_mib", "peak_temp_mib", "install_mib")
        )
        and max(v["p95_ms"] for v in report["timings"].values()) <= policy["max_p95_ms"]
        and not any(report["remaining_rows"].values())
        and not report["remaining_materials"]
        and not report["remaining_parts"]
    )
    return report


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        print(json.dumps(run(Path(sys.argv[2]))))
    else:
        result = benchmark(Path(sys.argv[1]).resolve())
        Path(sys.argv[2]).write_text(json.dumps(result, indent=2) + "\n")
        print(
            {k: v for k, v in result.items() if k != "timings"},
            [v["p95_ms"] for v in result["timings"].values()],
        )
