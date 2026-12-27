"""Run only the fixed suite in isolated interpreters. Never load a case or customer code."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

lock = threading.BoundedSemaphore(1)


def invoke(model=False,professional=False):
    env = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "LEXFLOW_CODE_MODEL")
        if key in os.environ
    }
    env.update(
        OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false"
    )
    args = [sys.executable, "-I", "-B", str(Path(__file__).with_name("runner.py"))]
    if professional:args.append('--professional')
    if model:
        args.append("--model")
    with tempfile.TemporaryDirectory() as directory:
        child = subprocess.run(
            args,
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=25,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(child.stdout)


def benchmark(model=False,professional=False):
    report = invoke(False,professional)
    report["semantic"] = {"status": "disabled"}
    if model:
        try:
            report["semantic"] = invoke(True)
        except (subprocess.SubprocessError, ValueError, OSError):
            report["semantic"] = {"status": "unavailable"}
    return report
