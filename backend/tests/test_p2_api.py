"""HTTP boundary, including the persistent worker and snapshot lifetime."""

import threading
import time

import pytest
from test_software_comparison import bundle
from test_software_comparison import client_db as client_db

from app import models
from app.api import repository_index as routes
from app.services.repository_index import catalog, store

PREFIX = "/software-comparisons/cases/1/indexes"
LEFT = b"""def fees(gross, fee):
    net = gross - fee
    premium = net // 13
    return (net + premium) * 7 - fee
"""
RIGHT = LEFT.replace(b"fees", b"calc")
ZIP = bundle({"src/mod.py": RIGHT, "README.md": b"ignored"})


@pytest.fixture
def api(client_db, monkeypatch, tmp_path):
    client, db = client_db
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path))
    client.app.include_router(routes.router)
    assert client.get(PREFIX).json() == []
    assert client.post(PREFIX, json={"name": "case", "consent": False}).status_code == 422
    created = client.post(PREFIX, json={"name": "case", "consent": True}).json()
    assert created["state"] == "collecting"
    url = PREFIX + "/" + created["id"]
    return client, db, url


def stage(client, url):
    a = client.post(
        url + "/stage",
        data={"side": "A", "batch": "01", "paths": '["pkg/fees.py"]', "skipped": "3"},
        files={"files": ("fees.py", LEFT)},
    )
    assert a.status_code == 200, a.text
    b = client.post(
        url + "/stage", data={"side": "B", "batch": "27"}, files={"archive": ("code.zip", ZIP)}
    )
    assert b.status_code == 200, b.text
    assert b.json()["stats"]["ignored"] == 4


def wait(client, url, state):
    for _ in range(300):
        response = client.get(url)
        if response.json()["state"] == state:
            return response.json()
        time.sleep(0.02)
    pytest.fail(response.text)


def test_roundtrip_and_revision(api, monkeypatch):
    client, db, url = api
    stage(client, url)
    assert client.get(url + "/report").status_code == 409
    assert client.post(url + "/run").is_success
    assert wait(client, url, "ready")["stats"]["verified"] == 1
    data = client.get(url + "/results?offset=0&limit=5").json()
    assert data["total"] == 1
    for term in ("fEES", "calc", "27", "01", "SRC/MOD", "pkg/"):
        assert client.get(url + "/results", params={"q": term, "status": "verified"}).json() == data
    for status in ("pending", "empty"):
        assert client.get(url + "/results", params={"status": status}).json()["total"] == 0
    assert client.get(url + "/results", params={"q": "%"}).json()["total"] == 0
    assert client.get(url + "/results", params={"status": "bad"}).status_code == 422
    row = data["items"][0]
    assert row["left"]["batch"] == "01" and row["candidates"][0]["right"]["batch"] == "27"
    preview = f"{url}/preview/{row['id']}/0"
    doc = client.get(preview).json()
    assert doc["verification"]["ranges"] and "return" in doc["left"] and "def calc" in doc["right"]
    assert client.get(preview[:-1] + "100").status_code == 404

    def rank(a, b):
        assert a.startswith(b"def fees") and b[0].startswith(b"def calc")
        return {"scores": [0.93], "model": "unit", "revision": "offline", "truncated": 0}

    monkeypatch.setattr("app.services.repository_index.rerank.rank", rank)
    assert client.post(f"{url}/rerank/{row['id']}").json()["scores"] == [0.93]
    doc = client.get(url + "/report")
    assert doc.json()["results"] == [row] and len(doc.json()["files"]) == 2
    assert "def fees" not in doc.text and "def calc" not in doc.text
    assert client.post(url + "/remove", json={"side": "B", "batch": "27"}).is_success
    assert client.get(preview).status_code == 409
    stage(client, url)
    client.post(url + "/run")
    wait(client, url, "ready")
    assert client.get(preview).status_code == 404
    assert client.delete(url).json() == {"deleted": True}
    assert not catalog.indexes(db, 1) and client.get(url).status_code == 404


def test_access(api, monkeypatch):
    client, db, url = api
    db.add(models.Case(title="second", claimant="A", employer="B"))
    db.commit()
    assert client.get(PREFIX.replace("/1/", "/2/")).json() == []
    assert client.get(url.replace("/1/", "/2/")).status_code == 404
    assert client.delete(url.replace("/1/", "/2/")).status_code == 404
    assert client.get(url.replace("/1/", "/3/")).status_code == 404
    assert client.get(PREFIX + "/bad-id").status_code == 404
    assert client.get(url + "/results?limit=0").status_code == 422
    assert client.post(url + "/pause").status_code == 409
    monkeypatch.setenv("LEXFLOW_SOFTWARE_ISOLATED_ONLY", "1")
    assert client.post(url + "/run").status_code == 403
    assert client.post(url + "/stage", data={"side": "A", "batch": "part"}).status_code == 403


@pytest.mark.parametrize(("action", "state"), [("pause", "paused"), ("cancel", "cancelled")])
def test_control_and_resume(api, monkeypatch, action, state):
    client, db, url = api
    stage(client, url)
    entered = threading.Event()
    release = threading.Event()
    extract = store.fingerprints.extract

    def slow(*args):
        entered.set()
        assert release.wait(10)
        return extract(*args)

    monkeypatch.setattr(store.fingerprints, "extract", slow)
    assert client.post(url + "/run").is_success
    try:
        assert entered.wait(5)
        assert client.post(url + "/run").status_code == 429
        assert client.delete(url).status_code == 409
        assert client.post(url + "/" + action).is_success
    finally:
        release.set()
    assert wait(client, url, state)["stats"]["processed"] == 1
    assert client.post(url + "/run").is_success
    assert wait(client, url, "ready")["stats"]["processed"] == 2


def test_directory_replace(api):
    client, _, url = api

    def send(n, total):
        name = store.label("source", n, total)
        return client.post(
            url + "/stage",
            data={
                "side": "A",
                "batch": name,
                "group": "source",
                "parts": str(total),
                "part": str(n),
                "paths": '["module.py"]',
            },
            files={"files": ("module.py", LEFT)},
        )

    assert send(2, 2).status_code == 422
    assert send(1, 2).is_success
    assert send(2, 2).json()["stats"]["files"] == 2
    assert send(1, 1).json()["stats"]["files"] == 1
    assert [b["batch"] for b in client.get(url).json()["batches"]] == ["source"]


def test_upload_failure_atomic(api):
    client, _, url = api
    stage(client, url)
    old = client.get(url).json()
    for fields, files in [
        ({}, {"archive": ("bad.zip", b"z")}),
        ({"paths": '["../secret.py"]'}, {"files": ("secret.py", RIGHT)}),
        ({"paths": "{}"}, {"files": ("source.py", RIGHT)}),
        ({"paths": "null"}, {"archive": ("code.zip", ZIP), "files": ("source.py", RIGHT)}),
        ({"paths": '["file.py"]'}, {"files": ("a.py", b"x" * 524289)}),
    ]:
        response = client.post(
            url + "/stage", data={"side": "B", "batch": "27", **fields}, files=files
        )
        assert response.status_code == 422, response.text
    assert client.get(url).json() == old
