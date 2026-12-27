"""Read a bounded first-parent chain from pinned public GitHub snapshots."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import time
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from ..software_github import read, repository

ERRORS = (
    httpx.HTTPError,
    HTTPException,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    RecursionError,
    OverflowError,
)


def valid_sha(value):
    if not re.fullmatch("[a-f0-9]{40}", value):
        raise ValueError("invalid revision")
    return value


def valid_path(path):
    if (
        not path
        or len(path) > 240
        or not path.isprintable()
        or "\\" in path
        or any(p in {"", ".", ".."} for p in path.split("/"))
    ):
        raise ValueError("path")
    return path


def fetch(origin, anchor):
    trace = dict(status="local", events=[], refs=[], hotspots=[], gaps=[])
    versions = []
    if not origin:
        return trace, versions
    trace["status"] = "limited"
    deadline = time.monotonic() + 15
    try:
        repo, _ = repository(origin["url"])
        sha = valid_sha(origin["commit"])
        path = valid_path(anchor["path"]) if anchor else None
        base = f"https://api.github.com/repos/{repo}"
        seen = set()
        messages = []
        changes = {}
        with httpx.Client(follow_redirects=False, trust_env=False, timeout=4) as client:

            def get(route, raw=False):
                if time.monotonic() >= deadline:
                    raise ValueError("deadline")
                return read(
                    client,
                    base + route,
                    524288 if raw else 1536 * 1024,
                    deadline,
                    "application/vnd.github.raw+json"
                    if raw
                    else "application/vnd.github+json",
                )

            for depth in range(5):
                if sha in seen:
                    raise ValueError("cycle")
                seen.add(sha)
                body = get("/commits/" + sha)
                row = json.loads(body)
                if row["sha"] != sha:
                    raise ValueError("commit mismatch")
                parents = [valid_sha(p["sha"]) for p in row["parents"]]
                if len(parents) > 32:
                    raise ValueError("parents")
                date = datetime.fromisoformat(
                    row["commit"]["committer"]["date"].replace("Z", "+00:00")
                )
                if date.tzinfo is None:
                    raise ValueError("date")
                files = row["files"]
                if not isinstance(files, list):
                    raise ValueError("files")
                if len(files) >= 300:
                    trace["gaps"].append("变更文件清单可能被截断")
                if len(parents) > 1:
                    trace["gaps"].append("合并提交只沿第一父提交回溯")
                event = dict(
                    commit=sha,
                    parents=parents,
                    date=date.astimezone(timezone.utc).isoformat(),
                    path=path,
                    changes=len(files),
                    response_sha256=sha256(body).hexdigest(),
                    state="untracked",
                )
                if not isinstance(row["commit"]["message"], str) or any(
                    not isinstance(f, dict) or not isinstance(f.get("filename"), str)
                    for f in files
                ):
                    raise ValueError("invalid metadata")
                trace["events"].append(event)
                for item in files[:300]:
                    name = item["filename"]
                    if len(name) <= 240 and name.isprintable():
                        changes[name] = changes.get(name, 0) + 1
                messages.append((sha, row["commit"]["message"][:2000]))
                if path:
                    if not depth:
                        event.update(
                            state="head",
                            **{k: anchor[k] for k in ("name", "line", "key", "sha256")},
                        )
                    else:
                        event["state"] = "unknown"
                        try:
                            blob = get(
                                "/contents/" + quote(path, safe="/") + "?ref=" + sha,
                                True,
                            )
                            versions.append((event, path, blob, anchor))
                        except ERRORS:
                            trace["gaps"].append("部分历史文件无法读取")
                    file = next((f for f in files if f["filename"] == path), None)
                    if file and file.get("status") == "renamed":
                        path = valid_path(file["previous_filename"])
                        event["previous"] = path
                    elif file and file.get("status") == "added":
                        trace["gaps"].append(
                            "在当前路径新增处停止函数追踪，可能另有旧路径"
                        )
                        path = None
                if not parents:
                    trace["status"] = "root"
                    break
                sha = parents[0]
            # Only verified issue numbers from this repository enter the ledger.
            checked = set()
            for commit, message in messages:
                for number in re.findall(r"(?<![\w/.-])#([1-9]\d{0,8})\b", message):
                    if number in checked:
                        continue
                    if len(checked) >= 3:
                        trace["gaps"].append("仅核对前三个不同的引用编号")
                        break
                    checked.add(number)
                    try:
                        raw = get("/issues/" + number)
                        item = json.loads(raw)
                        kind = "pull" if "pull_request" in item else "issues"
                        if (
                            item["number"] != int(number)
                            or item["html_url"]
                            != f"https://github.com/{repo}/{kind}/{number}"
                        ):
                            raise ValueError("reference")
                        trace["refs"].append(
                            dict(
                                commit=commit,
                                kind=kind,
                                number=int(number),
                                response_sha256=sha256(raw).hexdigest(),
                            )
                        )
                    except ERRORS:
                        trace["gaps"].append("存在未通过核对的提交引用，已排除")
    except ERRORS:
        trace["status"] = "partial" if trace["events"] else "unavailable"
        trace["gaps"].append("GitHub 请求受限、超时或返回信息不完整")
    trace["hotspots"] = (
        [
            dict(path=p, count=n)
            for p, n in sorted(changes.items(), key=lambda item: (-item[1], item[0]))[
                :5
            ]
        ]
        if trace["events"]
        else []
    )
    trace["gaps"] = list(dict.fromkeys(trace["gaps"]))
    return trace, versions
