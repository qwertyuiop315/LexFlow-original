"""Opt-in P4 adapter. No parser or model imports in the API process."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Bounded, in-memory, per-case cache. The API serializes software comparisons.
_previous = (None, {})


def attach(report, snapshots, case_id=None):
    global _previous
    prior = _previous[1] if case_id is not None and case_id == _previous[0] else {}
    _previous = (None, {})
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
                    str(Path(__file__).with_name("topology.py")),
                ],
                input=json.dumps({"files": files, "cache": prior}).encode(),
                capture_output=True,
                env=env,
                cwd=directory,
                check=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            response = json.loads(proc.stdout)
            report["architecture"] = response["result"]
            if case_id is not None:
                _previous = (case_id, response["cache"])
    except (ValueError, OSError, subprocess.SubprocessError):
        report["architecture"] = {
            "error": "架构分析未完成，请核对解析依赖或缩小比较范围。原有检测结果仍可使用。",
            "pairs": [],
        }


def cards(data):
    if "error" in data:
        return [
            {
                "id": "S17",
                "observation": data["error"],
                "support": "未产生架构结果。",
                "limit": "不能据此排除架构对应。",
            }
        ]
    a, b = data["sides"]
    score = "不可比" if data["similarity"] is None else f"{data['similarity']:.2%}"
    sample = "；".join(
        f"{a['nodes'][x['a']]['label']} ↔ {b['nodes'][x['b']]['label']}（{x['count']} 个独有结构锚点）"
        for x in data["links"][:3]
    )
    return [
        {
            "id": "S17",
            "observation": f"组件 A {len(a['nodes'])} 个、B {len(b['nodes'])} 个，候选对应 {len(data['links'])} 对，竞争暂缓 {data['conflicts']} 对。",
            "support": sample or "未找到足够的独有结构证据。",
            "limit": data["limit"],
        },
        {
            "id": "S18",
            "observation": f"可对齐依赖交集 {data['common']} 条，联合 {data['union']} 条，交并比 {score}。循环组件组 A {len(a['cycles'])}、B {len(b['cycles'])}，成员对应 {data['cycle_groups']} 组。",
            "support": f"跨仓依赖 A {a['cross_repo']}、B {b['cross_repo']}。未解析或歧义引用 A {a['unresolved'] + a['ambiguous']}、B {b['unresolved'] + b['ambiguous']}。",
            "limit": "单侧观测不能证明另一方删除了依赖。共同上游仅排除组件匹配锚点，图仍展示可见依赖。",
        },
    ]
