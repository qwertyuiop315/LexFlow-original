"""Exercise backups only in a disposable, migrated workspace."""

import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.services.repository_index import catalog, store
from app.services.storage import build_object_key

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import workspace_backup as local

sys.path.pop(0)

ORIGINALS = {"A": b"# work-A-test-sentinel\n" * 210, "B": b"# work-B-test-sentinel\n" * 210}
INDEX_ID = "b" * 32
MATERIAL = "示例材料".encode()
DIGEST = sha256(MATERIAL).hexdigest()
KEY = build_object_key(7, 13, DIGEST, "材料.txt")


def main(root):
    return root / ".local-vision/lexflow.db"


def index_dir(root):
    return root / "backend/data/repository-index" / local.namespace(main(root))


def index(root):
    return index_dir(root) / "7" / (INDEX_ID + ".sqlite3")


def attachment(root):
    return root / ".local-vision/uploads" / KEY


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.delenv("LEXFLOW_REPOSITORY_ROOT", raising=False)
    root = tmp_path / "原工作台"
    monkeypatch.setattr(catalog.database, "DATA_DIR", root / "backend/data")
    attachment(root).parent.mkdir(parents=True)
    attachment(root).write_bytes(MATERIAL)
    shutil.copyfile(os.environ["LEXFLOW_TEST_DB_TEMPLATE"], main(root))
    match = {
        "case_id": 7,
        "index_id": INDEX_ID,
        "retained": True,
        "left": {"digest": sha256(ORIGINALS["A"]).hexdigest()},
        "right": {"digest": sha256(ORIGINALS["B"]).hexdigest()},
    }
    db = create_engine("sqlite:///" + main(root).as_posix())
    with Session(db) as session:
        session.add(models.Case(id=7, title="演练", claimant="甲", employer="乙"))
        session.flush()
        session.add(
            models.Document(
                id=13,
                case_id=7,
                filename="材料.txt",
                file_type="txt",
                checksum=DIGEST,
                file_size=len(MATERIAL),
                storage_provider="local",
                storage_key=KEY,
            )
        )
        session.add(
            models.CounselDraft(
                id=2, case_id=7, title="核对", snapshot="{}", sha256=sha256(b"{}").hexdigest()
            )
        )
        session.add(
            models.EvidenceArtifact(
                id=3,
                case_id=7,
                artifact_type="comparison",
                source_type="case_material",
                payload=json.dumps({"repository_match": match}),
                engine="repository-match-v1",
                derived_sha256=local.content_hash(match),
                source_sha256=match["left"]["digest"],
            )
        )
        session.flush()
        for side, data in ORIGINALS.items():
            session.add(
                models.RepositoryMatchSource(
                    artifact_id=3, side=side, data=data, digest=sha256(data).hexdigest()
                )
            )
        session.commit()
        live = store.Repository(catalog.root(session), 7, INDEX_ID)
        assert live.path == index(root)
        live.create("跨批")
        for side, data in ORIGINALS.items():
            live.stage(side, "第一批", {"file.py": data})
    db.dispose()
    return root


def test_opt_in_move_and_rebind(source, tmp_path, monkeypatch):
    package, target = tmp_path / "有原件", tmp_path / "异地 目录"
    before = local.check(source)
    assert before["source_pairs"] == 1 and not before["missing"]
    local.backup(source, package, True)
    with pytest.raises(ValueError, match="rebind"):
        local.restore(target, package)
    assert not target.exists()
    local.restore(target, package, rebind=True)
    assert attachment(target).read_bytes() == MATERIAL
    monkeypatch.setattr(catalog.database, "DATA_DIR", target / "backend/data")
    db = create_engine("sqlite:///" + main(target).as_posix())
    with Session(db) as session:
        assert session.get(models.CounselDraft, 2).title == "核对"
        assert session.get(models.RepositoryMatchSource, (3, "B")).data == ORIGINALS["B"]
        migrated = catalog.indexes(session, 7)
        assert len(migrated) == 1 and migrated[0].path == index(target) != index(source)
        with migrated[0].connect() as con:
            assert con.execute("SELECT count(*) FROM files").fetchone()[0] == 2
    db.dispose()
    assert local.check(target)["indexes"][0]["source_files"] == 2
    assert local.check(source) == before


