"""Bounded subprocess adapter. Only loaded for opt-in requests."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def attach(report, snapshots, expanded=False):
    env = {
        k: os.environ[k]
        for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "LEXFLOW_CODE_MODEL")
        if k in os.environ
    }
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
    if expanded:
        env["LEXFLOW_EXPANDED"] = "1"
    try:
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for index, (name, content) in enumerate(snapshots):
                path = Path(directory) / str(index)
                path.write_bytes(content)
                files.append([name, str(path)])
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).with_name("semantic.py"))],
                input=json.dumps(files).encode(),
                capture_output=True,
                env=env,
                cwd=directory,
                check=True,
                timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            report["semantic"] = json.loads(proc.stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        report["semantic"] = {
            "error": "本地语义模型未完成推理，请核对模型文件、摘要及运行依赖。基础比较仍有效。",
            "pairs": [],
        }


def card(data):
    if "error" in data:
        return {
            "id": "S14",
            "observation": data["error"],
            "support": "无模型输出。",
            "limit": "不能据此排除相似性。",
        }
    items = data["pairs"]
    samples = []
    for item in items[:3]:
        loc = " ↔ ".join(f"{path}:{line}" for path, line in (item["left"], item["right"]))
        samples.append(f"{loc} · 余弦 {item['score']:.4f}")
    return {
        "id": "S14",
        "observation": f"本地模型 {data['model']} 列出 {len(items)} 组语义候选。",
        "support": "；".join(samples) or "可编码函数样本不足。",
        "limit": data["limit"],
    }
