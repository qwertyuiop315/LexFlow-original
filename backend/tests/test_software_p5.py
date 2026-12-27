import json
import subprocess
import pytest
from app.services import software_p5 as p5
from app.services.software_p5 import archaeology as engine, history
from app.services.software_comparison import report_digest
from app.api.software_tools import router
from test_software_comparison import client_db as client_db, URL, FILES, bundle
from test_software_p2 import unpack, verify

SRC = b"def total(x):\n    y = x * 12 + 11\n    return y - x * 13\n"
HEAD = "a" * 40
OLD = "b" * 40
ORIGIN = dict(url="https://github.com/example/demo", commit=HEAD)


def test_local_and_baseline():
    a = ("a.zip", bundle({"src/x.py": SRC, "tests/test_a.py": b"assert total(2)==9"}))
    b = ("b.py", SRC.replace(b"total", b"calc"))
    result = engine.local([a, b])
    assert result["shared"] == 1
    assert result["sides"][0]["focus"]["tests"] == [["tests/test_a.py", 1]]
    assert result["sides"][1]["focus"]["name"] == "calc"
    base = engine.local([a, b, b])
    assert base["excluded"] == 1 and not base["sides"][0]["focus"]
    assert engine.local([a, ("bad.py", b"def (")])["partial"]
    assert not engine.test_file("contest.py")


def test_historical_states():
    s = ("main.py", SRC)
    anchor = engine.local([s, s])["sides"][0]["focus"]
    for blob, state in [
        (SRC, "same"),
        (SRC.replace(b"total", b"calc"), "renamed"),
        (SRC.replace(b"12", b"22"), "modified"),
        (SRC + SRC, "ambiguous"),
        (b"pass", "absent"),
        (b"def (", "unknown"),
    ]:
        assert engine.historical("main.py", blob, anchor)["state"] == state
    assert engine.historical("old.zip", b"bad", anchor)["state"] == "unknown"


def test_rename_parent_and_references(monkeypatch):
    def read(client, url, *args):
        if "/contents/" in url:
            assert "/contents/old.py?ref=" + OLD in url
            return SRC.replace(b"total", b"prior")
        if "/issues/" in url:
            n = int(url.split("/")[-1])
            data = dict(
                number=n,
                html_url=ORIGIN["url"] + ("/pull/4" if n == 4 else "/issues/5"),
            )
            if n == 4:
                data["pull_request"] = {}
            return json.dumps(data).encode()
        head = url.endswith(HEAD)
        return json.dumps(
            dict(
                sha=HEAD if head else OLD,
                parents=[dict(sha=OLD), dict(sha="d" * 40)] if head else [],
                commit=dict(
                    committer=dict(date="2024-01-01T01:30:00+08:00"),
                    message="Merge #4 refs #5 #6 other/repo#7",
                ),
                files=[
                    dict(
                        filename="main.py", status="renamed", previous_filename="old.py"
                    )
                ]
                if head
                else [],
            )
        ).encode()

    monkeypatch.setattr(history, "read", read)
    snaps = [("main.py", SRC), ("local.py", SRC)]
    report = {"profiles": [{"github": ORIGIN}, {}]}
    p5.attach(report, snaps)
    data = report["archaeology"]
    trace = data["history"][0]
    assert trace["status"] == "root"
    assert (
        trace["events"][1]["state"] == "renamed"
        and trace["events"][1]["path"] == "old.py"
    )
    assert trace["events"][0]["date"].startswith("2023-12-31")
    assert [r["number"] for r in trace["refs"]] == [4, 5]
    assert trace["gaps"] and not data["history"][1]["events"]
    engine.validate(data, snaps, report["profiles"])
    trace["refs"][0]["commit"] = "c" * 40
    with pytest.raises(ValueError):
        engine.validate(data, snaps, report["profiles"])
    trace["refs"] = []
    trace["events"][1]["commit"] = "c" * 40
    with pytest.raises(ValueError):
        engine.validate(data, snaps, report["profiles"])


def test_limit_and_bad_metadata(monkeypatch):
    def fail(*args):
        raise history.httpx.ReadTimeout("timeout")

    monkeypatch.setattr(history, "read", fail)
    assert history.fetch(ORIGIN, None)[0]["status"] == "unavailable"
    monkeypatch.setattr(history, "read", lambda *args: b'{"sha":"bad"}')
    assert not history.fetch(ORIGIN, None)[0]["events"]
    with pytest.raises(ValueError):
        history.valid_path("../bad")


def test_isolation(monkeypatch):
    def fail(*args):
        raise subprocess.TimeoutExpired("p5", 20)

    monkeypatch.setattr(p5, "worker", fail)
    report = {"metrics": {"remaining": 3}}
    p5.attach(report, [])
    assert "error" in report["archaeology"] and report["metrics"]["remaining"] == 3


def test_api_local_replay(client_db, tmp_path, monkeypatch):
    client, _ = client_db
    client.app.include_router(router)

    def forbidden(*args):
        pytest.fail("local snapshots must not query GitHub")

    monkeypatch.setattr(history, "read", forbidden)
    base = client.post(URL, files=FILES).json()["report"]
    assert "archaeology" not in base
    result = client.post(
        URL, files=FILES, data={"archaeology": True, "case_id": 1}
    ).json()
    report = result["report"]
    assert report["metrics"] == base["metrics"] and report["sha256"] == report_digest(
        report
    )
    assert [c["id"] for c in result["explanation"]["cards"]][-3:] == [
        "S19",
        "S20",
        "S21",
    ]
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    unpack(client, report, tmp_path)
    check = verify(tmp_path, FILES, report["sha256"])
    assert check.returncode == 0, check.stdout
    report["archaeology"]["local"]["shared"] = 999
    report["sha256"] = report_digest(report)
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf8")
    assert verify(tmp_path, FILES, report["sha256"]).returncode != 0


def test_memo_source_guard():
    from app.services.counsel import inspect, HEADINGS

    records = [
        dict(
            id=1,
            cards=[dict(id="S21")],
            source_links=[ORIGIN["url"] + "/pull/4", ORIGIN["url"] + "/commit/" + HEAD],
        )
    ]
    text = "\n".join(h + "\n正文" for h in HEADINGS["memo"])
    assert (
        inspect(text + " PR #4 提交 " + HEAD[:12], "memo", records)["status"] == "PASS"
    )
    for suffix in [
        " PR #7",
        " Issue #4",
        " 提交 " + OLD,
        " https://github.com/other/demo/pull/4",
    ]:
        assert (
            inspect(text + suffix, "memo", records)["status"]
            == "NEEDS_BUSINESS_REVISION"
        )