def test_default_physically_removes_originals_preserves_case_and_drafts(source, tmp_path):
    destination = tmp_path / "新目录"
    package = tmp_path / "无索引"
    local.command(["backup", "--workspace", str(source), "--to", str(package)])
    local.command(["restore", "--workspace", str(destination), "--from", str(package)])
    assert local.check(destination)["needs_originals"] == [{"case_id": 7, "artifact_id": 3}]
    assert not index_dir(destination).exists()
    with closing(sqlite3.connect(main(destination))) as db:
        assert db.execute("SELECT count(*) FROM repository_match_sources").fetchone() == (0,)
        assert db.execute("SELECT case_id FROM counsel_drafts").fetchone() == (7,)
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    assert not (package / "indexes").exists()
    for path in local.walk(package):
        assert all(data[:20] not in path.read_bytes() for data in ORIGINALS.values())
    assert local.check(source)["source_pairs"] == 1


def test_wal_of_main_and_index_is_captured(source, tmp_path):
    package = tmp_path / "backup"
    with (
        closing(sqlite3.connect(main(source))) as db,
        closing(sqlite3.connect(index(source))) as idx,
    ):
        for conn, sql in (
            (db, "UPDATE cases SET title='在日志中'"),
            (idx, "UPDATE job SET name='已更名'"),
        ):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute(sql)
            conn.commit()
        local.backup(source, package, True)
    with local.database(package / "data/lexflow.db") as restored:
        assert restored.execute("SELECT title FROM cases").fetchone() == ("在日志中",)
    with local.database(package / "indexes/7" / index(source).name) as restored:
        assert restored.execute("SELECT name FROM job").fetchone() == ("已更名",)
    local.verify(package)


def test_old_namespace_requires_manual_choice(source, tmp_path):
    moved = tmp_path / "移动"
    old = index_dir(source).name
    source.rename(moved)
    package = tmp_path / "关联"
    assert local.check(moved)["other_namespaces"] == [old]
    with pytest.raises(ValueError, match="source-namespace"):
        local.backup(moved, package, True)
    with pytest.raises(ValueError, match="64"):
        local.check(moved, selected="../")
    local.backup(moved, package, True, selected=old)
    assert local.verify(package)["inventory"]["indexes"][0]["case_id"] == 7


@pytest.mark.parametrize(
    "fault", ["missing", "checksum", "blob", "wrong_case", "index_data", "app_running"]
)
def test_bad_inputs_do_not_publish(source, tmp_path, fault):
    if fault == "missing":
        attachment(source).unlink()
        assert "案件 7 材料 13" in local.check(source)["missing"][0]
    elif fault == "checksum":
        attachment(source).write_bytes(b"changed")
    elif fault == "blob":
        with closing(sqlite3.connect(main(source))) as db, db:
            db.execute("UPDATE repository_match_sources SET digest=?", ("0" * 64,))
    elif fault == "wrong_case":
        index(source).parent.rename(index_dir(source) / "9")
    elif fault == "index_data":
        with closing(sqlite3.connect(index(source))) as db, db:
            db.execute("UPDATE objects SET data=?", (b"mismatch",))
    elif fault == "app_running":
        (main(source).parent / "processes.json").write_text("[]")
    out = tmp_path / "never"
    with pytest.raises(ValueError):
        local.backup(source, out, True)
    assert not out.exists()


@pytest.mark.parametrize("fault", ["extra", "case", "main", "index", "file"])
def test_check_entire_manifest_before_restore(source, tmp_path, fault):
    package, target = tmp_path / "pack", tmp_path / "dest"
    local.backup(source, package, True)
    if fault == "case":
        info = package / "manifest.json"
        data = json.loads(info.read_text("utf-8"))
        data["inventory"]["indexes"][0]["case_id"] = 9
        info.write_text(json.dumps(data), encoding="utf-8")
    elif fault == "extra":
        (package / "data/uploads/other.txt").write_bytes(b"extra")
    elif fault == "main":
        with closing(sqlite3.connect(package / "data/lexflow.db")) as db, db:
            db.execute("UPDATE cases SET title='改动'")
    elif fault == "index":
        (package / "indexes/7" / index(source).name).unlink()
    else:
        (package / "data/uploads" / KEY).unlink()
    with pytest.raises(ValueError):
        local.restore(target, package, rebind=True)
    assert not target.exists()


def test_no_overwrite_or_nested_backup(source, tmp_path):
    package = tmp_path / "保存"
    local.backup(source, package)
    with pytest.raises(ValueError, match="已有|已存在"):
        local.backup(source, package)
    with pytest.raises(ValueError, match="已有|已存在"):
        local.restore(source, package)
    with pytest.raises(ValueError, match="分开"):
        local.backup(source, main(source).parent / "uploads/副本")
    assert attachment(source).read_bytes() == MATERIAL


