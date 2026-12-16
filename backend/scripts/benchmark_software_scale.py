"""Run an isolated loopback comparison benchmark against a trusted local Python tree."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import io
import json
from math import ceil
import multiprocessing
import os
from pathlib import Path
import platform
import socket
import sys
from tempfile import TemporaryDirectory
import threading
import time
import zipfile

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def serve(sock, folder):
    os.environ["DATABASE_URL"] = "sqlite:///" + (Path(folder) / "bench.db").as_posix()
    os.environ["UPLOAD_DIR"] = folder
    from fastapi import FastAPI
    import uvicorn
    from app.api.software_comparison import router

    app = FastAPI()
    app.include_router(router)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", proxy_headers=False))
    server.run(sockets=[sock])


@contextmanager
def local_server():
    with TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = multiprocessing.get_context("spawn").Process(
            target=serve, args=(sock, folder)
        )
        server.start()
        try:
            with httpx.Client(trust_env=False, timeout=1) as client:
                for _ in range(100):
                    if not server.is_alive():
                        raise RuntimeError("Benchmark server exited")
                    try:
                        if client.get(url + "/docs").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.15)
                else:
                    raise TimeoutError("Benchmark server not ready")
            yield url + "/software-comparisons", psutil.Process(server.pid)
        finally:
            if server.is_alive():
                for child in psutil.Process(server.pid).children(recursive=True):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                server.terminate()
            server.join(5)
            if server.is_alive():
                server.kill()
                server.join()


def batches(root, inventory, budget):
    from app.services.software_worker import EXCLUDED, FILE_LIMIT

    entries = []
    size = 0
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(root)
            or EXCLUDED.intersection(s.lower() for s in relative.parts)
        ):
            inventory["ignored"] += 1
            continue
        if path.stat().st_size > FILE_LIMIT:
            inventory["oversize"] += 1
            continue
        raw = path.read_bytes()
        lines = len(raw.decode("utf-8-sig").splitlines())
        if entries and (len(entries) >= 256 or size + len(raw) > budget):
            yield entries
            entries = []
            size = 0
        entries.append((relative.as_posix(), raw, lines))
        size += len(raw)
    if entries:
        yield entries


def variant_index(entries):
    return next(
        (i for i, (_, data, _) in enumerate(entries) if len(data) + 23 <= 512 * 1024),
        None,
    )


def archive(entries, variant=False):
    stream = io.BytesIO()
    target = (
        variant_index(entries)
        if variant and sum(len(d) for _, d, _ in entries) + 23 <= 4194304
        else None
    )
    with zipfile.ZipFile(stream, "w") as z:
        for i, (name, data, _) in enumerate(entries):
            if i == target:
                data += b"\n# comparison control\n"
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def request(url, files, barrier=None):
    from app.services.software_comparison import report_digest

    with httpx.Client(trust_env=False, timeout=90) as client:
        if barrier:
            barrier.wait(timeout=20)
        start = time.perf_counter()
        response = client.post(url, files=files)
        row = dict(
            status=response.status_code, seconds=round(time.perf_counter() - start, 4)
        )
        if response.status_code == 200:
            report = response.json()["report"]
            profiles = report["profiles"]
            if report_digest(report) != report["sha256"] or [
                p["sha256"] for p in profiles
            ] != [sha256(files[side][1]).hexdigest() for side in ("left", "right")]:
                raise ValueError("Report or input digest mismatch")
            row.update(
                lines=[p["lines"] for p in profiles],
                files=[p["files"] for p in profiles],
                skipped=[len(p["skipped"]) for p in profiles],
                capped=[p["capped"] for p in profiles],
                similarity=report["metrics"]["similarity"],
                report=report["sha256"],
            )
        return row


def burst(url, count):
    barrier = threading.Barrier(count)

    def send(i):
        data = f"def calculate_{i}(x):\n return x * 3 + {i}\n".encode()
        return request(
            url, {key: (f"{key}.py", data) for key in ("left", "right")}, barrier
        )

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(send, range(count)))


def measure(url, entries, previous, rows, save, depth=0):
    files = {
        key: (key + ".zip", archive(entries, key == "right"))
        for key in ("left", "right")
    }
    digests = tuple(sha256(data).hexdigest() for _, data in files.values())
    expected = sum(e[2] for e in entries)
    target = variant_index(entries)
    extra = (
        0
        if digests[0] == digests[1]
        else 1 + int(not entries[target][1] or entries[target][1].endswith(b"\n"))
    )
    old = previous.get(digests)
    row = dict(old) if old else request(url, files)
    row.update(
        expected=expected,
        expected_files=len(entries),
        archive_sha256=list(digests),
        reused=bool(old),
        depth=depth,
    )
    row["verified"] = (
        row["status"] == 200
        and row.get("lines") == [expected, expected + extra]
        and row.get("files") == [len(entries)] * 2
        and row.get("similarity") == 1.0
    )
    row["split"] = row["status"] == 504 and len(entries) > 1 and depth < 5
    rows.append(row)
    print(
        len(rows), row["status"], expected, row["seconds"], row["verified"], flush=True
    )
    save()
    if row["split"]:
        mid = len(entries) // 2
        for part in (entries[:mid], entries[mid:]):
            measure(url, part, previous, rows, save, depth + 1)


def summarize(result, minimum):
    rows = [r for r in result["batches"] if not r["split"]]
    valid = [r for r in rows if r["verified"]]
    seconds = sorted(r["seconds"] for r in valid)
    result.update(
        verified_lines=sum(r["expected"] for r in valid),
        verified_files=sum(r["expected_files"] for r in valid),
        skipped_ast=sum(r["skipped"][0] for r in valid),
        capped_files=sum(r["capped"][0] for r in valid),
        attempted_seconds=round(sum(r["seconds"] for r in result["batches"]), 4),
        splits=len(result["batches"]) - len(rows),
        p95_seconds=seconds[ceil(len(seconds) * 0.95) - 1] if seconds else None,
        minimum_lines=minimum,
    )
    result["passed"] = (
        result["verified_lines"] >= minimum
        and len(valid) == len(rows)
        and all(
            any(r["status"] == 200 for r in group)
            and all(r["status"] in (200, 429) for r in group)
            for group in result["bursts"]
        )
    )


def sample(process, stop, stats):
    while not stop.is_set():
        try:
            total = sum(
                p.memory_info().rss
                for p in [process, *process.children(recursive=True)]
            )
            stats["peak_rss_bytes"] = max(stats.get("peak_rss_bytes", 0), total)
            stats["samples"] += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        stop.wait(0.2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch-kib", type=int, default=1536)
    parser.add_argument("--minimum-lines", type=int, default=1000000)
    parser.add_argument(
        "--resume",
        type=Path,
        help="Trusted JSON from this same build and machine. Match both archive digests.",
    )
    args = parser.parse_args()
    if (
        not args.source.is_dir()
        or not 512 <= args.batch_kib <= 4096
        or args.minimum_lines < 1
    ):
        parser.error(
            "Expected directory, batch size 512..4096 KiB and positive line target"
        )
    result = dict(
        python=platform.python_version(),
        system=platform.system(),
        batch_kib=args.batch_kib,
        inventory=dict(ignored=0, oversize=0),
        batches=[],
        memory=dict(samples=0),
        bursts=[],
        passed=False,
    )
    previous = {}
    if args.resume:
        prior = json.loads(args.resume.read_bytes())
        previous = {
            tuple(row["archive_sha256"]): row
            for row in prior["batches"]
            if row["status"] in (200, 504)
        }
        result["previous_memory"] = prior["memory"]
        result["resume_sha256"] = sha256(args.resume.read_bytes()).hexdigest()
    with (
        args.output.open("x", encoding="utf8") as out,
        local_server() as (url, process),
    ):

        def save():
            out.seek(0)
            json.dump(result, out, indent=2)
            out.truncate()
            out.flush()

        stop = threading.Event()
        sampler = threading.Thread(
            target=sample, args=(process, stop, result["memory"]), daemon=True
        )
        sampler.start()
        try:
            for count in (1, 2, 4, 8, 1):
                rows = burst(url, count)
                result["bursts"].append(rows)
                print("clients", count, [r["status"] for r in rows], flush=True)
                save()
            for entries in batches(
                args.source.resolve(), result["inventory"], args.batch_kib * 1024
            ):
                measure(url, entries, previous, result["batches"], save)
        finally:
            stop.set()
            sampler.join()
        summarize(result, args.minimum_lines)
        save()
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
