"""Exercise the on-disk repository directly, including checkpoint and cache boundaries."""

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import StringIO
from threading import Event

import pytest

from app.services.repository_index import store

LEFT = b"""def fees(gross, fee):
    net = gross - fee
    premium = net // 13
    return (net + premium) * 7 - fee
"""
RIGHT = LEFT.replace(b"fees", b"calc").replace(b"premium", b"award")
LOGGED = RIGHT.replace(b"    return", b"    trace(net)\n    return")
INDEX_ID = "a" * 32


@pytest.fixture
def repo(tmp_path):
    index = store.Repository(tmp_path, 1, INDEX_ID)
    index.create("  first project  ")
    index.stage(
        "A", "01", {"src/left.py": LEFT}, {"kind": "directory", "ignored": 2}, existing=True
    )
    index.stage("B", "27", {"pkg/right.py": RIGHT}, {"kind": "zip", "ignored": 1}, existing=True)
    return index


def projections(index):
    return [{k: v for k, v in row.items() if k != "id"} for row in index.results()]


def test_lifecycle_and_immutable_results(repo):
    before = repo.summary()
    assert before["name"] == "first project" and before["state"] == "collecting"
    assert before["stats"]["ignored"] == 3
    with pytest.raises(store.Busy):
        repo.results()
    with pytest.raises(store.Busy):
        repo.create("overwriting")
    with pytest.raises(store.Busy):
        repo.request("paused")
    with pytest.raises(ValueError):
        repo.request("bogus")
    repo.run()
    status = repo.summary()
    s = status["stats"]
    assert status["state"] == "ready"
    assert s["processed"] == s["functions"] == s["files"] == 2
    assert s["searched"] == s["verified"] == s["queries"] == 1 and s["reused"] == 0
    (result,) = repo.results()
    (candidate,) = result["candidates"]
    assert result["left"]["batch"] == "01" and candidate["right"]["batch"] == "27"
    assert candidate["checked"] and candidate["verification"]["ranges"]
    assert candidate["right"]["digest"] == sha256(RIGHT).hexdigest()
    # A second run of a ready job neither re-ranks nor duplicates proofs.
    repo.run()
    assert repo.summary() == status and repo.results() == [result]


def test_cache_reuse_on_rename_and_last_reference_deletion(repo, monkeypatch):
    repo.run()
    with monkeypatch.context() as m:
        m.setattr(store.fingerprints, "extract", lambda *_: pytest.fail("same key reparsed"))
        m.setattr(store.fingerprints, "verify", lambda *_: pytest.fail("cached proof recomputed"))
        repo.stage("B", "27", {"moved/renamed.PY": RIGHT})
        assert repo.summary()["state"] == "collecting"
        repo.run()
        assert repo.summary()["stats"]["reused"] == 2
        assert repo.results()[0]["candidates"][0]["right"]["path"] == "moved/renamed.PY"
        repo.stage("B", "28", {"alias.py": RIGHT})
        repo.stage("B", "27", {})
        repo.run()
        assert repo.results()[0]["candidates"][0]["right"]["path"] == "alias.py"
    repo.stage("B", "28", {})
    repo.run()
    assert not repo.results()[0]["candidates"] and repo.summary()["stats"]["no_candidates"] == 1
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM proofs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM ri_functions").fetchone()[0] == 1
        assert not db.execute(
            "SELECT 1 FROM ri_postings WHERE fn NOT IN (SELECT id FROM ri_functions)"
        ).fetchone()


def test_fresh_index_equals_incremental_and_upstream_is_reversible(repo, tmp_path):
    repo.run()
    repo.stage("B", "27", {"changed.py": LOGGED})
    repo.run()
    assert repo.summary()["stats"]["reused"] == 1
    before = projections(repo)
    assert before[0]["candidates"][0]["verification"]["method"] == "ranges-v4"
    rebuilt = store.Repository(tmp_path, 1, "b" * 32)
    rebuilt.stage("B", "27", {"changed.py": LOGGED})
    rebuilt.stage("A", "01", {"src/left.py": LEFT})
    rebuilt.run()
    assert projections(rebuilt) == before
    repo.stage("U", "base", {"upstream.py": LEFT})
    repo.run()
    (query,) = repo.results()
    assert query["upstream"] and not query["candidates"]
    repo.stage("U", "base", {})
    repo.run()
    assert projections(repo) == before


