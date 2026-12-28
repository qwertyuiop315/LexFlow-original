"""P5 orchestration. The parser subprocess never receives network credentials."""

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..software_p0.ancestry import ancestry
from .history import fetch


def worker(rows, mode):
    env = {
        k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ
    }
    with tempfile.TemporaryDirectory() as directory:
        files = []
        for i, (name, data, *rest) in enumerate(rows):
            path = Path(directory) / str(i)
            path.write_bytes(data)
            files.append([name, str(path), *rest])
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).with_name("archaeology.py")),
            ],
            input=json.dumps({mode: files}).encode(),
            capture_output=True,
            check=True,
            cwd=directory,
            env=env,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(proc.stdout)


def attach(report, snapshots):
    try:
        local = worker(snapshots, "snapshots")
    except (ValueError, OSError, subprocess.SubprocessError):
        report["archaeology"] = {"error": "技术考古解析未完成，已保留其他比较结果。"}
        return
    origins = [p.get("github") for p in report["profiles"][:2]]
    git = report.get("advanced", {}).get("git")
    if not git:
        git = ancestry(origins)
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [
            pool.submit(fetch, o, s["focus"]) for o, s in zip(origins, local["sides"], strict=False)
        ]
        results = [task.result() for task in tasks]
    history = [trace for trace, _ in results]
    versions = [v for _, rows in results for v in rows]
    if versions:
        try:
            parsed = worker(
                [(name, data, anchor) for _, name, data, anchor in versions], "versions"
            )
            for (event, *_), record in zip(versions, parsed, strict=False):
                event.update(record)
        except (ValueError, OSError, subprocess.SubprocessError):
            for trace in history:
                if trace["events"]:
                    trace["gaps"].append("历史函数解析未完成")
    report["archaeology"] = {"version": "p5-v1", "local": local, "history": history, "git": git}


def cards(data):
    if "error" in data:
        return [
            {
                "id": "S19",
                "observation": data["error"],
                "support": "没有可用的考古结果。",
                "limit": "无法判断来源。",
            }
        ]
    local = data["local"]
    history = data["history"]
    git = data["git"]
    profiles = []
    samples = []
    checks = []
    times = []
    for role, side, trace in zip("AB", local["sides"], history, strict=False):
        profiles.append(
            f"{role} 纳入 {side['files']} 个文件，索引 {side['indexed']} 个函数，测试候选文件 {side['tests']} 个。"
        )
        fn = side["focus"]
        if fn:
            samples.append(f"{role} {fn['path']}:{fn['line']} · {fn['name']}")
            for path, line in fn["tests"][:1]:
                checks.append(f"{role} {path}:{line}")
        matches = [e for e in trace["events"] if e["state"] in ("head", "same", "renamed")]
        times.append(
            f"{role} {len(trace['events'])} 个提交，样本结构可见 {len(matches)} 次。"
            if trace["events"]
            else f"{role} 无可核对提交。"
        )
        if matches:
            e = matches[-1]
            times.append(
                f"最远可见样本 {e['commit'][:12]} · {e['date'][:10]} · {e['path']}:{e['line']}。"
            )
        for ref in trace["refs"]:
            checks.append(
                f"{role} {ref['commit'][:12]} · {'PR' if ref['kind'] == 'pull' else 'Issue'} #{ref['number']}"
            )
    return [
        {
            "id": "S19",
            "observation": "".join(profiles),
            "support": "；".join(samples) or "无可追踪函数。",
            "limit": ("解析或采样不完整。" if local["partial"] else "")
            + (
                "选取共同结构样本，需排除通用实现。"
                if local["shared"]
                else "两侧独立选样，未建立共同函数对应。"
            ),
        },
        {
            "id": "S20",
            "observation": "".join(times),
            "support": git["summary"],
            "limit": "每侧最多五个首父链提交。最远可见记录不能确定首次创作、作者、接触或复制方向。",
        },
        {
            "id": "S21",
            "observation": f"核对到 {sum(len(h['refs']) for h in history)} 个公开提交引用，排除 {local['excluded']} 种上游共有结构。",
            "support": "；".join(checks) or "未获得可引用的关联记录。",
            "limit": "编号存在仅说明提交提及该记录。测试文件文本命中不证明执行、覆盖或设计动机。",
        },
    ]