def test_forensic_attachment_and_custom_index_root(source, tmp_path):
    location = tmp_path / "单独索引"
    location.mkdir()
    index_dir(source).rename(location / index_dir(source).name)
    folder = main(source).parent / "uploads/forensics/test-run"
    folder.mkdir(parents=True)
    record = {"id": "test-run", "source_sha256": DIGEST}
    digest = sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    (folder / "result.json").write_text(json.dumps({"result": record, "result_sha256": digest}))
    assert "test-run" in local.check(source, location)["missing"][0]
    (folder / "original.media").write_bytes(MATERIAL)
    result = local.backup(source, tmp_path / "新备份", True, index_root=location)
    assert len(result["uploads"]) == 3 and len(result["indexes"]) == 1


def test_reject_wrong_existing_case_with_same_index_id(source, tmp_path):
    db = create_engine("sqlite:///" + main(source).as_posix())
    with Session(db) as session:
        session.add(models.Case(id=8, title="另案", claimant="甲", employer="丙"))
        session.commit()
    db.dispose()
    index(source).parent.rename(index_dir(source) / "8")
    with pytest.raises(ValueError, match="编号"):
        local.backup(source, tmp_path / "bad", True)


def test_incomplete_check_exports_inventory_without_overwriting(source, tmp_path):
    path = tmp_path / "缺失详情.json"
    attachment(source).unlink()
    check = ["check", "--workspace", str(source), "--report", str(path)]
    with pytest.raises(ValueError, match="材料检查"):
        local.command(check)
    inventory = json.loads(path.read_text("utf-8"))
    assert inventory["cases"] == [7] and KEY in inventory["missing"][0]
    with pytest.raises(ValueError, match="已存在"):
        local.command(check)


HISTORY_BYTES = (
    b"# first history-only marker\n" * 240,
    b"# second history-only marker\n" * 170,
    b"# last history-only marker\n" * 100,
)
HISTORY_FILES = {sha256(blob).hexdigest(): blob for blob in HISTORY_BYTES}


@pytest.fixture
def history(source):
    refs = [{"path": f"file{i}.py", "digest": value} for i, value in enumerate(HISTORY_FILES)]
    history = {
        "case_id": 7,
        "index_id": INDEX_ID,
        "revision": 2,
        "retained": True,
        "anchor": refs[0],
        "hits": [*refs[1:], {**refs[1], "path": "other.py"}],
        "sources": refs,
    }
    db = create_engine("sqlite:///" + main(source).as_posix())
    with Session(db) as session:
        session.add(
            models.EvidenceArtifact(
                id=4,
                case_id=7,
                engine="repository-history-v1",
                source_type="case_material",
                artifact_type="comparison",
                storage_policy="local_case_store",
                payload=json.dumps({"repository_history": history}),
                source_sha256=refs[0]["digest"],
                derived_sha256=local.content_hash(history),
            )
        )
        session.flush()
        session.add_all(
            [
                models.RepositoryHistorySource(artifact_id=4, digest=key, data=data)
                for key, data in HISTORY_FILES.items()
            ]
        )
        session.commit()
    db.dispose()
    return source


@pytest.mark.parametrize("include", [False, True])
def test_history_backup_removes_or_verifies_each_distinct_original(history, tmp_path, include):
    package, target = tmp_path / "pack", tmp_path / "new"
    before = local.check(history)
    assert before["history_sources"] == 3 and not before["missing"]
    report = local.backup(history, package, include)
    assert report == local.verify(package)["inventory"]
    assert report["history_sources"] == (3 if include else 0)
    assert local.restore(target, package, rebind=include) == report
    with closing(sqlite3.connect(main(target))) as db:
        restored = dict(db.execute("SELECT digest,data FROM repository_history_sources"))
        assert restored == (HISTORY_FILES if include else {})
        assert db.execute("SELECT count(*) FROM evidence_artifacts WHERE id=4").fetchone() == (1,)
    if not include:
        assert {"case_id": 7, "artifact_id": 4, "history_files": 3} in report["needs_originals"]
        for file in local.walk(package):
            assert all(blob[:24] not in file.read_bytes() for blob in HISTORY_BYTES)
    assert local.check(history) == before


def test_history_all_missing_is_disclosed_on_opt_in_backup(history, tmp_path, capsys):
    with closing(sqlite3.connect(main(history))) as db, db:
        db.execute("DELETE FROM repository_history_sources")
    package = tmp_path / "pending"
    report = local.backup(history, package, True)
    assert report["needs_originals"] == [{"case_id": 7, "artifact_id": 4, "history_files": 3}]
    local.command(["verify", "--from", str(package)])
    output = capsys.readouterr().out
    assert "缺少 3 份原件" in output and "仍有待补交原件" in output


