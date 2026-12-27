"""GitHub parent links, restricted to the two pinned snapshot heads."""

import json
import re
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx
from fastapi import HTTPException

from ..software_github import read, repository


def history(origin):
    repo, _ = repository(origin["url"])
    head = origin["commit"]
    if not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError
    url = f"https://api.github.com/repos/{repo}/commits?sha={head}&per_page=100"
    with httpx.Client(follow_redirects=False, trust_env=False, timeout=6) as client:
        raw = read(
            client, url, 2 * 1024 * 1024, time.monotonic() + 10, "application/vnd.github+json"
        )
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError
    graph = {}
    for row in rows:
        key = row["sha"]
        parents = [p["sha"] for p in row["parents"]]
        if len(parents) > 32 or not all(re.fullmatch("[a-f0-9]{40}", s) for s in [key, *parents]):
            raise ValueError
        timestamp = datetime.fromisoformat(
            row["commit"]["committer"]["date"].replace("Z", "+00:00")
        )
        graph[key] = {"parents": parents, "date": timestamp.isoformat()}
    if head not in graph:
        raise ValueError
    return graph


def paths(graph, head):
    # Only follow edges actually present in the returned parent lists, including merges.
    queue = deque([head])
    result = {head: [head]}
    while queue:
        key = queue.popleft()
        for parent in graph.get(key, {}).get("parents", []):
            if parent not in result:
                result[parent] = result[key] + [parent]
                queue.append(parent)
    return result


def ancestry(origins):
    if not all(origins[:2]):
        return {"summary": "需要两份公开 GitHub 快照才能核对提交谱系。", "status": "local"}
    heads = [o["commit"] for o in origins[:2]]
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            graphs = list(pool.map(history, origins[:2]))
    except (
        httpx.HTTPError,
        HTTPException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        return {"status": "unavailable", "summary": "提交历史暂不可用，保留快照比较结果。"}
    left, right = [paths(g, h) for g, h in zip(graphs, heads, strict=False)]
    shared = left.keys() & right.keys()
    partial = any(set(index) - g.keys() for index, g in zip((left, right), graphs, strict=False))
    common = min(shared, key=lambda k: (len(left[k]) + len(right[k]), k), default=None)
    if not common:
        summary = "读取范围内未找到共同提交，不能排除更早的共同来源。"
    elif heads[0] == heads[1]:
        summary = "两侧指向相同提交。"
    elif common in heads:
        side = "A" if common == heads[0] else "B"
        summary = f"作品 {side} 的提交出现在另一侧的父提交链中。"
    else:
        summary = f"两侧存在可追溯的共同提交 {common[:12]}。"
    timelines = []
    for graph, lookup, head in zip(graphs, (left, right), heads, strict=False):
        chain = lookup[common] if common else [head]
        timelines.append([{"commit": k, "date": graph.get(k, {}).get("date")} for k in chain])
    return {
        "status": "partial" if partial else "complete",
        "summary": summary,
        "common": common,
        "scanned": [len(g) for g in graphs],
        "timelines": timelines,
    }
