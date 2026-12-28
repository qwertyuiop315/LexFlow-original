import hashlib
import json
import wave
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.local_forensics import router
from app.database import Base, get_db
from app.services import forensic_runs as runs
from app.services.local_audio import AudioDetector, model_input, window_starts
from app.services.local_vision import VisionError
from tests.assets import (
    AIGC_WEIGHTS,
    PORTRAIT,
    PUBLIC,
    VISION_WEIGHTS,
    VOICE_SAMPLE,
    VOICE_WEIGHTS,
    needs_media,
    needs_weights,
)

SAMPLE = PUBLIC / VOICE_SAMPLE


def needs_voice(test):
    """要用真实语音样例和仿声检测权重。"""
    return needs_media(VOICE_SAMPLE)(needs_weights(*VOICE_WEIGHTS)(test))


def silence_wav(seconds=2):
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(bytes(16000 * seconds * 2))
    return buffer.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(
            models.Case(title="检测接口验收（虚构）", claimant="测试主体", employer="测试相对方")
        )
        db.commit()
    application = FastAPI()
    application.include_router(router)

    def database():
        with factory() as db:
            yield db

    application.dependency_overrides[get_db] = database
    with TestClient(application) as value:
        yield value
    engine.dispose()


def audio_run(client):
    response = client.post(
        "/vision/forensics/runs",
        files={"file": ("DF_E_2000027.flac", SAMPLE.read_bytes())},
        data={"kind": "audio"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_audio_window_contract_covers_tail_and_repeats_short_pcm():
    np.testing.assert_array_equal(
        model_input(np.asarray([1, 2, 3], dtype=np.float32), 8), [[1, 2, 3, 1, 2, 3, 1, 2]]
    )
    starts = window_starts(192000)
    assert starts[0] == 0 and starts[-1] + 64600 == 192000
    assert max(b - a for a, b in zip(starts, starts[1:], strict=False)) <= 32300


@needs_weights(*VOICE_WEIGHTS)
def test_silence_is_excluded_without_fake_authenticity_score(client):
    response = client.post(
        "/vision/forensics/runs",
        files={"file": ("静音.wav", silence_wav())},
        data={"kind": "audio"},
    )
    assert response.status_code == 201
    result = response.json()
    assert result["summary"]["band"] == "insufficient"
    assert result["summary"]["median"] is None
    assert result["summary"]["coverage"] == 0
    assert all(item["score"] is None for item in result["segments"])


@needs_voice
def test_real_audio_inference_is_repeatable_and_server_retains_original(client):
    first, second = audio_run(client), audio_run(client)
    assert first["segments"][0]["score"] is not None
    assert first["segments"] == second["segments"]
    assert first["source_sha256"] == hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    assert first["execution"] == "server_local_onnx_cpu"
    assert (
        client.get(f"/vision/forensics/runs/{first['id']}/original").content == SAMPLE.read_bytes()
    )


@needs_voice
def test_immutable_result_review_append_export_checksums_and_archive(client):
    result = audio_run(client)
    for decision in ["needs_more", "confirmed"]:
        response = client.post(
            f"/vision/forensics/runs/{result['id']}/reviews",
            json={
                "reviewer": "验收人员",
                "decision": decision,
                "note": "验收记录，需结合来源材料复核。",
            },
        )
        assert response.status_code == 201
    updated = client.get(f"/vision/forensics/runs/{result['id']}").json()
    assert len(updated["reviews"]) == 2
    assert updated["result_sha256"] == result["result_sha256"]
    assert updated["review_history_sha256"] != result["review_history_sha256"]
    package = client.get(f"/vision/forensics/runs/{result['id']}/report?format=zip")
    assert package.status_code == 200
    with ZipFile(BytesIO(package.content)) as archive:
        for line in archive.read("SHA256SUMS.txt").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
        assert archive.read("report.pdf").startswith(b"%PDF")
        assert archive.read("original/DF_E_2000027.flac") == SAMPLE.read_bytes()
    body = {"case_id": 1, "purpose": "真实性初筛", "synthetic_score": 0, "source_sha256": "0" * 64}
    first = client.post(f"/vision/forensics/runs/{result['id']}/archive", json=body)
    second = client.post(f"/vision/forensics/runs/{result['id']}/archive", json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["status"] == "pending_review"
    assert (
        client.post(
            f"/vision/forensics/runs/{result['id']}/archive",
            json={"case_id": 999, "purpose": "测试"},
        ).status_code
        == 404
    )


@needs_voice
def test_tampered_original_and_review_history_fail_closed(client):
    result = audio_run(client)
    directory = runs.run_dir(result["id"])
    (directory / "original.media").write_bytes(b"changed")
    assert client.get(f"/vision/forensics/runs/{result['id']}/report?format=zip").status_code == 409
    assert (
        client.post(
            f"/vision/forensics/runs/{result['id']}/archive", json={"case_id": 1, "purpose": "测试"}
        ).status_code
        == 409
    )
    (directory / "original.media").write_bytes(SAMPLE.read_bytes())
    client.post(
        f"/vision/forensics/runs/{result['id']}/reviews",
        json={"reviewer": "甲", "decision": "needs_more", "note": "第一条"},
    )
    client.post(
        f"/vision/forensics/runs/{result['id']}/reviews",
        json={"reviewer": "乙", "decision": "confirmed", "note": "第二条"},
    )
    path = directory / "reviews.json"
    reviews = json.loads(path.read_text(encoding="utf-8"))
    reviews[0]["note"] = "edited"
    path.write_bytes(runs.canonical(reviews))
    assert client.get(f"/vision/forensics/runs/{result['id']}").status_code == 409


def saved_run(monkeypatch, tmp_path, state):
    """A run on disk, without needing any model installed."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    run = runs.start_run(b"original", "a.flac", "audio")
    if state != "running":
        value = {
            key: run[key]
            for key in run
            if key not in {"result_sha256", "reviews", "review_history_sha256"}
        }
        runs._persist_run(runs.run_dir(run["id"]), {**value, "state": state})
        runs._run_lock.release()
    return run["id"], runs.run_dir(run["id"])


def test_a_finished_run_is_deleted_with_its_original(client, monkeypatch, tmp_path):
    run_id, directory = saved_run(monkeypatch, tmp_path, "complete")
    assert client.delete(f"/vision/forensics/runs/{run_id}").status_code == 204
    assert not directory.exists()
    assert client.delete(f"/vision/forensics/runs/{run_id}").status_code == 404


def test_a_run_still_being_analysed_is_deleted_when_it_ends(client, monkeypatch, tmp_path):
    run_id, directory = saved_run(monkeypatch, tmp_path, "running")
    assert client.delete(f"/vision/forensics/runs/{run_id}").status_code == 204
    assert (directory / "original.media").exists(), "the analysis is still reading it"
    runs.finish_run(run_id)
    assert not directory.exists()


def test_a_deletion_interrupted_by_a_restart_is_finished_on_startup(monkeypatch, tmp_path):
    _, directory = saved_run(monkeypatch, tmp_path, "failed")
    (directory / runs.DISCARD).touch()
    runs.recover_interrupted_runs()
    assert not directory.exists()


@needs_voice
def test_a_run_archived_to_a_case_is_kept(client):
    result = audio_run(client)
    client.post(
        f"/vision/forensics/runs/{result['id']}/archive", json={"case_id": 1, "purpose": "测试"}
    )
    assert client.delete(f"/vision/forensics/runs/{result['id']}").status_code == 409
    assert client.get(f"/vision/forensics/runs/{result['id']}/original").status_code == 200


@needs_voice
def test_simultaneous_archives_return_one_evidence_artifact(client):
    result = audio_run(client)

    def submit(_):
        response = client.post(
            f"/vision/forensics/runs/{result['id']}/archive",
            json={"case_id": 1, "purpose": "真实性初筛"},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    with ThreadPoolExecutor(max_workers=4) as workers:
        ids = list(workers.map(submit, range(8)))
    assert len(set(ids)) == 1


@needs_voice
def test_restart_recovers_interrupted_work_without_promoting_a_conclusion(client):
    result = audio_run(client)
    directory = runs.run_dir(result["id"])
    interrupted = {
        key: result[key]
        for key in ["id", "kind", "filename", "created", "source_sha256", "execution", "size"]
    }
    interrupted.update(state="running", complete=False)
    runs.atomic_json(
        directory / "result.json",
        {
            "result": interrupted,
            "result_sha256": hashlib.sha256(runs.canonical(interrupted)).hexdigest(),
        },
    )
    runs.recover_interrupted_runs()
    recovered = client.get(f"/vision/forensics/runs/{result['id']}").json()
    assert recovered["state"] == "failed" and not recovered["complete"]
    assert "summary" not in recovered
    assert (directory / "original.media").read_bytes() == SAMPLE.read_bytes()
    assert (
        client.post(
            f"/vision/forensics/runs/{result['id']}/archive", json={"case_id": 1, "purpose": "测试"}
        ).status_code
        == 409
    )


@needs_voice
def test_invalid_media_origin_ids_and_blank_reviews_are_rejected(client):
    assert client.get("/vision/forensics/runs/not-a-uuid").status_code == 422
    assert (
        client.post(
            "/vision/forensics/runs",
            files={"file": ("a.wav", b"#EXTM3U\nhttps://invalid.example/")},
            data={"kind": "audio"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/vision/forensics/runs",
            files={"file": ("a.wav", b"x")},
            data={"kind": "audio"},
            headers={"Origin": "https://untrusted.example"},
        ).status_code
        == 403
    )
    result = audio_run(client)
    assert (
        client.post(
            f"/vision/forensics/runs/{result['id']}/reviews",
            json={"reviewer": " ", "decision": "confirmed", "note": " "},
        ).status_code
        == 422
    )
    assert any(
        row["state"] == "failed" for row in client.get("/vision/forensics/runs?kind=audio").json()
    )


@needs_voice
def test_background_api_acknowledges_saved_original_and_finishes_real_audio(client):
    response = client.post(
        "/vision/forensics/runs",
        files={"file": ("DF_E_2000027.flac", SAMPLE.read_bytes())},
        data={"kind": "audio", "background": "true"},
    )
    assert response.status_code == 202
    pending = response.json()
    assert pending["state"] == "running" and not pending["complete"] and "summary" not in pending
    assert pending["progress"]["stage"] == "queued"
    completed = client.get(f"/vision/forensics/runs/{pending['id']}").json()
    assert completed["state"] == "complete" and completed["progress"]["stage"] == "complete"
    assert completed["source_sha256"] == pending["source_sha256"]
    assert (
        client.get(f"/vision/forensics/runs/{pending['id']}/original").content
        == SAMPLE.read_bytes()
    )


def test_audio_weight_tamper_and_concurrent_model_use_are_rejected():
    detector = AudioDetector()
    detector.manifest["sha256"] = "0" * 64
    with pytest.raises(VisionError) as error:
        detector.analyze(silence_wav())
    assert error.value.status == 503
    detector.lock.acquire()
    try:
        with pytest.raises(VisionError) as error:
            detector.analyze(silence_wav())
        assert error.value.status == 429
    finally:
        detector.lock.release()


@needs_weights(*AIGC_WEIGHTS, *VISION_WEIGHTS)
@pytest.mark.parametrize("engine", ["general", "community", "face"])
def test_visual_server_pipeline_and_face_applicability(client, engine):
    buffer = BytesIO()
    Image.new("RGB", (640, 360), (100, 130, 170)).save(buffer, "PNG")
    response = client.post(
        "/vision/forensics/runs",
        files={"file": ("无人物场景.png", buffer.getvalue())},
        data={"kind": "image", "engine": engine, "frames": "6"},
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["source_sha256"] == hashlib.sha256(buffer.getvalue()).hexdigest()
    assert result["sampling"]["requested"] == 1
    assert result["sampling"]["completed"] + result["sampling"]["excluded"] == 1
    if engine == "face":
        assert result["summary"]["band"] == "insufficient"
        assert result["summary"]["median"] is None
        assert not result["frames"] and len(result["excluded_samples"]) == 1
    else:
        assert len(result["frames"]) == 1
        assert 0 <= result["frames"][0]["synthetic_score"] <= 1
    assert client.get(f"/vision/forensics/runs/{result['id']}/report?format=pdf").status_code == 200


@needs_weights(*AIGC_WEIGHTS, *VISION_WEIGHTS)
@needs_media(PORTRAIT)
def test_face_locator_resizes_large_portraits_and_retains_mapped_crops(client):
    path = PUBLIC / PORTRAIT
    response = client.post(
        "/vision/forensics/runs",
        files={"file": (path.name, path.read_bytes())},
        data={"kind": "image", "engine": "face"},
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert len(result["frames"]) == 1
    frame = result["frames"][0]
    assert frame["width"] == frame["height"] == 1024
    assert frame["faces"] and result["face_model"]["max_side"] == 640
    for face in frame["faces"]:
        left, top, right, bottom = face["box"]
        assert 0 <= left < right <= 1024 and 0 <= top < bottom <= 1024
        assert right - left >= 48 and bottom - top >= 48
        assert face["frame_sha256"] != frame["original_frame_sha256"]
        assert face["detection_confidence"] >= 0.8
