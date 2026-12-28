import shutil
from io import BytesIO

from PIL import Image

from app.services import local_vision as module
from tests.assets import VISION_WEIGHTS, needs_weights


@needs_weights(*VISION_WEIGHTS)
def test_real_detectors_load_from_unicode_directory(tmp_path, monkeypatch):
    directory = tmp_path / "中文模型路径"
    directory.mkdir()
    for filename in ("manifest.json", "yolox_nano.onnx", "face_detection_yunet_2023mar.onnx"):
        shutil.copyfile(module.MODEL_DIR / filename, directory / filename)
    monkeypatch.setattr(module, "MODEL_DIR", directory)
    engine = module.LocalVision()
    session = engine.new_session()
    assert session["ready"] is True
    buffer = BytesIO()
    Image.new("RGB", (320, 320), "white").save(buffer, format="JPEG")
    result = engine.frame(
        session["session_id"], buffer.getvalue(), 0, 0, "combined", 0.4, 0.75, 0.4
    )
    assert result["width"] == 320
    assert result["sequence"] == 0
    engine.close_session(session["session_id"])
    assert engine.status()["active_sessions"] == 0
