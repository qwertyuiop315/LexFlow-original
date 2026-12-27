import json
import subprocess
from pathlib import Path

import httpx
import pytest
from test_software_comparison import URL
from test_software_comparison import client_db as client_db

from app.services.software_comparison import report_digest
from app.services.software_p0 import analysis, ancestry

PY = b"def f(a,b):\n x=a+b\n if x>0:\n  x=b\n return x"
C = b"int f(int x,int y){int a=x+y;if(a>3){a=y;}return a;}"
FILES = {"left": ("a.py", PY), "right": ("b.c", C)}


def test_optional_flow_archive(client_db):
    client, _ = client_db
    normal = client.post(URL, files=FILES).json()["report"]
    assert "advanced" not in normal
    result = client.post(URL, files=FILES, data={"advanced": "true", "case_id": 1}).json()
    report = result["report"]
    assert normal["metrics"] == report["metrics"] and report_digest(report) == report["sha256"]
    assert report["advanced"]["git"]["status"] == "local"
    assert all(row["similarity"] == 1 for row in report["advanced"]["rows"])
    assert [card["id"] for card in result["explanation"]["cards"][-4:]] == [
        "S10",
        "S11",
        "S12",
        "S13",
    ]
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    assert "advanced" not in client.post(URL, files=FILES).json()["report"]


def test_graphs_and_upstream():
    before = ("a.py", PY)
    after = ("b.py", PY.replace(b"x=a+b", b"x=b+a"))
    cfg, dfg = analysis.analyze([before, after], [None, None])["rows"]
    assert cfg["similarity"] == 1 and dfg["similarity"] == 0
    base = analysis.analyze([before, before, before], [None] * 3)
    assert all(row["excluded"] == 1 and row["similarity"] is None for row in base["rows"])
    loop = analysis.scan(("a.py", b"def f(x):\n while x>0:\n  x=x-1\n return x"))
    assert loop["cfg"] and loop["dfg"] and not loop["skipped"]
    invalid = analysis.analyze([before, ("x.py", PY + b"\nif :")], [None] * 2)
    assert invalid["partial"] and all(row["similarity"] is None for row in invalid["rows"])


def test_git_merge_and_window(monkeypatch):
    a, b, c, d = (x * 40 for x in "abcd")
    origins = [{"url": "https://github.com/demo/repo", "commit": key} for key in [a, b]]

    def read(client, url, *args):
        assert url.endswith("per_page=100")
        head = a if a in url else b
        return json.dumps(
            [
                {
                    "sha": head,
                    "parents": [{"sha": p} for p in ([d, c] if head == a else [c])],
                    "commit": {"committer": {"date": "2023-01-01T00:00:00Z"}},
                }
            ]
        ).encode()

    monkeypatch.setattr(ancestry, "read", read)
    result = ancestry.ancestry(origins)
    assert result["common"] == c and result["status"] == "partial"
    assert result["timelines"][0][-1] == {"commit": c, "date": None}

    def fail(*args):
        raise httpx.TimeoutException("offline")

    monkeypatch.setattr(ancestry, "read", fail)
    assert ancestry.ancestry(origins)["status"] == "unavailable"


def test_exact_and_partial_oss():
    ref = (
        Path(__file__).resolve().parents[2]
        / "frontend/node_modules/.pnpm/is-number@7.0.0/node_modules/is-number/index.js"
    )
    if not ref.is_file():
        pytest.skip("npm reference unavailable")
    data = ref.read_bytes()
    result = analysis.analyze([("renamed.js", data), ("other.js", data + b"\n// note")], [None] * 2)
    lib = result["library"]
    assert lib["checked"] == 2 and lib["excluded"] == 1
    assert any(h["exact"] and h["package"] == "is-number@7.0.0" for h in lib["hits"])
    assert any(not h["exact"] and h["side"] == "B" for h in lib["hits"])


def test_worker_failure_isolated(client_db, monkeypatch):
    def timeout(*args):
        raise subprocess.TimeoutExpired("worker", 25)

    monkeypatch.setattr(analysis, "scan", timeout)
    client, _ = client_db
    report = client.post(URL, files=FILES, data={"advanced": True}).json()["report"]
    assert "error" in report["advanced"] and "metrics" in report
