import asyncio
import io
import json
import os
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from PIL import Image
import main
from provider import AICheck, digest, normalize


def png():
    buf = io.BytesIO()
    Image.new("RGB", (12, 12)).save(buf, format="PNG")
    return buf.getvalue()


def sample(validation="unknown", ingredient=False):
    details = [["c2pa_validation", validation]]
    if ingredient:
        details.append(["manifest", "ingredient"])
    return normalize(
        json.dumps(
            {
                "files": [
                    {
                        "signals": [
                            {
                                "source": "C2PA",
                                "description": "sample",
                                "evidence": "declaration",
                                "details": details,
                            }
                        ]
                    }
                ]
            }
        ).encode()
    )


class Detector:
    def available(self):
        return True

    async def detect(self, path):
        return sample()


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "HOME", tmp_path)
    monkeypatch.setattr(main, "engine", Detector())
    key = uuid4().hex
    monkeypatch.setenv("LEXFLOW_ORIGIN_KEY", key)
    with TestClient(
        main.app, headers={"x-origin-key": key, "x-origin-owner": "a" * 64}
    ) as c:
        yield c


def wait(c, url, state):
    for i in range(80):
        if c.get(url).json()["state"] == state:
            return
        time.sleep(0.025)
    pytest.fail(state)


def test_idempotency_isolation_and_integrity(client):
    m = client.post("/materials", content=png()).json()
    assert m == client.post("/materials", content=png()).json()
    payload = dict(material_id=m["id"], operation_id=str(uuid4()))
    job = client.post("/runs", json=payload).json()
    assert client.post("/runs", json=payload).json()["id"] == job["id"]
    url = "/runs/" + job["id"]
    other = {"x-origin-owner": "b" * 64}
    assert client.post("/runs", json=payload, headers=other).status_code == 404
    assert client.post(url + "/cancel", headers=other).status_code == 404
    wait(client, url, "completed")
    assert client.get(url + "/results", headers=other).status_code == 404
    assert client.get(url + "/results").json()["source_sha256"] == digest(png())
    with closing(main.connect()) as db:
        db.execute("UPDATE jobs SET result=replace(result,'declared','invalid')")
    assert client.get(url + "/results").status_code == 409


def test_inputs(client, monkeypatch):
    assert (
        client.get("/capabilities", headers={"x-origin-key": "bad"}).status_code == 403
    )
    assert client.post("/materials", content=b"%PDF-1.5").status_code == 422
    assert client.post("/runs", json={"path": "file.png"}).status_code == 422
    monkeypatch.setattr(main, "LIMIT", 12)
    assert client.post("/materials", content=png()).status_code == 413
    monkeypatch.setattr(main, "engine", AICheck())
    main.engine.pin = main.HOME / "missing"
    assert not client.get("/capabilities").json()["available"]


def test_cancel(client, monkeypatch):
    async def slow(path):
        await asyncio.sleep(10)

    monkeypatch.setattr(main.engine, "detect", slow)
    m = client.post("/materials", content=png()).json()
    job = client.post(
        "/runs", json=dict(material_id=m["id"], operation_id=str(uuid4()))
    ).json()
    url = "/runs/" + job["id"]
    wait(client, url, "running")
    assert client.post(url + "/cancel").json()["state"] == "cancelled"
    assert client.get(url + "/results").status_code == 409


def test_forget_deletes_the_original_with_its_last_run(client):
    m = client.post("/materials", content=png()).json()
    urls = [
        "/runs/"
        + client.post(
            "/runs", json=dict(material_id=m["id"], operation_id=str(uuid4()))
        ).json()["id"]
        for _ in range(2)
    ]
    for url in urls:
        wait(client, url, "completed")
    assert client.delete(urls[0]).json()["state"] == "deleted"
    assert list(main.HOME.glob("*.png")), "the other run still needs it"
    client.delete(urls[1])
    assert not list(main.HOME.glob("*.png"))
    assert client.get(urls[1]).status_code == 404


def test_cleanup(client):
    client.post("/materials", content=png())
    with closing(main.connect()) as db:
        db.execute("UPDATE materials SET created=0")
        main.collect(db)
    assert not list(main.HOME.glob("*.png"))


