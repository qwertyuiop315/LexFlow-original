"""Resolve public GitHub sources to immutable commits without checking out code."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import httpx
from fastapi import HTTPException


def repository(value):
    match = re.fullmatch(
        r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,104})(?:/(tree|commit)/([A-Za-z0-9_./-]{1,200}))?/?",
        value.strip(),
    )
    if not match:
        raise HTTPException(422, "请填写公开 GitHub 仓库、tree 分支或 commit 提交链接。")
    owner, repo, kind, ref = match.groups()
    repo = repo.removesuffix(".git")
    ref = (ref or "HEAD").rstrip("/")
    if (
        repo in {"", ".", ".."}
        or ".." in ref
        or any(part in {"", "."} for part in ref.split("/"))
        or kind == "commit"
        and not re.fullmatch("[a-fA-F0-9]{7,40}", ref)
    ):
        raise HTTPException(422, "请检查仓库名称、分支或提交编号。")
    return f"{owner}/{repo}", ref


class Moved(Exception):
    pass


def read(client, url, limit, deadline, accept):
    with client.stream(
        "GET", url, headers={"Accept": accept, "Accept-Encoding": "identity"}
    ) as response:
        if response.status_code == 301 and accept == "application/vnd.github.sha":
            redirect = re.fullmatch(
                r"https://api\.github\.com/repositories/([0-9]{1,20})/commits/[^?]+",
                response.headers.get("location", ""),
            )
            if redirect:
                raise Moved(redirect[1])
        if response.status_code in {404, 409, 422}:
            raise HTTPException(422, "找不到公开仓库或版本，请核对地址。私有项目可上传本地 ZIP。")
        if response.status_code in {403, 429}:
            raise HTTPException(429, "GitHub 暂时限制访问，请稍后再试或上传 ZIP。")
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
        ):
            raise HTTPException(502, "GitHub 返回异常响应，请核对仓库地址或改用 ZIP。")
        data = bytearray()
        for block in response.iter_bytes(65536):
            if time.monotonic() > deadline:
                raise HTTPException(504, "GitHub 下载超时，请改用本地 ZIP。")
            if len(data) + len(block) > limit:
                raise HTTPException(413, "GitHub 快照超出大小限制，请选取相关模块上传 ZIP。")
            data.extend(block)
        return bytes(data)


def fetch(source):
    repo, ref = source
    deadline = time.monotonic() + 25
    try:
        with httpx.Client(follow_redirects=False, timeout=10, trust_env=False) as client:
            try:
                sha = read(
                    client,
                    f"https://api.github.com/repos/{repo}/commits/{quote(ref, safe='')}",
                    1024,
                    deadline,
                    "application/vnd.github.sha",
                ).strip()
            except Moved as moved:
                identifier = moved.args[0]
                base = f"https://api.github.com/repositories/{identifier}"
                try:
                    metadata = json.loads(
                        read(client, base, 128 * 1024, deadline, "application/vnd.github+json")
                    )
                    if str(metadata["id"]) != identifier:
                        raise ValueError
                    repo, _ = repository("https://github.com/" + metadata["full_name"])
                except (KeyError, TypeError, ValueError) as error:
                    raise HTTPException(502, "无法核对迁移后的仓库名。") from error
                try:
                    sha = read(
                        client,
                        f"{base}/commits/{quote(ref, safe='')}",
                        1024,
                        deadline,
                        "application/vnd.github.sha",
                    ).strip()
                except Moved as error:
                    raise HTTPException(502, "请使用迁移后的仓库地址。") from error
            if not re.fullmatch(b"[a-f0-9]{40}", sha):
                raise HTTPException(502, "无法确认 GitHub 提交版本。")
            commit = sha.decode("ascii")
            archive = read(
                client,
                f"https://codeload.github.com/{repo}/zip/{commit}",
                8 * 1024 * 1024,
                deadline,
                "application/zip",
            )
    except httpx.TimeoutException as error:
        raise HTTPException(504, "GitHub 连接超时，可上传本地 ZIP。") from error
    except httpx.HTTPError as error:
        raise HTTPException(502, "无法连接 GitHub，可上传本地 ZIP。") from error
    origin = {"url": f"https://github.com/{repo}", "ref": ref, "commit": commit}
    return (f"{repo.replace('/', '-')}-{commit[:12]}.zip", archive), origin


def resolve(inputs, upload):
    sources = []
    for index, (file, url) in enumerate(inputs):
        if file is not None and url:
            raise HTTPException(422, "每份材料只能选择上传文件或 GitHub 链接。")
        if not url and file is None:
            if index == 2:
                continue
            raise HTTPException(422, "请提供比较材料。")
        sources.append(repository(url) if url else upload(file))
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {
            key: pool.submit(fetch, key)
            for key in dict.fromkeys(item for item in sources if isinstance(item[1], str))
        }
        return [
            tasks[item].result() if isinstance(item[1], str) else (item, None) for item in sources
        ]