@pytest.mark.parametrize(
    "fault",
    [
        "corrupt",
        "partial",
        "extra",
        "misbound",
        "deleted",
        "case",
        "index",
        "anchor",
        "policy",
        "sha",
        "hits",
        "not_retained",
    ],
)
def test_history_backup_rejects_inconsistent_originals(history, tmp_path, fault):
    with closing(sqlite3.connect(main(history))) as db, db:
        if fault == "corrupt":
            db.execute("UPDATE repository_history_sources SET data=?", (b"edit",))
        elif fault == "partial":
            db.execute(
                "DELETE FROM repository_history_sources WHERE digest=?",
                (next(iter(HISTORY_FILES)),),
            )
        elif fault == "extra":
            db.execute("INSERT INTO repository_history_sources VALUES(4,?,?)", (DIGEST, MATERIAL))
        elif fault == "misbound":
            db.execute("UPDATE repository_history_sources SET artifact_id=3")
        elif fault == "deleted":
            db.execute("UPDATE evidence_artifacts SET deleted_at=CURRENT_TIMESTAMP WHERE id=4")
        elif fault == "policy":
            db.execute(
                "UPDATE evidence_artifacts SET storage_policy='external_reference' WHERE id=4"
            )
        elif fault == "anchor":
            db.execute("UPDATE evidence_artifacts SET source_sha256=? WHERE id=4", (DIGEST,))
        elif fault == "sha":
            db.execute("UPDATE evidence_artifacts SET derived_sha256=? WHERE id=4", (DIGEST,))
        else:
            doc = json.loads(
                db.execute("SELECT payload FROM evidence_artifacts WHERE id=4").fetchone()[0]
            )
            h = doc["repository_history"]
            if fault == "index":
                h["index_id"] = "not-an-index"
            elif fault == "case":
                h["case_id"] = 8
            elif fault == "hits":
                h["hits"][0]["digest"] = DIGEST
            elif fault == "not_retained":
                h["retained"] = False
                db.execute(
                    "UPDATE evidence_artifacts SET storage_policy='external_reference' WHERE id=4"
                )
            db.execute(
                "UPDATE evidence_artifacts SET payload=?,derived_sha256=? WHERE id=4",
                (json.dumps(doc), local.content_hash(h)),
            )
    destination = tmp_path / "reject"
    with pytest.raises(ValueError, match="演变"):
        local.backup(history, destination, True)
    assert not destination.exists()


def test_old_workspace_manifest_still_verifies_without_upgrading(source, tmp_path):
    with closing(sqlite3.connect(main(source))) as db, db:
        db.execute("DROP TABLE repository_history_sources")
        db.execute("UPDATE alembic_version SET version_num='0021_issue_research'")
    package = tmp_path / "p4"
    report = local.backup(source, package, True)
    assert "history_sources" not in report and report["source_pairs"] == 1
    assert local.verify(package)["inventory"] == report


def test_new_revision_still_requires_history_table(source, tmp_path):
    with closing(sqlite3.connect(main(source))) as db, db:
        db.execute("DROP TABLE repository_history_sources")
    assert "主库缺少演变原件表" in local.check(source)["missing"]
    with pytest.raises(ValueError, match="演变原件表"):
        local.backup(source, tmp_path / "损坏", True)


@pytest.mark.parametrize("include_sources", [False, True])
def test_counsel_snapshots_release_digest_and_event_chain_survive_backup(
    source, tmp_path, include_sources
):
    package, destination = tmp_path / "备份", tmp_path / "恢复"
    engine = create_engine("sqlite:///" + main(source).as_posix())

    def fields(phase):
        text = json.dumps({"phase": phase}, ensure_ascii=False)
        return {"case_id": 7, "snapshot": text, "sha256": sha256(text.encode()).hexdigest()}

    try:
        with Session(engine) as db:
            db.add(models.CounselHold(id=8, title="待核", **fields("暂存")))
            db.add(
                models.CounselRelease(id=9, title="定稿", docx_sha256="e" * 64, **fields("生成"))
            )
            db.flush()
            for key, previous in ((10, 0), (11, 10)):
                db.add(
                    models.CounselReleaseEvent(
                        id=key, release_id=9, previous_id=previous, **fields(f"登记 {key}")
                    )
                )
            db.commit()
    finally:
        engine.dispose()

    def records(root):
        with closing(sqlite3.connect(main(root))) as db:
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            return [
                db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                for table in ("counsel_holds", "counsel_releases", "counsel_release_events")
            ]

    original = records(source)
    assert list(map(len, original)) == [1, 1, 2]
    local.backup(source, package, include_sources)
    local.restore(destination, package, rebind=include_sources)
    assert records(destination) == records(source) == original
