import hashlib
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api import origin_records as records
from app.api import origin_report
from app.api.ai_origin import Start


def test_only_server_owned_scores():
    with pytest.raises(ValidationError):
        Start(operation_id=uuid4(), record_id=uuid4(), record={"points": []})


def test_record_read_and_tamper(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    rid = str(uuid4())
    directory = records.runs.run_dir(rid)
    directory.mkdir(parents=True)
    result = {
        "id": rid,
        "complete": True,
        "state": "complete",
        "kind": "image",
        "source_sha256": hashlib.sha256(b"image").hexdigest(),
        "model": {"id": "verify"},
        "created": "2026-12-16",
        "duration": 0,
        "summary": {},
        "limitations": [],
        "frames": [
            {
                "time": 0,
                "index": 0,
                "model_scores": {"general": 0.1, "community": 0.9},
                "thumbnail": "data:image/jpeg;base64,...",
                "frame_sha256": "a" * 64,
                "band": "uncertain",
            }
        ],
    }
    records.runs._persist_run(directory, result)
    row, _ = records.read_record(None, None, rid)
    projection = records.project(row)
    assert "thumbnail" not in projection["points"][0]
    assert projection["points"][0]["scores"] == result["frames"][0]["model_scores"]
    monkeypatch.setattr(records, "permitted", lambda db, case: set())
    with pytest.raises(HTTPException) as err:
        records.read_record(None, 2, rid)
    assert err.value.status_code == 404
    (directory / "result.json").write_text("{}")
    with pytest.raises(HTTPException) as err:
        records.read_record(None, None, rid)
    assert err.value.status_code == 409


def test_export_escapes_fields():
    payload = "<script>alert(1)</script>"
    html = origin_report.render(
        {
            "card": {"observation": payload},
            "metadata": [],
            "software": [["Encoder", payload]],
            "engine": "test",
            "elapsed_ms": 1,
            "run_id": "test",
        }
    )
    assert payload not in html and "&lt;script&gt;" in html and "default-src 'none'" in html
