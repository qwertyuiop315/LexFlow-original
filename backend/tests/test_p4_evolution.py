"""Isolated P4 rehearsal with local deliveries and non-first-parent observations."""

import json
from hashlib import sha256

from test_p2_api import api as api
from test_software_comparison import bundle
from test_software_comparison import client_db as client_db

from app.services.repository_index import catalog, store
from app.services.repository_index import evolution as ev

HEAD = b"""def dispatch(quantity, unit):
    value = quantity * unit + 173
    premium = value // 29
    subtotal = premium * 19 + value
    return subtotal - quantity * 41
"""
TAIL = b"""def publish(weight, cost):
    ratio = cost % 113 + weight
    staged = max(weight, ratio) - cost
    reward = 431 - staged // 7
    return reward * weight + staged
"""
BOTH = HEAD + b"\n" + TAIL
OTHER = b"""def dispatch(quantity, unit):
    return sum([unit for _ in range(quantity)]) + 5
"""
MOVED = HEAD.replace(b"dispatch", b"invoice").replace(b"quantity", b"number")


def repo(api):
    _, db, url = api
    return store.Repository(catalog.root(db), 1, url.split("/")[-1])


def upload(api, label, files, side="A"):
    client, _, url = api
    res = client.post(
        url + "/stage",
        data={"side": side, "batch": label},
        files={"archive": ("v.zip", bundle(files))},
    )
    assert res.status_code == 200, res.text


def prepare(api, anchor="initial", end=5):
    client, _, url = api
    base = url + "/evolution"
    response = client.get(base)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    info = response.json()
    versions = {v["label"]: v["id"] for v in info["versions"]}
    files = client.get(
        base + "/files", params={"version": versions[anchor], "revision": info["revision"]}
    ).json()
    file = files["items"][0]
    body = {
        "revision": info["revision"],
        "file_id": file["file_id"],
        "digest": file["digest"],
        "start": 1,
        "end": end,
        "nodes": [{"id": v} for v in versions.values()],
        "title": "交付轨迹",
    }
    return base, versions, body


def test_local_replay_and_integrity(api):
    c, _, url = api
    upload(api, "initial", {"old/pay.py": HEAD, "README.md": b"ignored"})
    upload(api, "later", {"new/invoice.py": MOVED, "same/again.py": HEAD}, "B")
    upload(api, "before", {"similarly/named.py": OTHER}, "U")
    base, v, body = prepare(api)
    body["nodes"] = [
        {
            "id": v["later"],
            "parents": [v["initial"]],
            "kind": "delivery",
            "reference": "送达簿 21 号",
            "observed": "2026-01-10",
        },
        {"id": v["initial"], "parents": [v["before"]], "kind": "release", "observed": "2026-01-05"},
        {"id": v["before"], "gap": True},
    ]
    result = c.post(base + "/trace", json=body)
    assert result.status_code == 200, result.text
    report = result.json()["report"]
    assert report["first"] == [v["initial"]]
    first, second, third = report["versions"]
    assert not first["hits"] and first["limited"]
    assert second["ignored"] == 1 and second["limited"]
    assert third["repeated"] and third["coverage"] == 1
    assert third["hits"][0]["method"] == "normalized"
    assert report["stats"]["unique_scans"] == 3
    edge = report["edges"][1]
    assert "多处复现" in edge["events"] and "路径变化" in edge["events"]
    assert "函数改名候选" not in edge["events"] and edge["basis"] == "declared"
    assert "return subtotal" not in result.text
    assert c.get(base).json()["saved"] == []
    digest = result.json()["sha"]
    assert c.post(base + "/save/" + "f" * 64, json=body).status_code == 409
    for _ in range(2):
        assert c.post(base + "/save/" + digest, json=body).status_code == 200
    assert len(c.get(base).json()["saved"]) == 1
    assert c.get(base + "/saved/" + digest).json() == {**result.json(), "stale": False}
    focus = {k: body[k] for k in ("revision", "file_id", "digest", "start", "end")}
    assert c.post(base + "/preview", json=focus).json()["text"] == HEAD.decode().rstrip()
    assert c.post(base + "/preview", json={**focus, "digest": "a" * 64}).status_code == 404
    assert c.post(base + "/preview", json={**focus, "start": 5, "end": 1}).status_code == 422
    assert c.post(base + "/preview", json={**focus, "start": 1, "end": 400}).json()["end"] == 6
    assert (
        c.post(base + "/github/" + v["later"], json={"revision": focus["revision"]}).status_code
        == 422
    )
    assert c.get(base.replace("cases/1/", "cases/999/")).status_code == 404
    upload(api, "initial", {"old/pay.py": OTHER})
    assert c.post(base + "/trace", json=body).status_code == 409
    assert c.post(base + "/preview", json=focus).status_code == 409
    assert c.post(base + "/save/" + digest, json=body).status_code == 409
    assert c.get(base + "/saved/" + digest).json()["stale"]
    with repo(api).connect() as db, db:
        db.execute("UPDATE evolution_reports SET doc='{}'")
    assert c.get(base + "/saved/" + digest).status_code == 409
    assert c.delete(url).status_code == 200
    assert c.get(base + "/saved/" + digest).status_code == 404


