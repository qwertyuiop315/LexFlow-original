import asyncio
import json
import time
from uuid import uuid4
from contextlib import closing
import httpx
import pytest
import main
import inference
import remote
from provider import canonical, digest
from test_origin import wait, client as origin_client

client = origin_client

TEXT = "小镇图书馆在周末开放了新展览，门口摆放着许多旧照片。参观者可以按照时间顺序回顾街区过去的面貌，孩子们还可以在志愿者的帮助下整理记录，把对家乡的印象写在卡片上，放入展柜旁边的信箱。"


@pytest.fixture
def setup_remote(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(dict(sapling=dict(key=uuid4().hex, retention="test"))))
    monkeypatch.setenv("LEXFLOW_ORIGIN_REMOTE_CONFIG", str(cfg))
    calls = []

    async def handler(request):
        calls.append((str(request.url), json.loads(request.content)))
        return httpx.Response(
            200, json={"score": 0.72, "version": "test", "input": TEXT}
        )

    monkeypatch.setattr(
        inference,
        "client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    return calls


def prepare(c):
    material = c.post(
        "/materials?document=1", content=("不外发\r\n" + TEXT + "\n无关").encode()
    ).json()
    body = dict(
        material_id=material["id"],
        filename="file.txt",
        first=2,
        last=2,
        provider="sapling",
    )
    preview = c.post("/previews", json=body).json()
    assert preview["text"] == TEXT
    return (
        body,
        dict(
            material_id=body["material_id"],
            filename=body["filename"],
            operation_id=str(uuid4()),
            approved_preview=preview["id"],
        ),
        "/previews/" + preview["id"],
    )


def local(c, url):
    for _ in range(100):
        if c.get(url).json()["state"] in ("completed", "partial"):
            return c.get(url + "/results").json()
        time.sleep(0.025)
    pytest.fail("local timeout")


def test_default_closed(client, monkeypatch):
    monkeypatch.delenv("LEXFLOW_ORIGIN_REMOTE_CONFIG", raising=False)
    assert client.get("/providers").json() == []
    assert (
        client.post(
            "/previews",
            json=dict(
                material_id=str(uuid4()),
                filename="x.txt",
                first=1,
                last=1,
                provider="sapling",
            ),
        ).status_code
        == 503
    )


def test_once(client, setup_remote):
    body, start, path = prepare(client)
    assert not setup_remote
    assert client.get(path, headers={"x-origin-owner": "b" * 64}).status_code == 404
    assert client.post("/previews", json=dict(body, filename="x.py")).status_code == 422
    assert (
        client.post("/runs", json=dict(start, filename="different.txt")).status_code
        == 409
    )
    job = client.post("/runs", json=start).json()["id"]
    assert client.post("/runs", json=start).json()["id"] == job
    url = "/runs/" + job
    wait(client, path, "completed")
    original = local(client, url)
    combined = client.get(url + "/combined").json()
    assert combined.pop("result_sha256") == digest(canonical(combined))
    assert combined["previous_sha256"] == original["result_sha256"]
    assert TEXT not in json.dumps(combined["remote"], ensure_ascii=False)
    assert combined["remote"]["result"]["score"] == 0.72
    assert (
        client.get(url + "/combined", headers={"x-origin-owner": "b" * 64}).status_code
        == 404
    )
    with closing(main.connect()) as db:
        remote.finish(db, start["approved_preview"], "completed", {"score": 0.01})
    client.post(path + "/revoke")
    assert client.get(url + "/combined").json()["remote"] == combined["remote"]
    assert client.get(url + "/results").json() == original
    assert client.post("/runs", json=prepare(client)[1]).status_code == 409
    assert setup_remote == [
        (
            inference.SAPLING,
            dict(
                text=TEXT,
                lang="zh",
                zero_retention=True,
                score_string=False,
                sent_scores=False,
            ),
        )
    ]


@pytest.mark.parametrize("action", ["expired", "revoked", "disabled", "changed"])
def test_consent(client, setup_remote, monkeypatch, action):
    _, start, path = prepare(client)
    if action == "expired":
        with closing(main.connect()) as db:
            db.execute("UPDATE grants SET expires=0")
    elif action == "revoked":
        assert client.post(path + "/revoke").json()["state"] == "revoked"
    elif action == "changed":
        cfg = inference.config("sapling")
        monkeypatch.setattr(
            inference, "config", lambda _: (dict(cfg[0], retention="changed"), cfg[1])
        )
    else:
        monkeypatch.setenv("LEXFLOW_ORIGIN_REMOTE_DISABLED", "1")
    assert client.post("/runs", json=start).status_code == 409
    assert not setup_remote


@pytest.mark.parametrize(
    "state", ["uncertain", "limited", "invalid", "revoked", "rejected", "completed"]
)
def test_local_survives(client, setup_remote, monkeypatch, state):
    _, start, path = prepare(client)

    async def reply(request):
        setup_remote.append(1)
        if state == "uncertain":
            raise httpx.ReadTimeout("offline")
        if state == "limited":
            return httpx.Response(429)
        if state == "invalid":
            return httpx.Response(200, json={"score": True})
        if state == "rejected":
            return httpx.Response(307, headers={"location": "https://example.org"})
        await asyncio.sleep(0.7)
        return httpx.Response(200, json={"score": 0})

    monkeypatch.setattr(
        inference,
        "client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(reply)),
    )
    url = "/runs/" + client.post("/runs", json=start).json()["id"]
    if state in ("revoked", "completed"):
        wait(client, path, "sending")
        original = local(client, url)
        assert client.get(url + "/combined").status_code == 409
        if state == "revoked":
            assert client.post(path + "/revoke").json()["dispatched"]
            time.sleep(0.75)
        assert original == local(client, url)
    wait(client, path, state)
    assert local(client, url)["mode"] == "local"
    assert client.get(url + "/combined").status_code == (
        200 if state == "completed" else 409
    )
    assert len(setup_remote) == 1


def test_restart_and_queued_withdrawal(client, setup_remote, monkeypatch):
    monkeypatch.setattr(remote, "claim", lambda db, home: None)
    _, start, path = prepare(client)
    job = client.post("/runs", json=start).json()["id"]
    assert client.get(path).json()["state"] == "queued"
    assert client.post(path + "/revoke").json()["dispatched"] is None
    assert local(client, "/runs/" + job)["mode"] == "local"
    _, start, path = prepare(client)
    client.post("/runs", json=start)
    with closing(main.connect()) as db:
        db.execute(
            "UPDATE grants SET state='sending',dispatched=? WHERE state='queued'",
            (time.time(),),
        )
        remote.initialize(db)
    assert client.get(path).json()["state"] == "uncertain"
    assert client.post("/runs", json=prepare(client)[1]).status_code == 409
    assert not setup_remote


def test_version_integrity(client, setup_remote):
    _, start, path = prepare(client)
    url = "/runs/" + client.post("/runs", json=start).json()["id"]
    wait(client, path, "completed")
    original = local(client, url)
    with closing(main.connect()) as db:
        db.execute("UPDATE combined_reports SET report='{}'")
    assert client.get(url + "/combined").status_code == 409
    assert local(client, url) == original