def test_validation():
    assert sample("invalid")["level"] == "invalid"
    assert sample("trusted", True)["level"] == "history"
    assert sample("valid_untrusted")["signals"][0]["validation"] == "valid_untrusted"


@pytest.mark.skipif(not AICheck().available(), reason="AICheck unavailable")
def test_real_plain_image(tmp_path):
    path = tmp_path / "plain.png"
    path.write_bytes(png())
    assert asyncio.run(AICheck().detect(path))["level"] == "none"


@pytest.mark.skipif(
    not os.getenv("AIC_FIXTURES"), reason="set AIC_FIXTURES to upstream tests/fixtures"
)
def test_real_credentials(tmp_path):
    for filename, expected in [
        ("ai_ideogram.png", "declared"),
        ("ai_flux_max.jpeg", "invalid"),
        ("ai_gptimage.png", "history"),
    ]:
        path = tmp_path / ("original" + Path(filename).suffix)
        path.write_bytes((Path(os.environ["AIC_FIXTURES"]) / filename).read_bytes())
        result = asyncio.run(AICheck().detect(path))
        assert result["level"] == expected
        if expected == "invalid":
            assert any(s["validation"] == "invalid" for s in result["signals"])


def test_valid_windows_and_conflicts():
    from review import summarize

    record = dict(
        kind="audio",
        duration=10,
        points=[
            dict(
                start=a,
                end=b,
                band=band,
                scores={"aasist": score} if score is not None else {},
            )
            for a, b, band, score in [
                (0, 4, "high", 0.95),
                (2, 6, "low", 0.1),
                (3, 5, "low", 0.1),
                (6, 10, "excluded", None),
            ]
        ],
    )
    result = summarize(record)
    assert result["valid_ranges"] == [[0, 6]] and result["time_coverage"] == 0.6
    assert result["generation_coverage"] is None
    assert [(c["start"], c["end"]) for c in result["conflicts"]] == [(2, 4)]
    record["points"] = record["points"][-1:]
    assert summarize(record)["time_coverage"] == 0
    record["points"][0]["end"] = 11
    with pytest.raises(ValueError):
        summarize(record)


def test_discrete_frames():
    from review import summarize

    result = summarize(
        dict(
            kind="video",
            duration=10,
            points=[
                dict(start=3, scores={"general": 0.8, "community": 0.2}),
                dict(start=4, scores={}),
            ],
        )
    )
    assert result["valid"] == 1 and result["total"] == 2
    assert result["time_coverage"] is None and result["generation_coverage"] is None
    assert result["conflicts"][0]["start"] == 3


def test_linked_partial_and_digest(client, monkeypatch):
    async def fail(path):
        raise ValueError("offline")

    monkeypatch.setattr(main.engine, "detect", fail)
    material = client.post("/materials", content=png()).json()
    record = dict(kind="image", duration=0, source_sha256="wrong", points=[])
    body = dict(material_id=material["id"], operation_id=str(uuid4()), record=record)
    assert client.post("/runs", json=body).status_code == 409
    record["source_sha256"] = material["sha"]
    job = client.post("/runs", json=body).json()
    record["id"] = "changed"
    assert client.post("/runs", json=body).status_code == 409
    path = "/runs/" + job["id"]
    wait(client, path, "partial")
    report = client.get(path + "/results").json()
    assert report["level"] == "unavailable" and report["raw_sha256"] is None
    assert report["coverage"]["valid"] == 0


def test_wav_registration(client):
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        out.writeframes(bytes(32000))
    assert client.post("/materials", content=buf.getvalue()).status_code == 200
    assert len(list(main.HOME.glob("*.wav"))) == 1
    assert not list(main.HOME.glob("*.part"))


@pytest.mark.skipif(not os.getenv("AIC_FIXTURES"), reason="requires upstream audio")
def test_real_audio(tmp_path):
    path = tmp_path / "recording.mp3"
    path.write_bytes((Path(os.environ["AIC_FIXTURES"]) / "ai_suno.mp3").read_bytes())
    report = asyncio.run(AICheck().detect(path))
    assert any(
        s["tool"] == "suno" and s["source"] == "id3metadata" for s in report["signals"]
    )


