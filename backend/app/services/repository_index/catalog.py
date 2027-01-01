"""Database namespaces and reversible removal of local repository snapshots."""

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from weakref import WeakKeyDictionary

from sqlalchemy.orm import Session

from ... import database
from . import store

_MEMORY = WeakKeyDictionary()
_INDEX = re.compile(r"[a-f0-9]{32}\.sqlite3")


def root(db: Session) -> Path:
    base = os.getenv("LEXFLOW_REPOSITORY_ROOT", "").strip()
    directory = Path(base).expanduser() if base else database.DATA_DIR / "repository-index"
    engine = db.get_bind().engine
    url = engine.url
    if url.get_backend_name() == "sqlite":
        if url.database in {None, "", ":memory:"}:
            # Separate in-memory engines share a URL but not their case IDs.
            name = _MEMORY.setdefault(engine, uuid4().hex)
        else:
            name = os.path.normcase(str(Path(url.database).resolve()))
        url = url.set(database=name)
    # Redact credentials so a password change does not detach the case from its files.
    key = sha256(url.render_as_string(hide_password=True).encode()).hexdigest()
    return directory.resolve() / key


def indexes(db: Session, case_id: int) -> list[store.Repository]:
    """List exact IDs under this database and case. A read never creates a folder."""
    if type(case_id) is not int or case_id < 1:
        raise FileNotFoundError
    namespace = root(db)
    folder = namespace / str(case_id)
    if folder.resolve() != folder:
        raise OSError("索引目录指向其他位置")
    try:
        entries = sorted(folder.iterdir())
    except FileNotFoundError:
        return []
    return [
        store.Repository(namespace, case_id, path.stem)
        for path in entries
        if _INDEX.fullmatch(path.name) and not path.is_symlink() and path.is_file()
    ]


@contextmanager
def retiring(db: Session, case_id: int) -> Iterator[None]:
    """Hold all leases through commit. Rename on the same volume for rollback.

    Only exact companion names may be touched. A reader with an open Windows
    handle can also prevent moving a file; surface this before removing documents.
    """
    moved: list[tuple[Path, Path]] = []
    locks = []
    with ExitStack() as guards:
        try:
            try:
                group = indexes(db, case_id)
                for idx in group:
                    lock = idx.path.with_suffix(".lock")
                    if lock.is_symlink():
                        raise OSError("无效索引锁")
                    guards.enter_context(idx.guard())
                    locks.append(lock)
                for idx in group:
                    for suffix in ("", "-wal", "-shm", "-journal"):
                        path = idx.path.with_name(idx.path.name + suffix)
                        if path.is_symlink():
                            raise OSError("无效索引文件")
                        if suffix and not path.exists():
                            continue
                        if not path.is_file():
                            raise OSError("索引附属文件类型不符")
                        backup = path.with_name(f".purge-{uuid4().hex}-{path.name}")
                        path.rename(backup)
                        moved.append((path, backup))
            except PermissionError as exc:
                raise store.Busy("索引文件正在使用") from exc
            except (OSError, sqlite3.Error) as exc:
                raise OSError("无法移除案件索引") from exc
            yield
        except BaseException:
            # Make the main database visible last, after its SQLite sidecars.
            for path, backup in reversed(moved):
                backup.rename(path)
            raise
        else:
            for _, backup in moved:
                backup.unlink()
    # Windows holds the lease file open until idx.guard() exits.
    for lock in locks:
        lock.unlink(missing_ok=True)