def test_project_parent_graph(api, monkeypatch):
    c, _, _ = api
    idx = repo(api)
    for label, file in [("a", OTHER), ("b", HEAD), ("c", MOVED), ("d", HEAD)]:
        idx.stage(
            "B",
            label,
            {f"{label}.py": file},
            {
                "kind": "github",
                "url": "https://github.com/project/demo",
                "commit": label * 40,
                "sha256": sha256(file).hexdigest(),
            },
        )
    base, v, body = prepare(api, "c")
    before = c.post(base + "/trace", json=body).json()["report"]
    assert len(before["first"]) == 3 and not before["edges"]
    fetched = []

    def remote(client, url, *args):
        sha = url.rsplit("/", 1)[-1]
        assert url == "https://api.github.com/repos/project/demo/git/commits/" + sha
        fetched.append(sha)
        return json.dumps(
            {
                "sha": sha,
                "parents": [
                    {"sha": p * 40} for p in {"a": "", "b": "e", "c": "ab", "d": "c"}[sha[0]]
                ],
                "committer": {"date": "2026-07-11T03:30:00+08:00"},
            }
        ).encode()

    monkeypatch.setattr(ev.software_github, "read", remote)
    for label in "abcdc":
        res = c.post(base + "/github/" + v[label], json={"revision": body["revision"]})
        assert res.status_code == 200, res.text
    assert len(fetched) == 4
    report = c.post(base + "/trace", json=body).json()["report"]
    assert report["first"] == [v["b"]]
    assert report["versions"][1]["missing"] == ["e" * 40]
    merged = next(row for row in report["versions"] if row["label"] == "c")
    assert merged["parents"] == [v["a"], v["b"]]
    assert merged["observed"] == "2026-07-10"
    assert (
        "函数改名候选"
        in next(edge for edge in report["edges"] if edge["parent"] == v["b"])["events"]
    )
    body["nodes"][0]["parents"] = [v["b"]]
    assert c.post(base + "/trace", json=body).status_code == 422


def test_fragment_split_and_rejoin(api):
    c, _, _ = api
    # The same two distinct regions are redistributed, then reunited.
    a = HEAD.replace(b"return subtotal - quantity * 41", b"adjusted = subtotal - quantity * 41")
    b = TAIL.replace(b"weight", b"quantity").replace(b"cost", b"unit")
    combined = a + b.split(b"\n", 1)[1]
    upload(api, "initial", {"core.py": combined})
    upload(api, "split", {"one.py": a, "two.py": b})
    upload(api, "final", {"all.py": combined})
    base, v, body = prepare(api, end=9)
    body["nodes"] = [
        {"id": v["initial"]},
        {"id": v["split"], "parents": [v["initial"]]},
        {"id": v["final"], "parents": [v["split"]]},
    ]
    result = c.post(base + "/trace", json=body)
    assert result.status_code == 200, result.text
    doc = result.json()["report"]
    mid = doc["versions"][1]
    assert mid["distributed"] and len(mid["hits"]) == 2 and not mid["repeated"], mid
    assert "拆分候选" in doc["edges"][0]["events"]
    assert "合并候选" in doc["edges"][1]["events"]


def test_original_preserved_and_tied_copies(api):
    client, _, _ = api
    upload(api, "initial", {"z.py": HEAD})
    upload(api, "clone", {"a.py": MOVED, "z.py": HEAD})
    upload(api, "tie", {"alt.py": MOVED, "yet.py": MOVED})
    base, v, body = prepare(api)
    body["nodes"] = [
        {"id": v["initial"]},
        {"id": v["clone"], "parents": [v["initial"]]},
        {"id": v["tie"], "parents": [v["initial"]]},
    ]
    result = client.post(base + "/trace", json=body).json()["report"]
    assert result["edges"][0]["events"] == ["多处复现"]
    assert result["edges"][1]["events"] == ["多组对应并列，逐处核对", "多处复现"]


