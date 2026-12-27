import base64
import json
from io import BytesIO
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
pytest.importorskip("onnxruntime")
from app.services.aigc_detector import MODEL_DIR, AIGCDetector
from app.services.aigc_preprocessing import prepare_pixels, synthetic_score
from app.services.local_vision import VisionError


@pytest.mark.parametrize("logit,expected", [(-1000, 0.0), (0, 0.5), (1000, 1.0)])
def test_sigmoid_is_finite_native_float(logit, expected):
    score = synthetic_score(np.asarray([logit], dtype=np.float32), "sigmoid")
    assert type(score) is float
    assert score == expected
    assert json.loads(json.dumps({"score": score}))["score"] == expected


def test_softmax_keeps_explicit_label_mapping():
    logits = np.asarray([-1, 1], dtype=np.float32)
    assert synthetic_score(logits, "softmax", 0) == pytest.approx(0.1192029)
    assert synthetic_score(logits, "softmax", 1) == pytest.approx(0.8807971)
    with pytest.raises(ValueError):
        synthetic_score(logits, "sigmoid")
    with pytest.raises(ValueError):
        synthetic_score(np.asarray([float("nan")]), "sigmoid")


@pytest.mark.parametrize("size", [(440, 440), (780, 440), (440, 780)])
def test_community_processor_color_shape_and_center_crop(size):
    if not (MODEL_DIR / "community/preprocessor_config.json").exists():
        pytest.skip("Candidate processor not installed")
    config = json.loads((MODEL_DIR / "community/preprocessor_config.json").read_text())
    image = Image.new("RGB", size, (255, 128, 0))
    pixels = prepare_pixels(image, config)
    assert pixels.shape == (1, 3, 384, 384)
    assert pixels.dtype == np.float32
    assert pixels.flags.c_contiguous
    expected = (np.asarray([1, 128 / 255, 0]) - config["image_mean"]) / config["image_std"]
    np.testing.assert_allclose(pixels[0, :, 50, 50], expected, atol=1e-6)
    border = Image.new("RGB", size, (0, 0, 0))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(border)
    draw.rectangle(
        (size[0] // 2 - 20, size[1] // 2 - 20, size[0] // 2 + 20, size[1] // 2 + 20),
        fill=(255, 255, 255),
    )
    transformed = prepare_pixels(border, config)
    assert transformed[0, 0, 192, 192] > transformed[0, 0, 0, 0]


@pytest.fixture(scope="module")
def detector():
    detector = AIGCDetector()
    if not all((MODEL_DIR / m["file"]).exists() for m in detector.manifest.values()):
        pytest.skip("Local vision models not installed")
    return detector


@pytest.mark.parametrize("engine", ["general", "face"])
def test_active_model_contract_and_repeatability(detector, engine):
    stream = BytesIO()
    Image.new("RGB", (640, 360), (100, 130, 170)).save(stream, "JPEG", quality=92)
    first = detector.score(engine, stream.getvalue())
    second = detector.score(engine, stream.getvalue())
    assert first["synthetic_score"] == second["synthetic_score"]
    assert 0 <= first["synthetic_score"] <= 1
    assert first["model_sha256"] == detector.manifest[engine]["sha256"]
    assert first["width"] == 640 and first["height"] == 360
    assert first["interpretation"] == "uncalibrated_model_score_not_authenticity_probability"
    assert len(first["frame_sha256"]) == 64
    json.dumps(first)


def test_busy_bad_image_and_weight_tamper_fail_closed(detector):
    detector.lock.acquire()
    try:
        with pytest.raises(VisionError) as error:
            detector.score("general", b"invalid")
        assert error.value.status == 429
    finally:
        detector.lock.release()
    with pytest.raises(VisionError) as error:
        detector.score("general", b"invalid")
    assert error.value.status == 422
    tampered = AIGCDetector()
    tampered.manifest["general"]["sha256"] = "0" * 64
    with pytest.raises(VisionError) as error:
        tampered.prepare("general")
    assert error.value.status == 503


def test_original_sampler_matches_frozen_scores(detector):
    from app.services.aigc_sampling import sample_original

    root = Path(__file__).resolve().parents[2]
    if not (root / "artifacts/aigc-revision/split.json").is_file():
        pytest.skip("Upstream frozen benchmark artifacts are not distributed in this repository")
    split = json.loads((root / "artifacts/aigc-revision/split.json").read_text())
    row = next(r for r in split["rows"] if r["id"] == "gb-veo3-1-01")
    data = (root / "frontend/public" / row["original"].lstrip("/")).read_bytes()
    sampled = sample_original(data, 6)
    assert sampled["original_sha256"] == row["sha256"]
    assert sampled["decoder"] == "opencv-original-v1"
    assert len(sampled["frames"]) == 6
    reference = json.loads(
        (root / f"artifacts/aigc-revision/siglip-{row['split']}-original.json").read_text()
    )
    expected = next(r for r in reference["results"] if r["id"] == row["id"])
    scores = [
        detector.score("general", base64.b64decode(f["jpeg"].split(",")[1]))["synthetic_score"]
        for f in sampled["frames"]
    ]
    np.testing.assert_allclose(scores, expected["scores"], atol=1e-6, rtol=0)
    with pytest.raises(VisionError):
        sample_original(b"#EXTM3U\nhttps://invalid.example/video.mp4", 6)


def test_sampling_api_guards_and_query_parsing(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.local_vision import router

    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    application = FastAPI()
    application.include_router(router)
    with TestClient(application) as client:
        assert (
            client.post("/vision/aigc/sample-video?frames=5", content=b"invalid").status_code == 422
        )
        valid_query = client.post("/vision/aigc/sample-video?frames=6", content=b"invalid")
        assert valid_query.status_code == 422
        assert "detail" in valid_query.json() and isinstance(valid_query.json()["detail"], str)
        assert (
            client.post(
                "/vision/aigc/sample-video?frames=6",
                content=b"x",
                headers={"Origin": "https://untrusted.example"},
            ).status_code
            == 403
        )


def test_current_catalog_original_video_runs_both_engines(detector):
    """Exercise shipped media without depending on unpublished benchmark records."""
    import hashlib

    from app.services.aigc_sampling import sample_original

    root = Path(__file__).resolve().parents[2]
    catalog = json.loads((root / "frontend/lib/aigc-frontier.json").read_text(encoding="utf-8"))
    row = next(item for item in catalog if item["id"] == "gb-veo3-1-01")
    data = (root / "frontend/public" / row["original"].lstrip("/")).read_bytes()
    sampled = sample_original(data, 6)
    assert sampled["original_sha256"] == hashlib.sha256(data).hexdigest() == row["sha256"]
    assert len(sampled["frames"]) == 6
    image = base64.b64decode(sampled["frames"][0]["jpeg"].split(",")[1])
    for engine in ("general", "face"):
        result = detector.score(engine, image)
        assert 0 <= result["synthetic_score"] <= 1
        assert result["frame_sha256"] == hashlib.sha256(image).hexdigest()
        assert result["model_sha256"] == detector.manifest[engine]["sha256"]
