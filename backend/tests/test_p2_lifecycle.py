"""Repository indexes follow their own case through archive, restore and purge."""

import io
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import database, models
from app.services.cases import lifecycle
from app.services.repository_index import catalog, store
from app.services.storage import LocalStorageService, StorageError


@pytest.fixture
def active(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path / "indexes"))
    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            first = models.Case(title="旧案", claimant="甲", employer="乙")
            second = models.Case(title="新案", claimant="丙", employer="丁")
            db.add_all([first, second])
            db.commit()
            yield db, first, second
    finally:
        engine.dispose()


def populated(db, case, key):
    idx = store.Repository(catalog.root(db), case.id, key * 32)
    idx.create("复核材料")
    idx.stage("A", "01", {"src/a.py": b"def price(tax):\n    return tax + 7\n"})
    assert idx.summary()["stats"]["files"] == 1
    return idx


def sidecars(idx):
    companions = []
    for suffix in ("-wal", "-shm", "-journal"):
        name = idx.path.with_name(idx.path.name + suffix)
        name.write_bytes(("sidecar-" + suffix).encode())
        companions.append(name)
    return companions


def test_namespace_is_stable_per_database(tmp_path, monkeypatch):
    monkeypatch.delenv("LEXFLOW_REPOSITORY_ROOT", raising=False)
    monkeypatch.setattr(database, "DATA_DIR", tmp_path)

    def key(name):
        engine = create_engine("sqlite:///" + str(tmp_path / name))
        try:
            with Session(engine) as db:
                scoped = catalog.root(db)
                assert not catalog.indexes(db, 1)
                assert not scoped.exists()
                return scoped
        finally:
            engine.dispose()

    assert key("one.db") == key("one.db") != key("two.db")
    assert key("one.db").parent == tmp_path.resolve() / "repository-index"


def test_memory_engine_isolation(active):
    db, first, _ = active
    populated(db, first, "1")
    other = create_engine("sqlite://")
    try:
        with Session(other) as isolated, Session(db.get_bind()) as shared:
            assert catalog.root(isolated) != catalog.root(db) == catalog.root(shared)
            assert not catalog.indexes(isolated, first.id)
            assert len(catalog.indexes(shared, first.id)) == 1
    finally:
        other.dispose()


def test_purge_only_case_owned_snapshots(active):
    db, first, second = active
    bid = first.id
    one = populated(db, first, "b")
    two = populated(db, first, "a")
    other = populated(db, second, "b")
    extras = [
        one.path.with_name(name)
        for name in (
            "note.sqlite3",
            "abc.db",
            "E" * 32 + ".sqlite3",
            "0" * 32 + ".sqlite3.bak",
            "archive.lock",
            "c" * 32 + ".sqlite3-wal",
        )
    ]
    for extra in extras:
        extra.write_text("other")
    assert [idx.id for idx in catalog.indexes(db, bid)] == ["a" * 32, "b" * 32]
    lifecycle.archive_case(db, first)
    lifecycle.restore_case(db, first)
    assert one.summary()["stats"]["files"] == 1
    lifecycle.archive_case(db, first)
    leftovers = sidecars(one)
    lifecycle.permanently_delete_case(db, first, first.title)
    assert db.get(models.Case, bid) is None
    for idx in (one, two):
        assert not idx.path.exists() and not idx.path.with_suffix(".lock").exists()
    assert all(not path.exists() for path in leftovers)
    assert set(one.path.parent.iterdir()) == set(extras)
    assert not catalog.indexes(db, bid)
    assert other.summary()["stats"]["files"] == 1


@pytest.mark.parametrize("archive", [False, True])
def test_preconditions_preserve_indexes(active, archive):
    db, first, _ = active
    idx = populated(db, first, "c")
    if archive:
        lifecycle.archive_case(db, first)
    with pytest.raises(HTTPException) as exc:
        lifecycle.permanently_delete_case(db, first, "错误标题")
    assert exc.value.status_code == (422 if archive else 409)
    assert idx.summary()["stats"]["files"] == 1


def test_busy_second_index_prevents_removal_of_first(active):
    db, first, _ = active
    a, b = populated(db, first, "a"), populated(db, first, "b")
    lifecycle.archive_case(db, first)
    with b.guard(), pytest.raises(HTTPException) as exc:
        lifecycle.permanently_delete_case(db, first, first.title)
    assert exc.value.status_code == 409
    assert a.summary()["stats"]["files"] == b.summary()["stats"]["files"] == 1
    lifecycle.permanently_delete_case(db, first, first.title)
    assert not a.path.exists() and not b.path.exists()


def test_unrelated_directory_is_not_a_sidecar(active):
    db, first, _ = active
    idx = populated(db, first, "a")
    unrelated = idx.path.with_name(idx.path.name + "-wal")
    unrelated.mkdir()
    lifecycle.archive_case(db, first)
    with pytest.raises(HTTPException) as exc:
        lifecycle.permanently_delete_case(db, first, first.title)
    assert exc.value.status_code == 503
    assert unrelated.is_dir() and idx.path.is_file()
    assert db.get(models.Case, first.id) is not None


def test_interrupted_move_reverses_every_snapshot(active, monkeypatch):
    db, first, _ = active
    a, b = populated(db, first, "a"), populated(db, first, "b")
    lifecycle.archive_case(db, first)
    before = {p: p.read_bytes() for p in (a.path, b.path, *sidecars(a))}
    rename = Path.rename

    def fail_later(self, dest):
        if self == b.path:
            raise OSError("second snapshot unavailable")
        return rename(self, dest)

    monkeypatch.setattr(Path, "rename", fail_later)
    with pytest.raises(HTTPException) as exc:
        lifecycle.permanently_delete_case(db, first, first.title)
    assert exc.value.status_code == 503
    assert db.get(models.Case, first.id) is not None
    assert all(p.read_bytes() == content for p, content in before.items())
    assert not list(a.path.parent.glob(".purge-*"))


@pytest.mark.parametrize("failure", ["leftovers", "document", "commit"])
def test_document_and_database_rollback(active, tmp_path, monkeypatch, failure):
    db, first, _ = active
    first_id = first.id
    idx = populated(db, first, "d")
    storage = LocalStorageService(tmp_path / "docs")
    filename = "cases/1/record.txt"
    storage.put(filename, io.BytesIO(b"local only"), "text/plain")
    db.add(
        models.Document(
            case_id=first.id,
            filename="record.txt",
            original_filename="record.txt",
            file_type="txt",
            mime_type="text/plain",
            storage_provider="local",
            storage_key=filename,
            raw_text="local",
        )
    )
    db.commit()
    lifecycle.archive_case(db, first)
    monkeypatch.setattr(
        lifecycle, "delete_leftover_originals", lambda *args: failure != "leftovers"
    )
    monkeypatch.setattr(lifecycle, "document_storage", lambda document: storage)

    def fail_delete(key):
        raise StorageError("storage unavailable")

    def fail_commit():
        assert not idx.path.exists() and not storage.exists(filename)
        raise RuntimeError("transaction interrupted")

    if failure == "document":
        monkeypatch.setattr(storage, "delete", fail_delete)
    if failure == "commit":
        monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError if failure == "commit" else HTTPException):
        lifecycle.permanently_delete_case(db, first, first.title)
    assert db.get(models.Case, first_id).deleted_at
    assert idx.summary()["stats"]["files"] == 1
    assert storage.exists(filename)
    assert not list(idx.path.parent.glob(".purge-*"))
