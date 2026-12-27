import base64
import hashlib
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.services import forensic_runs as runs
from app.services.aigc_comparison import agreement_band, comparison_summary, verification_model
from app.services.aigc_detector import detector
from app.services.aigc_sampling import decode
from app.services.local_vision import VisionError
from tests.assets import AIGC_WEIGHTS, DRAMA_VIDEO, PUBLIC, needs_media, needs_weights


@pytest.mark.parametrize(
    "scores,expected",
    [
        ({"general": 0.99, "community": 0.01}, "uncertain"),
        ({"general": 0.01, "community": 0.99}, "uncertain"),
        ({"general": 0.99, "community": 0.5}, "uncertain"),
        ({"general": 0.8, "community": 0.8}, "high"),
        ({"general": 0.2, "community": 0.2}, "low"),
    ],
)
def test_opposed_models_cannot_be_promoted_by_an_average(scores, expected):
    assert agreement_band(scores) == expected


def test_one_conflicting_sample_requires_review_even_with_a_high_primary_median():
    pairs = [(1, 1), (1, 1), (1, 0)]
    frames = [
        {
            "band": agreement_band({"general": g, "community": c}),
            "model_scores": {"general": g, "community": c},
        }
        for g, c in pairs
    ]
    result = comparison_summary(frames)
    assert result["models"]["general"]["median"] == 1
    assert result["band"] == "uncertain" and result["opposed_samples"] == 1
    assert result["agreement_samples"] == 2


@needs_weights(*AIGC_WEIGHTS)
def test_job_reserves_slot_retains_original_and_persists_real_stages(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    stream = BytesIO()
    Image.new("RGB", (640, 360), (100, 130, 170)).save(stream, "JPEG", quality=92)
    data = stream.getvalue()
    pending = runs.start_run(data, "progress.jpg", "image", "verify")
    assert pending["state"] == "running" and not pending["complete"] and "summary" not in pending
    assert (runs.run_dir(pending["id"]) / "original.media").read_bytes() == data
    with pytest.raises(VisionError) as error:
        runs.start_run(data, "parallel.jpg", "image")
    assert error.value.status == 429
    snapshots = []
    original = runs._persist_run

    def capture(directory, value):
        original(directory, value)
        snapshots.append(runs.get_run(directory.name))

    monkeypatch.setattr(runs, "_persist_run", capture)
    result = runs.finish_run(pending["id"], "verify", raise_errors=True)
    assert result["state"] == "complete" and result["cross_check"]["samples"] == 1
    assert {value["progress"]["stage"] for value in snapshots} >= {
        "model",
        "decode",
        "inference",
        "save",
        "complete",
    }
    inference = [value for value in snapshots if value["progress"]["stage"] == "inference"]
    assert [value["progress"]["completed"] for value in inference] == [0, 1]
    assert all(not value["complete"] and "summary" not in value for value in snapshots[:-1])
    assert result["model"]["sha256"] == verification_model(detector().manifest)["sha256"]
    assert (
        result["frames"][0]["component_model_hashes"]["community"]
        == detector().manifest["community"]["sha256"]
    )


def test_failed_background_job_releases_slot_without_fabricating_result(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    pending = runs.start_run(b"invalid-image", "invalid.jpg", "image")
    assert runs.finish_run(pending["id"], "general") is None
    failed = runs.get_run(pending["id"])
    assert failed["state"] == "failed" and not failed["complete"] and "summary" not in failed
    assert failed["progress"]["stage"] == "failed"
    assert runs._run_lock.acquire(blocking=False)
    runs._run_lock.release()


def test_progress_reader_sharing_violation_does_not_destroy_saved_result(tmp_path, monkeypatch):
    target = tmp_path / "result.json"
    original = Path.replace
    attempts = []

    def briefly_locked(path, destination):
        attempts.append(destination)
        if len(attempts) == 1:
            raise PermissionError("simulated Windows read handle")
        return original(path, destination)

    monkeypatch.setattr(Path, "replace", briefly_locked)
    runs.atomic_json(target, {"state": "running"})
    assert target.read_bytes() == runs.canonical({"state": "running"})
    assert len(attempts) == 2


@needs_media(DRAMA_VIDEO)
def test_fast_sampling_keeps_the_old_read_pipeline_pixels_and_timestamps():
    import cv2

    source = PUBLIC / DRAMA_VIDEO
    sampled = decode(str(source), 6)
    cap = cv2.VideoCapture(str(source), cv2.CAP_FFMPEG)
    expected = []
    selected = {frame["index"] for frame in sampled["frames"]}
    try:
        for index in range(sampled["total_frames"]):
            ok, frame = cap.read()
            assert ok
            if index not in selected:
                continue
            ratio = min(1, 1280 / max(frame.shape[:2]))
            frame = cv2.resize(
                frame, (max(32, int(frame.shape[1] * ratio)), max(32, int(frame.shape[0] * ratio)))
            )
            jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
            expected.append(
                (hashlib.sha256(jpeg).hexdigest(), cap.get(cv2.CAP_PROP_POS_MSEC) / 1000)
            )
    finally:
        cap.release()
    actual = [
        (hashlib.sha256(base64.b64decode(frame["jpeg"].split(",")[1])).hexdigest(), frame["time"])
        for frame in sampled["frames"]
    ]
    assert actual == expected