@pytest.mark.parametrize("module", ["fingerprints", "search"])
def test_rule_change_invalidates_result_and_function_cache(repo, monkeypatch, module):
    repo.run()
    previous = repo.summary()
    expected = projections(repo)
    package = getattr(store, module)
    monkeypatch.setattr(package, "VERSION", package.VERSION + "-test-update")
    stale = repo.summary()
    assert stale["state"] == "collecting" and stale["error"]
    with pytest.raises(store.Busy):
        repo.results()
    repo.run()
    updated = repo.summary()
    assert updated["version"] == store.version() != previous["version"]
    assert updated["revision"] > previous["revision"] and updated["stats"]["reused"] == 0
    assert projections(repo) == expected
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM proofs").fetchone()[0] == 1


@pytest.mark.parametrize(
    "phase,method,field",
    [("indexing", "_index", "processed"), ("searching", "_search", "searched")],
)
@pytest.mark.parametrize("action", ["paused", "cancelled"])
def test_control_stops_at_commit_and_reopens_without_duplication(
    repo, tmp_path, monkeypatch, phase, method, field, action
):
    repo.stage("A", "02", {"extra.py": LEFT})
    resumed = store.Repository(tmp_path, 1, INDEX_ID)
    original = getattr(store.Repository, method)

    def intercept(db, f, stats):
        # A distinct repository connection can request control between the
        # beginning of a file and its write transaction. No wall-clock sleeps.
        if stats[field] == 0:
            assert resumed.summary()["state"] == phase
            resumed.request(action)
        original(db, f, stats)

    with monkeypatch.context() as m:
        m.setattr(store.Repository, method, staticmethod(intercept))
        repo.run()
    stopped = resumed.summary()
    assert stopped["state"] == action and stopped["phase"] == phase
    assert stopped["stats"][field] == 1 and stopped["control"] is None
    with pytest.raises(store.Busy):
        resumed.results()
    resumed.run()
    s = repo.summary()["stats"]
    assert s["processed"] == 3 and s["searched"] == s["queries"] == s["verified"] == 2
    assert {r["left"]["batch"] for r in repo.results()} == {"01", "02"}


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_operation_failure_and_abrupt_exit_roll_back_current_file(repo, monkeypatch, failure):
    original = store.Repository._search

    def fault(db, f, s):
        original(db, f, s)
        raise failure("test failure")

    with monkeypatch.context() as m:
        m.setattr(store.Repository, "_search", staticmethod(fault))
        with pytest.raises(failure):
            repo.run()
    status = repo.summary()
    assert status["state"] == ("failed" if failure is RuntimeError else "interrupted")
    assert status["phase"] == "searching" and status["stats"]["searched"] == 0
    with repo.connect() as db:
        assert not db.execute("SELECT 1 FROM results").fetchone()
        assert not db.execute("SELECT 1 FROM proofs").fetchone()
    repo.run()
    assert repo.summary()["state"] == "ready" and len(repo.results()) == 1


@pytest.mark.parametrize("limit,value", [("MAX_BATCHES", 1), ("MAX_FILES", 1), ("MAX_SOURCE", 1)])
def test_stage_failure_preserves_previous_revision_and_cache(repo, monkeypatch, limit, value):
    repo.run()
    before = repo.summary(), repo.results()
    monkeypatch.setattr(store, limit, value)
    with pytest.raises(ValueError):
        repo.stage("B", "27", {"replaced.py": LOGGED})
    assert before == (repo.summary(), repo.results())
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM proofs").fetchone()[0] == 1


