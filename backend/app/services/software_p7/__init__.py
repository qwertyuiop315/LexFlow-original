"""Opt-in P7 adapter. No parser or model imports in the API process."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def attach(report, snapshots, *, alignment=False):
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
                    str(Path(__file__).with_name("logic.py")),
                    *(["--ranges-v4"] if alignment else []),
                ],
                input=json.dumps(files).encode(),
                capture_output=True,
                env=env,
                cwd=directory,
                check=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            from .rules import assess

            report["professional"] = assess(report, json.loads(proc.stdout))
    except (ValueError, OSError, subprocess.SubprocessError):
        report["professional"] = {
            "error": "逻辑分析未完成，请核对解析依赖或缩小比较范围。原有检测结果仍可使用。",
            "pairs": [],
        }


def cards(d):
    if "error" in d:
        return [
            {
                "id": "S22",
                "observation": d["error"],
                "support": "没有逻辑检测结果。",
                "limit": "需另行复核。",
            }
        ]
    result = [
        {
            "id": "S22",
            "observation": f"逻辑候选 {d['matched']} 对，单一数值差异 {d['changed']} 对。",
            "support": "；".join(
                f"{role} 索引 {s['indexed']} 个函数，完成 {s['sliced']} 个依赖切片"
                for role, s in zip("AB", d["sides"], strict=False)
            ),
            "limit": d["limit"],
        },
        {
            "id": "S23",
            "observation": "复核顺序 · " + d["level"],
            "support": "；".join(d["reasons"]),
            "limit": "；".join(d["cautions"]),
        },
    ]
    if "expression" in d:
        ranges = d["expression"]
        filters = ranges["filters"]
        scope = "覆盖不完整。" if ranges["partial"] else ""
        baseline = "已提供上游。" if ranges["baseline"] else "缺少共同上游。"
        result.append(
            {
                "id": "S24",
                "observation": f"共同窗口 {ranges['shared']} 个，排除上游 {filters['upstream']}、重复 {filters['repeated']}、低多样性 {filters['simple']}，形成 {ranges['total']} 段待核实现。",
                "support": "检查双方行范围内的语句安排、常量与操作数，并列出可替代写法。",
                "limit": scope
                + baseline
                + "功能目标、算法思想、接口约束和通用写法需单独辨析。候选仅供人工审查。",
            }
        )
        if aligned := ranges.get("alignment"):
            if excluded := aligned.get("excluded_windows"):
                result[-1]["support"] += (
                    f"另排除与改动重合或跨越不完整语句的连续窗口 {excluded} 个。"
                )
            pairs = aligned["pairs"]
            a, b = aligned["matched_tokens"]
            gap = "近似定位覆盖不完整。" if aligned["partial"] else ""
            result.append(
                {
                    "id": "S25",
                    "observation": f"近似对应 {len(pairs)} 段，保留词元 A 侧 {a} 个、B 侧 {b} 个。",
                    "support": "可按双侧行号检查改写位置。只统计保留区间，不能与连续窗口相加。",
                    "limit": gap
                    + baseline
                    + "仅检查 C 和 Python。对应关系不能确定复制方向、权属或侵权。",
                }
            )
    return result
