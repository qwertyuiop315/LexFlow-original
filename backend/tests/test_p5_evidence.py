"""S28 exercises use an isolated database and a real saved evolution report."""

import json
import random
from datetime import timedelta
from hashlib import sha256

import pytest
from test_p4_evolution import HEAD, MOVED, prepare, upload
from test_software_comparison import client_db as client_db

from app import models
from app.api import repository_histories, repository_index
from app.services.repository_index import catalog, store
from app.services.repository_index import history_evidence as he

ROOT = "/software-comparisons/cases/1"


def make_history(client_db, monkeypatch, tmp_path, targets=None):
    client, db = client_db
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path))
    client.app.include_router(repository_index.router)
    client.app.include_router(repository_histories.router)
    index = client.post(ROOT + "/indexes", json={"name": "本地演练", "consent": True}).json()
    url = ROOT + "/indexes/" + index["id"]
    task = (client, db, url)
    upload(task, "initial", {"private/fees.py": HEAD})
    for batch, files, side in targets or [("release", {"secret/invoice.py": MOVED}, "A")]:
        upload(task, batch, files, side)
    base, v, plan = prepare(task)
    for node in plan["nodes"]:
        if node["id"] != v["initial"]:
            node["parents"] = [v["initial"]]
            node["reference"] = "内部交付单 001"
    traced = client.post(base + "/trace", json=plan)
    assert traced.status_code == 200, traced.text
    data = traced.json()
    sha = data["sha"]
    assert client.post(base + "/save/" + sha, json=plan).is_success
    pairs = [
        {"version": n["id"], "position": pos}
        for n in data["report"]["versions"]
        if n["id"] != v["initial"] and n["side"] != "U"
        for pos in range(len(n["hits"]))
    ]
    return (
        client,
        db,
        ROOT + "/histories",
        {"index_id": index["id"], "sha": sha, "selected": pairs, "retained": True},
    )


@pytest.fixture
def history_case(client_db, monkeypatch, tmp_path):
    return make_history(client_db, monkeypatch, tmp_path)


def decision(row, **overrides):
    return {
        "sha256": row["card"]["sha256"],
        "previous": row["reviews"][-1]["id"] if row["reviews"] else 0,
        "reviewer": "复核人甲",
        "note": "内部意见，需要核对独立来源",
        "reason": "expression",
        "decision": "confirmed",
        "checked": list(range(len(row["report"]["hits"]))),
        **overrides,
    }


def add(task):
    c, _, base, body = task
    result = c.post(base, json=body)
    assert result.status_code == 200, result.text
    item = result.json()
    return item, base + "/" + str(item["id"])


def test_approval_and_public_projection(history_case):
    c, db, base, body = history_case
    row, url = add(history_case)
    assert row["status"] == "pending_review" and row["can_check"] and not row["missing"]
    assert row["card"]["cards"][0]["observation"] == "已复核版本 2 份，已定位对应区间 1 段。"
    assert c.get(url + "/public").status_code == 409
    assert c.post(base, json=body).json()["id"] == row["id"]
    assert len(c.get(base).json()["items"]) == 1
    check = c.get(url + "/originals/0")
    assert check.status_code == 200, check.text
    assert check.json()["left"] == HEAD.decode().strip()
    assert check.json()["right"] == MOVED.decode().strip()
    assert check.headers["cache-control"] == "no-store"
    assert c.get(url + "/originals/1").status_code == 404
    assert c.post(url + "/reviews", json=decision(row, checked=[])).status_code == 422
    assert c.post(url + "/reviews", json=decision(row, checked=[0, 0])).status_code == 422
    assert c.post(url + "/reviews", json=decision(row, sha256="e" * 64)).status_code == 409
    response = c.post(url + "/reviews", json=decision(row))
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved["status"] == "confirmed" and len(approved["reviews"]) == 1
    assert c.post(url + "/reviews", json=decision(row)).status_code == 409
    release = c.get(url + "/public")
    assert release.status_code == 200, release.text
    assert (
        release.json()["statement"]["positions"][0]["ranges"] == row["report"]["hits"][0]["ranges"]
    )
    for secret in (
        "private",
        "invoice",
        "secret",
        "dispatch",
        "交付单",
        "复核人甲",
        "内部意见",
        "artifact_id",
        "case_id",
        row["digest"],
        body["sha"],
    ):
        assert secret not in release.text
    assert "内部意见" in c.get(url + "/report").text
    assert c.post(url + "/reviews", json=decision(approved, decision="rejected")).status_code == 200
    assert c.get(url + "/public").status_code == 409
    assert len(c.get(url + "/report").json()["reviews"]) == 2