@pytest.mark.parametrize("limit", ["MAX_FUNCTIONS", "MAX_MARKS"])
def test_index_limits_rollback_then_recover(repo, monkeypatch, limit):
    with monkeypatch.context() as m:
        m.setattr(store, limit, 0)
        with pytest.raises(OverflowError):
            repo.run()
    status = repo.summary()
    assert status["state"] == "failed" and status["error"] and status["stats"]["processed"] == 0
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM objects WHERE info IS NOT NULL").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM ri_postings").fetchone()[0] == 0
    repo.run()
    assert repo.summary()["stats"]["processed"] == 2 and len(repo.results()) == 1


def test_exclusive_lease_and_case_isolation(repo, tmp_path):
    duplicate = store.Repository(tmp_path, 1, INDEX_ID)
    other = store.Repository(tmp_path, 2, INDEX_ID)
    with pytest.raises(FileNotFoundError):
        other.results()
    entered, release = Event(), Event()

    def started():
        entered.set()
        assert release.wait(10)

    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(repo.run, started)
        try:
            assert entered.wait(5)
            assert duplicate.summary()["state"] == "indexing"
            with pytest.raises(store.Busy):
                duplicate.run()
            with pytest.raises(store.Busy):
                duplicate.stage("B", "27", {})
            other.stage("A", "other", {"elsewhere.py": LEFT})
            other.run()
            assert not other.results()[0]["candidates"]
            assert other.summary()["stats"]["reused"] == 0
            duplicate.request("paused")
        finally:
            release.set()
        job.result(timeout=5)
    assert repo.summary()["state"] == "paused"
    duplicate.run()
    assert duplicate.results()[0]["candidates"] and not other.results()[0]["candidates"]


def test_snapshot_keeps_consistent_view_during_restage(repo):
    repo.stage("A", "02", {"extra.py": LEFT})
    repo.run()
    expected = repo.results()
    with repo.snapshot() as db:
        first = list(repo.rows(db, limit=1))
        repo.stage("B", "27", {})
        second = list(repo.rows(db, limit=1, offset=1))
        assert first + second == expected
        with pytest.raises(store.Busy):
            repo.results()
    repo.run()
    assert all(not row["candidates"] for row in repo.results())


def test_invalid_metadata_and_unparseable_sources(repo, tmp_path):
    for case, key in [(0, INDEX_ID), (1, "../bad"), (2, "x" * 32)]:
        with pytest.raises(FileNotFoundError):
            store.Repository(tmp_path, case, key)
    for side, batch in [("X", "01"), ("A", "  "), ("B", "oops\n")]:
        with pytest.raises(ValueError):
            repo.stage(side, batch, {"file.py": LEFT})
    with pytest.raises(ValueError):
        repo.stage("A", "01", {"too-big.py": b"x" * (store.fingerprints.MAX_BYTES + 1)})
    assert repo.summary()["stats"]["files"] == 2
    repo.stage("A", "bad", {"bad.py": b"\xff"})
    repo.run()
    assert repo.summary()["stats"]["failed"] == 1
    assert repo.summary()["stats"]["limited"] == 1
    assert len(repo.results()) == 1


def test_preview_and_report_pin_original_source(repo, monkeypatch):
    repo.run()
    page = repo.page(0, 1)
    assert page["total"] == 1 and page["items"] == repo.results()
    (row,) = page["items"]
    preview = repo.preview(row["id"], 0)
    assert preview["left"].encode() == LEFT.rstrip()
    assert preview["right"].encode() == RIGHT.rstrip()
    assert preview["verification"] == row["candidates"][0]["verification"]
    assert not preview["truncated"]
    with monkeypatch.context() as m:
        m.setattr(store, "PREVIEW_BYTES", 8)
        assert repo.preview(row["id"], 0)["truncated"]
    for pos in (-1, 1):
        with pytest.raises(FileNotFoundError):
            repo.preview(row["id"], pos)
    stream = StringIO()
    repo.report(stream)
    result = json.loads(stream.getvalue())
    assert result["results"] == page["items"] and result["summary"] == repo.summary()
    assert {file["digest"] for file in result["files"]} == {
        sha256(x).hexdigest() for x in (LEFT, RIGHT)
    }
    assert "return (net" not in stream.getvalue()
    repo.stage("B", "27", {"edited.py": LOGGED})
    repo.run()
    with pytest.raises(FileNotFoundError):
        repo.preview(row["id"], 0)