@pytest.mark.parametrize(
    "ext,source",
    [
        ("py", "def demo():\n    return 0"),
        ("js", "const demo=()=>0;"),
        ("ts", "function demo(): number {return 0;}"),
        ("c", "int demo(){return 0;}"),
        ("cpp", "int demo(){return 0;}"),
        ("java", "class Test { int demo(){return 0;} }"),
        ("cs", "class Test { int demo(){return 0;} }"),
        ("go", "package main\nfunc demo() int {return 0}"),
        ("rs", "fn demo() -> i32 {0}"),
    ],
)
def test_functions(ext, source):
    from documents import analyze

    doc = analyze(source.encode(), "sample." + ext)["document"]
    assert not doc["parse_error"]
    assert doc["units"][-1]["label"] == "demo"
    assert doc["units"][-1]["score"] is None


def test_text_without_aic(client, monkeypatch):
    monkeypatch.setattr(main.engine, "available", lambda: False)
    data = "原告：某公司\r\n\r\n由AI生成\u200b".encode()
    response = client.post("/materials?document=1", content=data)
    body = dict(
        material_id=response.json()["id"],
        operation_id=str(uuid4()),
        filename="示例.txt",
    )
    job = client.post("/runs", json=body).json()
    path = "/runs/" + job["id"]
    wait(client, path, "completed")
    result = client.get(path + "/results").json()
    doc = result["document"]
    assert doc["units"][1]["start"] == 3 and doc["wording"] == doc["hidden"] == 1
    assert doc["templates"] == 1 and doc["generation_coverage"] is None
    assert result["source_sha256"] == digest(data)
    assert (
        client.post("/runs", json={**body, "filename": "other.py"}).status_code == 409
    )
    assert (
        client.post(
            "/runs",
            json={**body, "filename": "../other.py", "operation_id": str(uuid4())},
        ).status_code
        == 422
    )
    for bad in (b"\0", b"\xff", b"", b"a" * 524289):
        assert client.post("/materials?document=1", content=bad).status_code in (
            413,
            422,
        )
    monkeypatch.setenv("LEXFLOW_ORIGIN_DOCUMENTS_DISABLED", "1")
    assert client.post("/materials?document=1", content=data).status_code == 503


def test_code_never_executed(tmp_path):
    from documents import analyze

    marker = tmp_path / "marker"
    doc = analyze(f'open({str(marker)!r},"w")\ndef broken(:'.encode(), "demo.py")[
        "document"
    ]
    assert not marker.exists() and doc["parse_error"] and doc["file_score"] is None


def test_case_archive_rechecks_original(client):
    data = png()
    m = client.post("/materials", content=data).json()
    job = client.post(
        "/runs", json=dict(material_id=m["id"], operation_id=str(uuid4()))
    ).json()["id"]
    url = "/runs/" + job
    wait(client, url, "completed")
    verify = url + "/verify/1"
    assert client.post(verify).json() == client.get(url + "/results").json()
    assert client.post(verify, headers={"x-origin-owner": "b" * 64}).status_code == 404
    with closing(main.connect()) as db:
        ext = db.execute("SELECT ext FROM materials WHERE id=?", (m["id"],)).fetchone()[
            0
        ]
    (main.HOME / (m["sha"] + ext)).write_bytes(b"changed test material")
    assert client.post(verify).status_code == 409


def test_style_disabled_subprocess(client, monkeypatch):
    monkeypatch.setenv("LEXFLOW_ORIGIN_STYLE_DISABLED", "1")
    data = ("由AI生成" + "材料复核" * 50).encode()
    m = client.post("/materials?document=1", content=data).json()
    job = client.post(
        "/runs",
        json=dict(material_id=m["id"], operation_id=str(uuid4()), filename="file.txt"),
    ).json()
    url = "/runs/" + job["id"]
    wait(client, url, "completed")
    doc = client.get(url + "/results").json()["document"]
    assert doc["scoring_disabled"] and not doc["model"] and doc["wording"] == 1