@pytest.mark.parametrize("complete", [True, False])
def test_sweep_matches_naive_partition(complete):
    rng = random.Random(28)
    for _ in range(200):
        size = rng.randrange(5, 500)

        def group(size=size):
            return [sorted(rng.sample(range(size + 1), 2)) for _ in range(rng.randrange(8))]

        sets = [group() for _ in range(rng.randrange(1, 13))]
        up = group()

        def indices(spans):
            return {i for left, right in spans for i in range(left, right)}

        out = he.partition(size, [{"anchor_tokens": g} for g in sets], up, complete)
        marked = list(map(indices, sets))
        group_union = set.union(*marked)
        assert out["covered_tokens"] == len(group_union)
        assert out["unresolved"] == size - len(group_union)
        assert out["repeated_tokens"] == sum(sum(i in m for m in marked) > 1 for i in group_union)
        assert out["shared_upstream"] == len(group_union & indices(up))
        assert out["unique_without_upstream"] == (
            len(group_union - indices(up)) if complete else None
        )
        pos = 0
        for segment in out["segments"]:
            assert segment["start"] == pos < segment["end"]
            assert segment["hits"] == [k for k, g in enumerate(marked) if pos in g]
            assert segment["upstream"] == (pos in indices(up))
            pos = segment["end"]
        assert pos == size


@pytest.mark.parametrize("spans", [[[0, 0]], [[0, 21]], [[-1, 5]], [[8, 3]]])
def test_invalid_positions_rejected(spans):
    with pytest.raises(store.Busy):
        he.partition(20, [], spans, True)


def test_repeated_and_shared_upstream(client_db, monkeypatch, tmp_path):
    task = make_history(
        client_db,
        monkeypatch,
        tmp_path,
        [
            ("delivery", {"x.py": MOVED, "y.py": MOVED}, "A"),
            ("mirror", {"more.py": HEAD}, "B"),
            ("vendor", {"prior.py": HEAD}, "U"),
        ],
    )
    c, db, base, body = task
    row, url = add(task)
    r = row["report"]
    assert len(r["sources"]) == 2 and len(r["hits"]) == 3
    assert db.query(models.RepositoryHistorySource).count() == 2
    info = r["analysis"]
    assert r["upstream_complete"] and r["upstream"]
    assert (
        info["covered_tokens"]
        == info["total_tokens"]
        == info["shared_upstream"]
        == info["repeated_tokens"]
    )
    assert info["unique_without_upstream"] == info["unresolved"] == 0
    assert len(info["segments"]) == 1
    assert len(he.locations_for({"repository_history": r})["S28"]) == 6
    assert row["card"]["cards"][0]["observation"] == "已复核版本 3 份，已定位对应区间 3 段。"
    rev = c.post(base, json={**body, "selected": body["selected"][::-1]})
    assert rev.json()["id"] == row["id"]
    assert c.post(url + "/reviews", json=decision(row, checked=[1, 2])).status_code == 422
    assert c.post(url + "/reviews", json=decision(row, checked=[2, 0, 1])).status_code == 200
    assert c.get(url + "/public").json()["statement"]["coverage"]["also_in_upstream"] > 0


def test_missing_upstream_is_not_zero(history_case):
    row, _ = add(history_case)
    r = row["report"]
    assert not r["upstream"] and not r["upstream_complete"]
    assert r["analysis"]["unique_without_upstream"] is None


