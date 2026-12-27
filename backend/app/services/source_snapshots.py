"""官方来源快照的指纹。

快照随仓库分发，Git 在不同系统上可能改写换行（CRLF 与 LF），原始字节的
SHA-256 因此不能跨机器复核。这里统一按 LF 换行计算；下载当时的原始指纹
保留在 ``manifest.json`` 的 ``retrieved_sha256`` 中，便于与官网重新比对。
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def snapshot_digest(payload: bytes) -> str:
    return hashlib.sha256(payload.replace(b"\r\n", b"\n")).hexdigest()


def snapshot_is_intact(path: Path, expected_sha256: str) -> bool:
    return path.is_file() and snapshot_digest(path.read_bytes()) == expected_sha256
