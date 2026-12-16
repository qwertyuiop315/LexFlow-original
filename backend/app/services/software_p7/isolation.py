"""One-shot offline worker for untrusted source and release comparisons."""

import base64
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Timer
from uuid import uuid4

OUTPUT_LIMIT = 2 * 1024 * 1024


def command(runtime, name):
    return [
        runtime,
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--pids-limit=64",
        "--memory=2g",
        "--memory-swap=2g",
        "--cpus=2",
        "--ulimit",
        "nofile=256:256",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777",
        "-i",
        "lexflow-review:1",
    ]


def run(items, mode):
    runtime = shutil.which("docker")
    if not runtime:
        raise RuntimeError("隔离运行环境不可用")
    name = "lexflow-" + uuid4().hex
    request = dict(
        mode=mode, files=[[n, base64.b64encode(d).decode()] for n, d in items]
    )
    with TemporaryFile() as stream:
        stream.write(json.dumps(request).encode())
        stream.seek(0)
        with subprocess.Popen(
            command(runtime, name),
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            timer = Timer(145, proc.kill)
            timer.start()
            try:
                raw = proc.stdout.read(OUTPUT_LIMIT + 1)
                if len(raw) > OUTPUT_LIMIT:
                    raise RuntimeError("输出超限")
                if proc.wait():
                    raise RuntimeError("隔离工作进程失败")
            finally:
                timer.cancel()
                if proc.poll() is None or proc.returncode:
                    proc.kill()
                    subprocess.run(
                        [runtime, "rm", "-f", name], timeout=10, capture_output=True
                    )
    result = json.loads(raw)
    if (
        not isinstance(result, dict)
        or result.get("mode") != mode
        or result.get("hashes") != [sha256(d).hexdigest() for _, d in items]
    ):
        raise RuntimeError("隔离输出不一致")
    return result


def evaluate(items, mode):
    report = dict(mode=mode, hashes=[sha256(d).hexdigest() for _, d in items])
    if mode == "source":
        from .logic import analyze

        result = analyze(items, True)
        report.update(expression=result["expression"], matched=result["matched"])
    elif mode == "native":
        from ..software_p1 import binary
        from . import native

        base = binary.compare(*items)
        if not base["compatible"]:
            raise ValueError("平台不一致")
        report.update(binary=base, native=native.compare(items))
    elif mode == "class":
        from . import bytecode

        result, _ = bytecode.compare(items)
        report.update(
            expression=result["expression"],
            matched=result["matched"],
            classes=result["classes"],
        )
    else:
        raise ValueError("不支持的任务")
    return report


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from app.services.software_p7.isolation import evaluate as worker

    payload = json.load(sys.stdin)
    items = [
        (name, base64.b64decode(text, validate=True)) for name, text in payload["files"]
    ]
    try:
        print(json.dumps(worker(items, payload["mode"])))
    except ValueError:
        print(
            json.dumps(
                dict(
                    mode=payload["mode"],
                    hashes=[sha256(d).hexdigest() for _, d in items],
                    invalid=True,
                )
            )
        )