def test_first_partial_full_and_disjoint_history(api):
    client, _, _ = api
    for label, text in (("early", HEAD), ("middle", TAIL), ("initial", BOTH), ("elsewhere", HEAD)):
        upload(api, label, {label + ".py": text})
    base, v, body = prepare(api, end=11)
    body["nodes"] = [
        {"id": v["early"]},
        {"id": v["middle"], "parents": [v["early"]]},
        {"id": v["initial"], "parents": [v["middle"]]},
        {"id": v["elsewhere"]},
    ]
    report = client.post(base + "/trace", json=body).json()["report"]
    assert set(report["first"]) == {v["early"], v["elsewhere"]}
    assert report["first_complete"] == [v["initial"]]
    assert "不同部分" in report["edges"][0]["events"][0]


def test_interrupted_directory_replacement(api):
    c, _, url = api
    upload(api, "initial", {"src.py": HEAD})

    def stage(n, token):
        return c.post(
            url + "/stage",
            data={
                "side": "A",
                "batch": "copy-00" + str(n),
                "paths": json.dumps(["src/" + str(n) + ".py"]),
                "part": n,
                "parts": 2,
                "group": "copy",
                "upload_id": token * 32,
            },
            files={"files": ("src.py", HEAD)},
        )

    assert stage(1, "a").is_success
    assert stage(2, "a").is_success
    base, _, body = prepare(api)
    assert c.post(base + "/trace", json=body).is_success
    assert stage(1, "b").is_success
    base, _, body = prepare(api)
    assert c.post(base + "/trace", json=body).status_code == 422
    assert stage(2, "c").status_code == 422
    assert stage(2, "b").is_success
    base, _, body = prepare(api)
    assert c.post(base + "/trace", json=body).is_success


def test_invalid_plans_and_no_silent_truncation(api, monkeypatch):
    c, _, _ = api
    upload(api, "initial", {"fees.py": HEAD})
    upload(api, "next", {"v2.py": MOVED})
    upload(api, "last", {"v3.py": HEAD})
    base, v, body = prepare(api)
    a, b, d = v["initial"], v["next"], v["last"]
    for nodes in [
        [{"id": a}, {"id": a}],
        [{"id": a, "parents": [b]}, {"id": b, "parents": [a]}],
        [{"id": a, "parents": [d]}, {"id": b}],
        [{"id": a, "parents": [b, b]}, {"id": b}],
        [{"id": a, "parents": [a]}, {"id": b}],
        [{"id": b}, {"id": d}],
        [{"id": a, "kind": "commit"}, {"id": b}],
        [{"id": a, "reference": "test\nline"}, {"id": b}],
        [{"id": a, "unknown": "made up"}, {"id": b}],
    ]:
        assert c.post(base + "/trace", json={**body, "nodes": nodes}).status_code == 422
    for bad in [
        {"end": 301},
        {"start": 2, "end": 1},
        {"digest": "bad"},
        {"start": True},
        {"end": 500},
        {"end": 1},
    ]:
        assert c.post(base + "/trace", json={**body, **bad}).status_code == 422
    for field in ("MAX_FILES", "MAX_HITS", "MAX_BYTES", "MAX_SECONDS"):
        with monkeypatch.context() as m:
            m.setattr(ev, field, 0)
            assert c.post(base + "/trace", json=body).status_code == 422
    assert c.get(base).json()["saved"] == []


def test_digest_mismatch_and_source_recheck(api):
    c, _, _ = api
    upload(api, "initial", {"fees.py": HEAD})
    upload(api, "next", {"target.py": MOVED})
    base, _, body = prepare(api)
    result = c.post(base + "/trace", json=body).json()
    with repo(api).connect() as db, db:
        db.execute("UPDATE objects SET data=? WHERE data=?", (OTHER, MOVED))
    assert c.post(base + "/save/" + result["sha"], json=body).status_code == 409
    assert c.post(base + "/trace", json=body).status_code == 409
    assert c.get(base).json()["saved"] == []


def test_github_metadata_mismatch_never_populates_history(api, monkeypatch):
    client, _, _ = api
    for label in ("a", "b"):
        repo(api).stage(
            "A",
            label,
            {label + ".py": HEAD},
            {"kind": "github", "url": "https://github.com/org/demo", "commit": label * 40},
        )
    base, v, body = prepare(api, "a")
    for bad in (
        b"broken",
        b"[]",
        b"{}",
        json.dumps(
            {"sha": "f" * 40, "parents": [], "committer": {"date": "2022-01-01T00:00:00Z"}}
        ).encode(),
    ):
        monkeypatch.setattr(ev.software_github, "read", lambda *_, payload=bad: payload)
        assert (
            client.post(base + "/github/" + v["a"], json={"revision": body["revision"]}).status_code
            == 502
        )
    assert all(rec["git"] is None for rec in client.get(base).json()["versions"])
