import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.ai_legal_workbench import router as legal_router
from app.api.local_vision import require_local
from app.api.video_comparison import router
from app.database import Base, get_db
from app.services import video_comparison as comparison
from app.services.aigc_sampling import sample_original
from app.services.forensic_runs import read_json
from app.services.local_vision import VisionError
from tests.assets import MIRRORED_VIDEO, PUBLIC, ROCKET_VIDEO, needs_media

needs_videos = needs_media(ROCKET_VIDEO, MIRRORED_VIDEO)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    app = FastAPI()
    app.include_router(router)
    app.include_router(legal_router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_local] = lambda: None
    with TestClient(app) as client:
        yield client, db
    db.close()
    engine.dispose()


def files(target):
    source = (PUBLIC / "open-source-forensics/videohash/rocket.webm").read_bytes()
    suspect = (PUBLIC / target).read_bytes()
    return [
        ("source", ("rocket.webm", source, "video/webm")),
        ("suspects", ("suspect.webm", suspect, "video/webm")),
    ]


@needs_videos
@pytest.mark.parametrize(
    "path",
    [
        "open-source-forensics/videohash/rocket.webm",
        "open-source-forensics/derived/rights-mirror-crop.webm",
    ],
)
def test_vfr_duration_uses_actual_monotone_timestamps(path):
    data = (PUBLIC / path).read_bytes()
    sampled = sample_original(data, 6)
    assert sampled["fps_source"] == "decoded_timestamps"
    assert sampled["duration"] > (13 if "rocket" in path else 4.9)
    assert all(0 <= frame["time"] < sampled["duration"] for frame in sampled["frames"])
    assert [frame["time"] for frame in sampled["frames"]] == sorted(
        frame["time"] for frame in sampled["frames"]
    )
    assert sampled["original_sha256"] == hashlib.sha256(data).hexdigest()


@needs_videos
def test_real_mirror_correspondence_exports_archives_and_legal_report(client, tmp_path):
    client, db = client
    response = client.post(
        "/vision/comparisons/runs",
        files=files("open-source-forensics/derived/rights-mirror-crop.webm"),
        data={"samples": "96"},
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    result = client.get(f"/vision/comparisons/runs/{run_id}").json()
    assert result["state"] == "complete", result
    item = result["comparisons"][0]
    assert item["matched_samples"] >= 80 and 0.7 <= item["suspect_coverage_estimate"] <= 1
    assert any("镜像" in pair["transform"] for pair in item["pairs"])
    assert all(
        0 <= s["suspect_start"] < s["suspect_end"] <= result["suspects"][0]["duration"]
        for s in item["segments"]
    )
    downloaded = client.get(f"/vision/comparisons/runs/{run_id}/download?format=zip")
    with ZipFile(BytesIO(downloaded.content)) as bundle:
        assert bundle.testzip() is None
        assert (
            hashlib.sha256(bundle.read("originals/source.media")).hexdigest()
            == result["source"]["sha256"]
        )
    case_id = client.post("/legal-workbench/cases/cn-shanghai-ai-face-copyright/open").json()[
        "case_id"
    ]
    archived = client.post(f"/vision/comparisons/runs/{run_id}/archive", json={"case_id": case_id})
    assert archived.status_code == 201, archived.text
    assert (
        client.post(f"/vision/comparisons/runs/{run_id}/archive", json={"case_id": case_id}).json()[
            "id"
        ]
        == archived.json()["id"]
    )
    assert db.query(models.EvidenceArtifact).count() == 1
    legal = client.post(
        "/legal-workbench/documents",
        json={
            "reference_case_id": "cn-shanghai-ai-face-copyright",
            "template_id": "risk-analysis",
            "comparison_run_id": run_id,
            "rights_status": "owned",
            "matter_case_id": case_id,
        },
    )
    assert legal.status_code == 201, legal.text
    report = legal.json()["report"]
    text = json.dumps(report, ensure_ascii=False)
    assert result["source"]["sha256"] in text and result["result_sha256"] in text
    assert (
        "1326" in text
        and "7500" in text
        and "第3、10、24、52" in text
        and "视觉相似时段覆盖估计" in text
    )
    assert report["technical_records"][0]["id"] == run_id
    for format in ["pdf", "docx"]:
        response = client.get(f"/legal-workbench/documents/{report['id']}/download?format={format}")
        assert response.status_code == 200 and len(response.content) > 1000
        if format == "pdf":
            assert response.content.startswith(b"%PDF")
        else:
            with ZipFile(BytesIO(response.content)) as bundle:
                assert "楷体" in bundle.read("word/styles.xml").decode()
    path = comparison.directory(run_id) / "source.media"
    path.write_bytes(b"changed")
    assert client.get(f"/vision/comparisons/runs/{run_id}/download?format=zip").status_code == 409
    assert (
        client.post(
            "/legal-workbench/documents",
            json={
                "reference_case_id": "cn-shanghai-ai-face-copyright",
                "template_id": "risk-analysis",
                "comparison_run_id": run_id,
            },
        ).status_code
        == 409
    )


@needs_videos
def test_unrelated_content_has_no_corresponding_frames(client):
    client, db = client
    response = client.post(
        "/vision/comparisons/runs", files=files("aigc-showcase/originals/cog-07.mp4")
    )
    result = client.get(f"/vision/comparisons/runs/{response.json()['id']}").json()
    assert result["state"] == "complete"
    assert result["comparisons"][0]["matched_samples"] == 0
    assert result["comparisons"][0]["suspect_coverage_estimate"] == 0


def test_bad_time_ranges_and_broken_files_are_not_reported_as_matches(client):
    client, db = client
    with pytest.raises(VisionError):
        comparison.union_seconds([(5, 1)])
    response = client.post(
        "/vision/comparisons/runs",
        files=[("source", ("broken.mp4", b"invalid")), ("suspects", ("broken.mp4", b"invalid"))],
    )
    result = client.get(f"/vision/comparisons/runs/{response.json()['id']}").json()
    assert result["state"] == "failed" and not result["comparisons"]
    assert (
        client.get(f"/vision/comparisons/runs/{result['id']}/download?format=zip").status_code
        == 409
    )


def test_windows_transient_read_lock_retries_but_invalid_json_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "record.json"
    path.write_text('{"state":"running"}', encoding="utf-8")
    original = Path.read_text
    calls = []

    def interrupted(self, *args, **kwargs):
        if self == path and not calls:
            calls.append(1)
            raise PermissionError("sharing violation")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", interrupted)
    assert read_json(path) == {"state": "running"} and calls == [1]
    path.write_text('{"broken":', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        read_json(path)
