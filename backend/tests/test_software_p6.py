import subprocess

import pytest
from test_software_comparison import FILES, URL
from test_software_comparison import client_db as client_db
from test_software_p2 import MODELS

from app.api.software_tools import router
from app.services import software_p6 as p6
from app.services.software_p6.fixtures import cases

PATH = URL + "/tools/benchmark"


def test_unique_labels_and_languages():
    rows = list(cases())
    assert len({r.id for r in rows}) == len(rows) == 86
    assert len({r.language for r in rows}) == 9
    assert all(len(r.inputs) == 3 for r in rows if r.family == "共同上游")


def test_reproducibility_and_accounting():
    a, b = p6.benchmark(), p6.benchmark()
    for key in ("suite", "outcomes", "hashes", "summary", "family", "language"):
        assert a[key] == b[key]
    assert a["semantic"]["status"] == "disabled"
    s = a["summary"]
    assert s["total"] == sum(s[k] for k in ("tp", "fp", "tn", "fn", "skipped"))
    assert s["skipped"] >= 1 and a["family"]["语法损坏"]["skipped"] == 1
    assert a["family"]["原样复制"]["tp"] >= 3 and a["family"]["共同上游"]["fp"] == 0
    assert a["family"]["原样复制"]["fpr"] is None
    assert s["f1"] == round(2 * s["tp"] / (2 * s["tp"] + s["fp"] + s["fn"]), 6)
    assert a["timing"]["median_ns"] <= a["timing"]["p95_ns"]
    assert s["coverage"] == round((s["total"] - s["skipped"]) / s["total"], 6)


def test_behavior_and_optional_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_CODE_MODEL", str(tmp_path))
    r = p6.benchmark(True)
    assert r["semantic"]["status"] == "unavailable"
    b = r["behavior"]
    for row in b["runs"][:2]:
        assert row["output"] == b["expected"] and len(row["samples_ns"]) == 8
    assert b["runs"][2]["mismatches"] == b["count"] and b["runs"][2]["median_ns"] is None


@pytest.mark.skipif(not (MODELS / "model_quantized.onnx").is_file(), reason="optional model absent")
def test_real_model():
    data = p6.invoke(True)
    assert data["status"] == "ok" and len(data["rows"]) == 3
    assert data["correct"] == sum(r["actual"] == r["target"] for r in data["rows"])


def test_api_lock_and_failure(client_db, monkeypatch):
    client, _ = client_db
    client.app.include_router(router)
    assert client.post(PATH).json()["summary"]["total"] == 86
    with p6.lock:
        assert client.post(PATH).status_code == 429

    def timeout(*args):
        raise subprocess.TimeoutExpired("runner", 25)

    monkeypatch.setattr(p6, "invoke", timeout)
    assert client.post(PATH).status_code == 503
    assert client.post(PATH).status_code == 503
    assert client.post(URL, files=FILES).json()["report"]["metrics"]["similarity"] == 1
