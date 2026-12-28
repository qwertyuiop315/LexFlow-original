"""Bounded comparison of decompiler output for two local release files."""

import json
import logging
import os
import re
import subprocess
import sys
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

LIMIT = 12
LARGE_LIMIT = 36
MAX_SIZE = 8 * 1024 * 1024
LOCALS = re.compile(r"\b(?:v\d+|a\d+|sub_[0-9a-fA-F]+|loc_[0-9a-fA-F]+)\b")


def normalize(text):
    names = {}
    body = text.partition("{")[2]
    if not body or len(body) > 65536:
        return None
    normalized = LOCALS.sub(lambda match: names.setdefault(match[0], str(len(names)) + "@"), body)
    if len(normalized.split()) < 12:
        return None
    return sha256(" ".join(normalized.split()).encode()).hexdigest()


def spread(values, limit):
    if len(values) <= limit:
        return values
    return [values[i * (len(values) - 1) // (limit - 1)] for i in range(limit)]


def ranges_for(project):
    obj = project.loader.main_object
    sections = [s for s in obj.sections if s.is_executable and s.memsize]
    if not sections:
        sections = [s for s in obj.segments if s.is_executable and s.memsize]
    pages = []
    for s in sections:
        if s.memsize > 2 * MAX_SIZE or len(pages) > 8192:
            raise ValueError("执行区域超限")
        for start in range(s.min_addr, s.max_addr + 1, 16384):
            pages.append((start, min(start + 16384, s.max_addr + 1)))
    if not pages:
        raise ValueError("没有可分析的执行区域")
    return sorted(pages)


def recover(data, angr, large=False):
    project = angr.Project(
        BytesIO(data),
        auto_load_libs=False,
        load_debug_info=False,
        main_opts={"backend": "pe" if data.startswith(b"MZ") else "elf"},
    )
    options = {}
    scope = {}
    if large:
        pages = ranges_for(project)
        regions = spread(pages, 12)
        options = {
            "regions": regions,
            "start_at_entry": False,
            "symbols": False,
            "function_prologues": True,
            "data_references": False,
            "eh_frame": False,
            "exceptions": False,
        }
        scope = {
            "pages": len(pages),
            "sampled": len(regions),
            "ranges": [
                [
                    hex(a - project.loader.main_object.mapped_base),
                    hex(b - project.loader.main_object.mapped_base),
                ]
                for a, b in regions
            ],
        }
    graph = project.analyses.CFGFast(
        normalize=True,
        force_complete_scan=large,
        resolve_indirect_jumps=False,
        **options,
    )
    functions = sorted(
        (
            function
            for function in graph.kb.functions.values()
            if not function.is_plt
            and not function.is_simprocedure
            and project.loader.main_object.contains_addr(function.addr)
            and (
                not large
                or any(
                    a <= function.addr and function.addr + function.size <= b for a, b in regions
                )
            )
            and 24 <= function.size <= 2048
        ),
        key=lambda function: function.addr,
    )
    rows = []
    failed = 0
    short = 0
    chosen = spread(functions, LARGE_LIMIT if large else LIMIT)
    for function in chosen:
        try:
            recovered = project.analyses.Decompiler(function, cfg=graph.model)
            if not recovered.codegen:
                failed += 1
                continue
            text = recovered.codegen.text
            signature = normalize(text)
            if not signature:
                short += 1
                continue
            rows.append(
                {
                    "rva": hex(function.addr - project.loader.main_object.mapped_base),
                    "signature": signature,
                    "sha256": sha256(text.encode()).hexdigest(),
                    "preview": text[:1200],
                }
            )
        except Exception:
            failed += 1
    return {
        "eligible": len(functions),
        "attempted": len(chosen),
        "scope": scope,
        "failed": failed,
        "short": short,
        "rows": rows,
    }


def compare(items):
    if any(len(data) > MAX_SIZE for name, data in items):
        return {"error": "原生反编译每份上限 8 MiB，已保留字节比较。"}
    timeout = 120 if any(len(data) > 1024 * 1024 for _, data in items) else 45
    env = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    with TemporaryDirectory() as folder:
        env.update(USER="lexflow", TEMP=folder, TMP=folder, TMPDIR=folder)
        for slot, (_, data) in zip(("left", "right"), items, strict=False):
            (Path(folder) / slot).write_bytes(data)
        try:
            process = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return json.loads(process.stdout)
        except subprocess.TimeoutExpired:
            return {"error": f"原生反编译超过 {timeout} 秒，已保留字节比较。"}
        except (ValueError, OSError, subprocess.SubprocessError):
            return {"error": "原生反编译未完成，请检查文件与独立分析依赖。"}


if __name__ == "__main__":
    tools = Path(__file__).resolve().parents[4] / ".local-tools"
    sys.path[:0] = [str(tools / "software-native-bits"), str(tools / "software-native")]
    logging.disable(logging.CRITICAL)
    import angr

    cache = {}
    sides = []
    large = any(Path(slot).stat().st_size > 1024 * 1024 for slot in ("left", "right"))
    for slot in ("left", "right"):
        data = Path(slot).read_bytes()
        digest = sha256(data).digest()
        if digest not in cache:
            cache[digest] = recover(data, angr, large)
        sides.append(cache[digest])
    counts = [Counter(row["signature"] for row in side["rows"]) for side in sides]
    pairs = [
        {"left": left["rva"], "right": right["rva"], "signature": left["signature"]}
        for left in sides[0]["rows"]
        for right in sides[1]["rows"]
        if left["signature"] == right["signature"]
        and all(count[left["signature"]] == 1 for count in counts)
    ]
    print(json.dumps({"engine": "angr " + angr.__version__, "sides": sides, "pairs": pairs}))
