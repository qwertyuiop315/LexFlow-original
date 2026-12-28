"""手机端的法规库：版本号、每个文件的指纹和原文。"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

DATA = Path(__file__).resolve().parents[2] / "data" / "everyday"


class PackFile(BaseModel):
    path: str
    sha256: str


class Pack(BaseModel):
    # 就是 laws.json 里的 version，手机拿它和自带的那份比新旧。
    version: str
    files: list[PackFile]


@lru_cache
def files() -> dict[str, bytes]:
    """手机会读的文件，只有这些。请求里的路径只拿来查这张表，不会拿去打开文件。"""
    names = ("laws.json", "channels.json", "cases.json")
    paths = [*(DATA / name for name in names), *sorted(DATA.glob("playbooks/*.json"))]
    return {path.relative_to(DATA).as_posix(): path.read_bytes() for path in paths}


@lru_cache
def pack() -> Pack:
    return Pack(
        version=json.loads(files()["laws.json"])["version"],
        files=[
            PackFile(path=path, sha256=hashlib.sha256(content).hexdigest())
            for path, content in files().items()
        ],
    )