def test_preview_refuses_changed_original(repo):
    repo.run()
    (row,) = repo.results()
    with repo.connect() as db, db:
        db.execute("UPDATE objects SET data=? WHERE data=?", (LOGGED, RIGHT))
    with pytest.raises(store.Busy, match="摘要"):
        repo.preview(row["id"], 0)


def test_deletion_respects_guard_and_case_boundary(repo, tmp_path):
    repo.run()
    other = store.Repository(tmp_path, 2, INDEX_ID)
    other.stage("A", "other", {"independent.py": LEFT})
    with repo.guard(), pytest.raises(store.Busy):
        repo.delete()
    assert repo.path.is_file()
    repo.delete()
    with pytest.raises(FileNotFoundError):
        repo.summary()
    with pytest.raises(FileNotFoundError):
        repo.stage("B", "27", {"right.py": RIGHT}, existing=True)
    assert not repo.path.is_file()
    assert other.summary()["stats"]["files"] == 1


def test_verification_waits_after_first_proof(repo):
    repo.stage("B", "27", {f"alias-{i}.py": RIGHT for i in range(4)})
    repo.run()
    (row,) = repo.results()
    first, *others = row["candidates"]
    assert first["checked"] and first["verification"]
    assert len(others) == 3 and all(not c["checked"] and c["verification"] is None for c in others)
    # On demand the unverified candidate can be independently rechecked.
    assert repo.preview(row["id"], 3)["verification"]


def test_filtering_before_pagination(repo, monkeypatch):
    repo.stage("A", "中文", {"薪金.py": LEFT, "copy.py": LEFT, "tiny.py": b"def f(): return 1\n"})
    monkeypatch.setattr(store.fingerprints, "verify", lambda *args: None)
    repo.run()
    assert repo.page(0, 10, status="verified")["total"] == 0
    assert repo.page(0, 10, status="empty")["total"] == 1
    filtered = repo.page(1, 1, "中文", "pending")
    assert filtered["total"] == 2 and len(filtered["items"]) == 1
    assert repo.page(2, 1, "薪金") == {"total": 1, "items": []}


def test_pinned_java_snapshot(tmp_path):
    """Optional existing real-world regression set. No network or executable input."""
    import os
    from pathlib import Path

    if not os.getenv("LEXFLOW_REALWORLD"):
        pytest.skip("set LEXFLOW_REALWORLD to the pinned checkout or flat sample directory")
    root = Path(os.environ["LEXFLOW_REALWORLD"])
    manifest = json.loads(Path(__file__).with_name("realworld_p3.json").read_text("utf8"))
    repo = store.Repository(tmp_path, 1, INDEX_ID)
    for n, (path, expected) in enumerate(sorted(manifest["files"].items()), start=1):
        name = path.split("/")[1] + ".java"
        data = (root / path if (root / path).is_file() else root / name).read_bytes()
        assert sha256(data).hexdigest() == expected
        repo.stage("A" if "layered" in name else "B", str(n), {name: data})
    repo.run()
    assert repo.summary()["stats"]["failed"] == 0
    assert len(repo.results()) == 12
    verified = repo.page(0, 12, status="verified")
    assert verified["total"] >= 10
    assert any(
        q["left"]["name"] == "getArticles"
        and any(c["verification"] and c["right"]["name"] == "getArticles" for c in q["candidates"])
        for q in verified["items"]
    )


def test_worker_finishes_while_reader_checks_lease(repo, monkeypatch):
    from contextlib import contextmanager

    with repo.connect() as db, db:
        db.execute("UPDATE job SET state='indexing'")
    lease = repo.guard

    @contextmanager
    def finishes_before_probe():
        with lease():
            with repo.connect() as db, db:
                db.execute("UPDATE job SET state='ready'")
            yield

    monkeypatch.setattr(repo, "guard", finishes_before_probe)
    assert repo.summary()["state"] == "ready"
