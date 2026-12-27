"""Opt-in P3 adapter. No parser or model imports in the API process."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def attach(report, snapshots):
    env = {
        k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ
    }
    try:
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for index, (name, content) in enumerate(snapshots):
                path = Path(directory) / str(index)
                path.write_bytes(content)
                files.append([name, str(path)])
            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(Path(__file__).with_name("correspondence.py")),
                ],
                input=json.dumps(files).encode(),
                capture_output=True,
                env=env,
                cwd=directory,
                check=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            report["refactoring"] = json.loads(proc.stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        report["refactoring"] = {
            "error": "函数重构分析未完成，请核对解析依赖或缩小比较范围。原有检测结果仍可使用。",
            "pairs": [],
        }


def cards(data):
    if "error" in data:
        return [
            {
                "id": "S15",
                "observation": data["error"],
                "support": "未得到重构指标。",
                "limit": "无法排除相似性。",
            }
        ]
    rows = []
    for role, s in zip("AB", data["sides"], strict=False):
        ratio = "不可比" if s["coverage"] is None else f"{s['coverage']:.2%}"
        rows.append(
            f"{role} 命中 {s['matched']}/{s['indexed']} 个函数，区间覆盖 {ratio}，跳过 {s['skipped']} 个文件，未索引 {s['omitted']} 个函数。"
        )
    examples = [
        " ↔ ".join(f"{path}:{line}" for path, line in (p["left"], p["right"]))
        for p in data["pairs"][:3]
    ]
    return [
        {
            "id": "S15",
            "observation": "".join(rows),
            "support": "覆盖不足或候选裁剪，比例停算。"
            if data["partial"]
            else (
                "已扣除与共同上游结构一致的函数。"
                if len(data["sides"]) == 3
                else "未提供共同上游，尚未排除公共来源。"
            ),
            "limit": data["limit"],
        },
        {
            "id": "S16",
            "observation": f"一对一候选 {data['singles']} 对，疑似拆分 {data['splits']} 组，疑似合并 {data['merges']} 组，近分或竞争候选 {data['ambiguous']} 对。",
            "support": "；".join(examples) or "未定位到符合阈值的对应关系。",
            "limit": "候选按语法结构推测，需排查公共模板、共同需求和第三方实现。",
        },
    ]