def test_partial_upstream_is_not_complete(client_db, monkeypatch, tmp_path):
    task = make_history(
        client_db,
        monkeypatch,
        tmp_path,
        [
            ("copy", {"item.py": HEAD}, "B"),
            ("vendor", {"v.py": MOVED, "unreadable.py": b"\x00"}, "U"),
        ],
    )
    row, _ = add(task)
    report = row["report"]
    assert report["gap"] and report["upstream"] and not report["upstream_complete"]
    assert report["analysis"]["unique_without_upstream"] is None
    assert report["analysis"]["shared_upstream"] > 0
    assert len(report["sources"]) == 1
    assert task[1].query(models.RepositoryHistorySource).count() == 1


def test_scope_and_archiving_require_saved_proof(history_case):
    c, db, base, body = history_case
    idx = store.Repository(catalog.root(db), 1, body["index_id"])
    report = c.get(
        ROOT + "/indexes/" + body["index_id"] + "/evolution/saved/" + body["sha"]
    ).json()["report"]
    for change in (
        {"retained": 1},
        {"sha": "bad"},
        {"case_id": 555},
        {"selected": []},
        {"selected": body["selected"] * 2},
        {"selected": body["selected"] * 13},
        {"selected": [{"version": report["anchor"]["version"], "position": 0}]},
        {"selected": [{"version": "0" * 24, "position": 0}]},
        {"selected": [{**body["selected"][0], "position": 90}]},
        {"selected": [{**body["selected"][0], "path": "anything"}]},
    ):
        assert c.post(base, json={**body, **change}).status_code == 422
    assert c.post(base, json={**body, "sha": "f" * 64}).status_code == 404
    assert c.post(base.replace("cases/1", "cases/808"), json=body).status_code == 404
    assert c.get(base).json()["items"] == []
    with idx.connect() as conn, conn:
        conn.execute("UPDATE objects SET data=? WHERE data=?", (b"unexpected", HEAD))
    assert c.post(base, json=body).status_code == 409


def files(*raws):
    return [("files", ("ignored.py", raw)) for raw in raws]


@pytest.mark.parametrize("retained", [True, False])
def test_deleted_index_and_recheck(history_case, retained):
    c, db, _, body = history_case
    body["retained"] = retained
    row, url = add(history_case)
    assert c.post(url + "/reviews", json=decision(row)).is_success
    assert c.delete(ROOT + "/indexes/" + body["index_id"]).is_success
    assert c.get(url + "/report").json()["can_check"] == retained
    assert c.get(url + "/public").status_code == (200 if retained else 409)
    assert c.get(url + "/originals/0").status_code == (200 if retained else 409)
    assert c.post(url + "/recheck", files=files(HEAD)).status_code == 422
    assert c.post(url + "/recheck", files=files(HEAD, b"changed")).status_code == 409
    assert c.post(url + "/recheck", files=files(HEAD, HEAD)).status_code == 409
    assert c.post(url + "/recheck", files=files(MOVED, HEAD)).json() == {
        "verified": True,
        "restored": False,
    }
    assert c.post(
        url + "/recheck", files=files(HEAD, MOVED), data={"restore": "true"}
    ).status_code == (200 if retained else 409)
    assert db.query(models.RepositoryHistorySource).count() == (2 if retained else 0)


def test_missing_retained_source_requires_explicit_restore(history_case):
    c, db, _, _ = history_case
    row, url = add(history_case)
    assert c.post(url + "/reviews", json=decision(row)).is_success
    db.query(models.RepositoryHistorySource).filter_by(digest=sha256(HEAD).hexdigest()).delete()
    db.commit()
    assert c.get(url + "/report").json()["missing"]
    assert c.get(url + "/public").status_code == 409
    assert c.post(url + "/recheck", files=files(HEAD, MOVED)).is_success
    assert c.get(url + "/public").status_code == 409
    assert c.post(url + "/recheck", files=files(HEAD, MOVED), data={"restore": "true"}).json()[
        "restored"
    ]
    assert c.get(url + "/public").status_code == 200
    assert c.delete("/evidence-artifacts/" + str(row["id"])).is_success
    assert not db.query(models.RepositoryHistorySource).count()
    assert c.get(url + "/report").status_code == 404


