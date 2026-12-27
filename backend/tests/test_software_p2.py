import base64
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_software_comparison import FILES, URL, bundle
from test_software_comparison import client_db as client_db

from app.api.software_tools import router
from app.services.software_comparison import report_digest

MODELS = Path(__file__).resolve().parents[2] / ".local-tools/software-model"
KIT = URL + "/tools/verification-kit"


def unpack(api, report, folder):
    # Simulate integral floats passing through the browser JSON API.
    normalized = json.loads(
        json.dumps(report),
        parse_float=lambda n: int(float(n)) if float(n).is_integer() else float(n),
    )
    res = api.post(KIT, json=normalized)
    assert res.status_code == 200, res.text[:200]
    with ZipFile(io.BytesIO(base64.b64decode(res.json()["archive"]))) as kit:
        assert not any(name.endswith((".onnx", ".zip", ".c", ".ts")) for name in kit.namelist())
        kit.extractall(folder)


def verify(folder, files, expected, models=None):
    args = [sys.executable, "-I", "-B", "verify.py", "report.json"]
    for role, (_, data) in files.items():
        (folder / role).write_bytes(data)
        args.append(role)
    args += ["--expected", expected]
    if models:
        args += ["--models", str(models)]
    return subprocess.run(args, cwd=folder, capture_output=True, timeout=50)


def test_kit_tamper_and_recompute(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    files = {
        **FILES,
        "baseline": ("lib.zip", bundle({"base.c": b"int other(int x){return x-18;}"})),
    }
    report = client.post(URL, data={"advanced": True}, files=files).json()["report"]
    assert "semantic" not in report
    unpack(client, report, tmp_path)
    assert verify(tmp_path, files, report["sha256"]).returncode == 0
    assert verify(tmp_path, files, "0" * 64).returncode != 0
    assert verify(tmp_path, FILES, report["sha256"]).returncode != 0
    assert (
        verify(tmp_path, {**files, "right": ("b.c", b"changed")}, report["sha256"]).returncode != 0
    )
    report["metrics"]["remaining"] += 1
    assert client.post(KIT, json=report).status_code == 422
    report["sha256"] = report_digest(report)
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf8")
    assert verify(tmp_path, files, report["sha256"]).returncode != 0


def test_model_error_preserves_baseline(client_db, tmp_path, monkeypatch):
    client, _ = client_db
    monkeypatch.setenv("LEXFLOW_CODE_MODEL", str(tmp_path))
    (tmp_path / "model_quantized.onnx").write_bytes(b"broken")
    result = client.post(URL, files=FILES, data={"semantic": True}).json()
    assert (
        "error" in result["report"]["semantic"] and result["report"]["metrics"]["similarity"] == 1
    )
    assert result["explanation"]["cards"][-1]["id"] == "S14"


@pytest.mark.skipif(
    not (MODELS / "model_quantized.onnx").is_file(), reason="optional code model unavailable"
)
def test_real_model_replay(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    files = {
        "left": ("a.py", b"def total(x,y):\n    return x+y\n"),
        "right": ("b.ts", b"function plus(x:number,y:number){return x+y;}"),
    }
    result = client.post(URL, files=files, data={"case_id": 1, "semantic": True}).json()
    report = result["report"]
    assert report["semantic"]["pairs"][0]["left"] == ["a.py", 1]
    assert result["preview"][-1]["right"][0][0] == 1
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    unpack(client, report, tmp_path)
    for lang in ("python", "typescript"):
        source = MODELS.parent / "software-parsers" / ("tree_sitter_" + lang)
        if source.is_dir():
            shutil.copytree(source, tmp_path / "software-parsers" / source.name)
    replay = verify(tmp_path, files, report["sha256"], MODELS)
    assert replay.returncode == 0, replay.stdout
    excluded = client.post(
        URL, files={**files, "baseline": files["left"]}, data={"semantic": True}
    ).json()["report"]["semantic"]
    assert excluded["coverage"][0]["excluded"] == 1 and not excluded["pairs"]
