"""Cross-batch retrieval tests. Deliberately no parser or source files."""

import sqlite3

import pytest

from app.services.repository_index import search


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE files(id INTEGER PRIMARY KEY, side TEXT, batch TEXT,
           path TEXT, digest TEXT, cache_key TEXT, UNIQUE(side,batch,path))"""
    )
    search.create(conn)
    try:
        yield conn
    finally:
        conn.close()


def function(*keys, name="calculate", first=0, truncated=False):
    return {
        "name": name,
        "start": 2,
        "end": 5,
        "first": first,
        "last": first + 50,
        "fingerprints": [[key, 2, i] for i, key in enumerate(keys)],
        "truncated": truncated,
    }


def add(db, side, cache, *functions, batch="batch-1", path=None):
    if functions:
        search.index(db, cache, list(functions))
    return db.execute(
        "INSERT INTO files(side,batch,path,cache_key) VALUES(?,?,?,?)",
        (side, batch, path or cache + ".py", cache),
    ).lastrowid


def test_moved_across_batches_uses_distinct_fingerprints(db):
    key = "c4" * 16
    left = add(
        db, "A", "alpha", function(key, key, "base"), function("novel", name="empty", first=60)
    )
    add(db, "B", "noise", function("random"))
    target = add(db, "B", "beta", function("base", key, key), batch="batch-27", path="moved/f.py")
    search.prepare(db)
    a, b = search.query(db, left)
    assert a["candidates"] == [
        {"file_id": target, "function": a["function"], "shared": 2, "score": 1.0}
    ]
    assert "fingerprints" not in a["function"] and not a["partial"]
    assert not b["candidates"] and not b["partial"]
    assert search.query(db, target) == []
    assert search.query(db, 999) == []


def test_rare_feature_beats_template_and_upstream_does_not_vote(db):
    left = add(db, "A", "alpha", function("common", "specific", "upstream"))
    for i in range(12):
        add(db, "B", f"n{i}", function("common", "upstream"))
    target = add(db, "B", "rare", function("specific"))
    add(db, "U", "provided", function("upstream"))
    search.prepare(db)
    (result,) = search.query(db, left, limit=20)
    assert result["upstream"] == 1 and not result["partial"]
    first, second, *_ = result["candidates"]
    assert first["file_id"] == target
    assert first["shared"] == second["shared"] == 1
    assert first["score"] > second["score"] > 0


def test_all_known_upstream_is_fully_excluded_until_removed(db):
    left = add(db, "A", "same", function("a", "b"))
    target = add(db, "B", "same")
    upstream = add(db, "U", "same")
    search.prepare(db)
    (row,) = search.query(db, left)
    assert not row["candidates"] and row["upstream"] == 2 and not row["partial"]
    db.execute("DELETE FROM files WHERE id=?", (upstream,))
    search.prepare(db)
    (row,) = search.query(db, left)
    assert row["candidates"][0]["file_id"] == target
    db.execute("DELETE FROM files WHERE id=?", (target,))
    search.prepare(db)
    assert not search.query(db, left)[0]["candidates"]


def test_cache_aliases_reindex_delete_rebuild_and_rollback(db):
    left = add(db, "A", "before", function("one"))
    mid = add(db, "B", "shared", function("one"), path="middle.py")
    first = add(db, "B", "shared", batch="part-2", path="a.py")
    search.prepare(db)
    hits = search.query(db, left)[0]["candidates"]
    assert [r["file_id"] for r in hits] == [first, mid]
    db.commit()
    db.execute("DELETE FROM files WHERE id=?", (mid,))
    search.index(db, "shared", [function("two")])
    search.prepare(db)
    assert not search.query(db, left)[0]["candidates"]
    db.execute("DELETE FROM files WHERE id=?", (first,))
    search.remove(db, "shared")
    search.prepare(db)
    assert db.execute("SELECT count(*) FROM ri_postings").fetchone()[0] == 1
    search.create(db)
    db.rollback()
    assert search.query(db, left)[0]["candidates"] == hits


def test_top_k_stable_after_batch_reassignment_and_reverse_ingest(db):
    left = add(db, "A", "x", function("match"))

    def top(order):
        names = {}
        for i, j in enumerate(order):
            path = f"f{j:02}.c"
            names[add(db, "B", "x", batch=f"n{i}", path=path)] = path
        search.prepare(db)
        (row,) = search.query(db, left, limit=3)
        assert row["partial"] and row["issues"]
        return [(names[h["file_id"]], h["score"]) for h in row["candidates"]]

    first = top(range(20))
    db.execute("DELETE FROM files WHERE side='B'")
    assert first == top(reversed(range(20))) == [("f00.c", 1.0), ("f01.c", 1.0), ("f02.c", 1.0)]


def test_repeat_functions_are_distinct_and_truncation_surfaces(db):
    left = add(db, "A", "alpha", function("a", truncated=True), function(), function("b", first=60))
    add(
        db,
        "B",
        "beta",
        function("a", first=100),
        function("a"),
        function("b", first=60, truncated=True),
    )
    search.prepare(db)
    first, empty, last = search.query(db, left)
    assert first["partial"] and empty["partial"] and last["partial"]
    assert "截断" in first["issues"][0] and "截断" in last["issues"][0]
    assert not empty["candidates"]
    assert [h["function"]["first"] for h in first["candidates"]] == [0, 100]
    with pytest.raises(ValueError):
        search.query(db, left, limit=0)
    with pytest.raises(ValueError):
        search.query(db, left, limit=search.MAX_RETURNED + 1)


def test_extreme_template_is_not_expanded(db):
    left = add(db, "A", "alpha", function("hot", "rare"))
    target = add(db, "B", "beta", function("hot", "rare"))
    add(db, "B", "template", function("hot"))
    for i in range(search.MAX_DF):
        add(db, "B", "template", path=f"n{i}.py")
    search.prepare(db)
    (row,) = search.query(db, left)
    assert row["partial"] and row["hot"] == 1
    (hit,) = row["candidates"]
    assert hit["file_id"] == target and hit["shared"] == 1


def test_expansion_budget_and_query_plan(db, monkeypatch):
    monkeypatch.setattr(search, "MAX_EXPANSION", 2)
    left = add(db, "A", "alpha", function("common", "rare"))
    target = add(db, "B", "beta", function("rare", "common"))
    add(db, "B", "other", function("common"))
    search.prepare(db)
    (row,) = search.query(db, left)
    assert row["partial"] and "预算" in row["issues"][0]
    (hit,) = row["candidates"]
    assert hit["file_id"] == target and hit["shared"] == 1
    plan = [
        item["detail"]
        for item in db.execute("EXPLAIN QUERY PLAN " + search._CANDIDATES, (1, 100, 1, 10))
    ]
    assert any("SEARCH target" in item and "ri_inverse" in item for item in plan)
    assert any("SEARCH b" in item and "ri_paths" in item for item in plan)
