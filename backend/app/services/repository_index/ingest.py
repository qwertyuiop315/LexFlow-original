"""Bounded snapshot ingestion for the local index. Never extract to disk."""

import json
import re
import stat
import unicodedata
import zipfile
import zlib
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath

from ..software_worker import EXCLUDED, FILE_LIMIT
from .fingerprints import EXTENSIONS, require_parser

MAX_UPLOAD = 8 * 1024 * 1024
MAX_EXPANDED = 24 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_DIRECTORY = 256
MAX_PATH = 240
MAX_SAMPLES = 10


def _path(name: str) -> str:
    if not isinstance(name, str) or not name or not name.isprintable():
        raise ValueError("请使用有效的源码相对路径。")
    path = PurePosixPath(name.replace("\\", "/"))
    if (
        not path.parts
        or path.is_absolute()
        or ":" in name
        or ".." in path.parts
        or len(str(path)) > MAX_PATH
        or any(part.endswith((" ", ".")) for part in path.parts)
    ):
        raise ValueError("文件路径无效，不能包含绝对路径、盘符或上级目录。")
    return str(path)


class _Batch:
    def __init__(self):
        self.files = {}
        self.seen = set()
        self.parents = set()
        self.leaves = set()
        self.ignored = Counter()
        self.skipped = {}

    def accept(self, path, size, folder=False):
        # Reject aliases and file/directory collisions before filtering, so
        # even ignored entries cannot shadow an indexed path on Windows.
        key = unicodedata.normalize("NFC", path).casefold()
        parents = {str(p) for p in PurePosixPath(key).parents}
        if key in self.seen or parents & self.leaves or (not folder and key in self.parents):
            raise ValueError("材料中存在重复或冲突的文件路径。")
        self.seen.add(key)
        self.parents.update(parents)
        if folder:
            return False
        self.leaves.add(key)
        parts = PurePosixPath(key)
        if EXCLUDED.intersection(parts.parts[:-1]):
            reason = "directory"
        elif parts.suffix not in EXTENSIONS:
            reason = "extension"
        elif size > FILE_LIMIT:
            raise ValueError("单个源码文件不能超过 512 KiB。")
        else:
            require_parser(parts.suffix)
            return True
        self.ignored[reason] += 1
        self.skipped[path] = reason
        return False

    def finish(self, kind, digest):
        if not self.files:
            raise ValueError("材料中没有受支持的源码文件，请检查文件类型和目录。")
        return dict(sorted(self.files.items())), {
            "kind": kind,
            "sha256": digest,
            "ignored": sum(self.ignored.values()),
            "samples": sorted(self.skipped)[:MAX_SAMPLES],
            "ignored_files": dict(sorted(self.skipped.items())),
            "ignored_by_reason": dict(self.ignored),
        }


def directory(paths: list[str], files: list[bytes]) -> tuple[dict[str, bytes], dict]:
    """Paths are client-supplied labels for uploaded bytes, never local paths."""
    if len(paths) != len(files) or not 1 <= len(files) <= MAX_DIRECTORY:
        raise ValueError("每批目录上传需有 1 至 256 个文件，并逐一提供相对路径。")
    if any(not isinstance(blob, bytes) for blob in files) or sum(map(len, files)) > MAX_UPLOAD:
        raise ValueError("目录上传的文件合计不能超过 8 MiB。")
    batch = _Batch()
    manifest = []
    for name, blob in zip(paths, files, strict=True):
        path = _path(name)
        if name.endswith(("/", "\\")):
            raise ValueError("目录上传中每份内容必须对应文件。")
        if batch.accept(path, len(blob)):
            batch.files[path] = blob
        manifest.append((path, sha256(blob).hexdigest()))
    # Include ignored input hashes so that a different upload cannot replay
    # under the same identity, regardless of multipart field order.
    raw = json.dumps(sorted(manifest), separators=(",", ":")).encode()
    return batch.finish("directory", sha256(raw).hexdigest())


def _zip(data, commit=None):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_UPLOAD:
        raise ValueError("请上传不超过 8 MiB 的 ZIP 快照。")
    batch = _Batch()
    remaining = MAX_EXPANDED
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            entries = z.infolist()
            if len(entries) > MAX_ENTRIES:
                raise ValueError(f"ZIP 条目数超过 {MAX_ENTRIES}。")
            for entry in entries:
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if mode not in (0, stat.S_IFDIR, stat.S_IFREG) or entry.external_attr & 0x400:
                    raise ValueError("ZIP 中不能包含链接、设备或其他特殊文件。")
                if entry.flag_bits & 1 or entry.compress_type not in (
                    zipfile.ZIP_STORED,
                    zipfile.ZIP_DEFLATED,
                ):
                    raise ValueError("请使用未加密的标准 ZIP 存储或 Deflate 压缩。")
                if (mode == stat.S_IFDIR and not entry.is_dir()) or (
                    entry.is_dir() and entry.file_size
                ):
                    raise ValueError("ZIP 目录条目格式无效。")
                # Validate the original name, not zipfile's NUL-truncated view.
                path = _path(entry.orig_filename)
                if commit:
                    root, _, inner = path.partition("/")
                    if root.endswith("-" + commit):
                        if not inner and entry.is_dir():
                            continue
                        if inner:
                            path = inner
                remaining -= entry.file_size
                if remaining < 0:
                    raise ValueError("ZIP 解压后总量不得超过 24 MiB。")
                if not batch.accept(path, entry.file_size, entry.is_dir()):
                    continue
                with z.open(entry) as member:
                    content = member.read(FILE_LIMIT + 1)
                if len(content) != entry.file_size or len(content) > FILE_LIMIT:
                    raise ValueError("ZIP 源文件大小与目录记录不一致。")
                batch.files[path] = content
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        zlib.error,
        EOFError,
        NotImplementedError,
        RuntimeError,
        UnicodeError,
        OverflowError,
    ) as exc:
        raise ValueError("无法读取 ZIP 快照，请检查文件完整性。") from exc
    return batch.finish("github" if commit else "zip", sha256(data).hexdigest())


def archive(data: bytes) -> tuple[dict[str, bytes], dict]:
    return _zip(data)


def github(url: str) -> tuple[dict[str, bytes], dict]:
    """Resolve public GitHub input once; preserve its commit and archive digest."""
    from fastapi import HTTPException

    from .. import software_github

    if not isinstance(url, str) or len(url) > 400:
        raise ValueError("请填写公开的 GitHub 仓库或版本链接。")
    try:
        (_, data), source = software_github.fetch(software_github.repository(url))
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from exc
    if not re.fullmatch("[0-9a-f]{40}", source.get("commit", "")):
        raise ValueError("无法确认 GitHub 提交版本。")
    files, origin = _zip(data, source["commit"])
    origin.update({key: source[key] for key in ("url", "ref", "commit")})
    return files, origin