@pytest.mark.parametrize("mode", ["remove", "stage"])
def test_replacement_is_stale_even_after_removing_index(history_case, mode):
    c, db, base, body = history_case
    row, url = add(history_case)
    approved = c.post(url + "/reviews", json=decision(row)).json()
    idx = ROOT + "/indexes/" + body["index_id"]
    if mode == "remove":
        assert c.post(idx + "/remove", json={"batch": "release", "side": "A"}).is_success
    else:
        upload((c, db, idx), "release", {"secret/invoice.py": HEAD}, "A")
    assert c.get(url + "/report").json()["status"] == "superseded"
    assert c.delete(idx).is_success
    assert c.get(url + "/public").status_code == 409
    assert c.post(url + "/reviews", json=decision(approved)).status_code == 409
    assert c.post(url + "/reviews", json=decision(approved, decision="rejected")).status_code == 200
    assert c.get(url + "/report").json()["status"] == "superseded"
    assert c.get(base).json()["items"][0]["warning"]


def test_review_integrity_and_generic_routes(history_case):
    c, db, base, _ = history_case
    row, url = add(history_case)
    artifact = "/evidence-artifacts/" + str(row["id"])
    assert (
        c.post(
            artifact + "/reviews",
            json={"reviewer": "lawyer", "decision": "confirmed", "note": "ok"},
        ).status_code
        == 409
    )
    assert (
        c.post(
            artifact + "/links",
            json={"target_type": "fact", "target_id": "1", "relation": "supports"},
        ).status_code
        == 409
    )
    for change in ({"engine": he.ENGINE}, {"payload": {"repository_history": row["report"]}}):
        result = c.post(
            "/cases/1/evidence-artifacts",
            json={"artifact_type": "comparison", "title": "test", **change},
        )
        assert result.status_code == 422 and "演变" in result.text
    assert c.post(url + "/reviews", json=decision(row)).is_success
    db.query(models.EvidenceReview).update({"note": "changed"})
    db.commit()
    assert c.get(url + "/public").status_code == 409
    assert c.get(base).json()["invalid"] == [row["id"]]


def test_review_timestamp_bound_to_decision(history_case):
    c, db, base, _ = history_case
    row, url = add(history_case)
    assert c.post(url + "/reviews", json=decision(row)).is_success
    review = db.query(models.EvidenceReview).one()
    review.reviewed_at += timedelta(microseconds=1)
    db.commit()
    assert c.get(url + "/public").status_code == 409
    assert c.get(base).json()["invalid"] == [row["id"]]


@pytest.mark.parametrize(
    "bad", ["null", "[]", "{}", '{"repository_history":null}', "entries", "meta"]
)
def test_damaged_archive_fails_closed(history_case, bad):
    c, db, base, _ = history_case
    row, url = add(history_case)
    assert c.post(url + "/reviews", json=decision(row)).is_success
    item = db.get(models.EvidenceArtifact, row["id"])
    if bad in ("entries", "meta"):
        payload = json.loads(item.payload)
        entries = payload["explanation_reviews"]
        payload["explanation_reviews"] = None if bad == "entries" else dict.fromkeys(entries)
        bad = json.dumps(payload)
    item.payload = bad
    db.commit()
    assert c.get(url + "/report").status_code == 409
    assert c.get(url + "/public").status_code == 409
    assert c.get(base).json()["invalid"] == [row["id"]]


def test_changed_report_integrity(history_case):
    c, db, base, _ = history_case
    row, url = add(history_case)
    item = db.get(models.EvidenceArtifact, row["id"])
    payload = json.loads(item.payload)
    payload["repository_history"]["analysis"]["covered_tokens"] += 1
    item.payload = json.dumps(payload)
    db.commit()
    assert c.get(url + "/report").status_code == 409
    assert c.get(base).json()["invalid"] == [row["id"]]
