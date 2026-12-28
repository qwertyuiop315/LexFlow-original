"""Pretrained image classifiers; never read benchmark labels when scoring pixels."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from io import BytesIO
from pathlib import Path

from .local_vision import VisionError

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "aigc"


class AIGCDetector:
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions = {}
        self.processors = {}
        self.manifest = json.loads((MODEL_DIR / "manifest.json").read_text(encoding="utf-8"))

    def status(self):
        from .aigc_comparison import verification_model

        return {
            "engines": [
                {
                    "id": key,
                    **model,
                    "ready": key in self.sessions,
                    "bytes": (MODEL_DIR / model["file"]).stat().st_size
                    if (MODEL_DIR / model["file"]).exists()
                    else 0,
                    "model_input": [
                        1,
                        3,
                        model.get("input_size", 224),
                        model.get("input_size", 224),
                    ],
                }
                for key, model in self.manifest.items()
            ]
            + [
                {
                    **verification_model(self.manifest),
                    "ready": all(key in self.sessions for key in ("general", "community")),
                    "bytes": sum(
                        (MODEL_DIR / self.manifest[key]["file"]).stat().st_size
                        if (MODEL_DIR / self.manifest[key]["file"]).exists()
                        else 0
                        for key in ("general", "community")
                    ),
                }
            ],
            "execution": "local_onnx_cpu",
            "accuracy": "not_validated_on_user_content",
        }

    def _load(self, engine):
        if engine in self.sessions:
            return self.sessions[engine]
        import numpy as np
        import onnxruntime as ort

        model = self.manifest[engine]
        file = MODEL_DIR / model["file"]
        if not file.is_file():
            raise VisionError("本地 AI 检测权重尚未下载。", 503)
        if hashlib.sha256(file.read_bytes()).hexdigest() != model["sha256"]:
            raise VisionError("AI 检测权重完整性校验失败。", 503)
        config = json.loads((MODEL_DIR / model["config"]).read_text(encoding="utf-8"))
        if model.get("output_kind", "softmax") == "sigmoid":
            if config.get("num_labels") != 1 or model.get("positive_label") != "fake":
                raise VisionError("检测模型单 logit 映射不一致。", 503)
        elif config["id2label"][str(model["fake_index"])].lower() not in {"fake", "deepfake", "ai"}:
            raise VisionError("检测模型标签映射不一致。", 503)
        processor_file = MODEL_DIR / model.get("preprocessor", "preprocessor_config.json")
        if (
            model.get("preprocessor_sha256")
            and hashlib.sha256(processor_file.read_bytes()).hexdigest()
            != model["preprocessor_sha256"]
        ):
            raise VisionError("图像预处理配置完整性校验失败。", 503)
        processor = json.loads(processor_file.read_text(encoding="utf-8"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        session = ort.InferenceSession(
            str(file), sess_options=options, providers=["CPUExecutionProvider"]
        )
        size = model.get("input_size", 224)
        session.run(
            None, {session.get_inputs()[0].name: np.zeros((1, 3, size, size), dtype=np.float32)}
        )
        self.processors[engine] = processor
        self.sessions[engine] = session
        return session

    def prepare(self, engine):
        with self.lock:
            start = time.perf_counter()
            self._load(engine)
            return {
                "engine": engine,
                "ready": True,
                "prepare_ms": round((time.perf_counter() - start) * 1000, 2),
                "model": self.manifest[engine],
            }

    def score(self, engine: str, data: bytes):
        if not self.lock.acquire(blocking=False):
            raise VisionError("另一个内容分析任务正在推理，请稍后重试。", 429)
        try:
            from PIL import Image, UnidentifiedImageError

            from .aigc_preprocessing import prepare_pixels, synthetic_score

            session = self._load(engine)
            started = time.perf_counter()
            try:
                with Image.open(BytesIO(data)) as image:
                    if (
                        image.format not in {"JPEG", "PNG", "WEBP"}
                        or max(image.size) > 1600
                        or min(image.size) < 32
                    ):
                        raise ValueError("Unsupported size or encoding")
                    width, height = image.size
                    tensor = prepare_pixels(image, self.processors[engine])
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise VisionError("仅接受边长 32–1600 像素的 JPEG、PNG 或 WebP 帧。", 422) from exc
            logits = session.run(None, {session.get_inputs()[0].name: tensor})[0][0]
            model = self.manifest[engine]
            try:
                score = synthetic_score(
                    logits, model.get("output_kind", "softmax"), model.get("fake_index", 0)
                )
            except ValueError as exc:
                raise VisionError("模型输出异常，未生成结论。", 503) from exc
            return {
                "engine": engine,
                "synthetic_score": round(score, 6),
                "band": "high" if score >= 0.8 else "low" if score <= 0.2 else "uncertain",
                "width": width,
                "height": height,
                "frame_sha256": hashlib.sha256(data).hexdigest(),
                "processing_ms": round((time.perf_counter() - started) * 1000, 2),
                "model_sha256": self.manifest[engine]["sha256"],
                "interpretation": "uncalibrated_model_score_not_authenticity_probability",
            }
        finally:
            self.lock.release()


# Lazy construction keeps non-vision cloud deployments independent of local weight files.
_detector = None
_creation_lock = threading.Lock()


def detector() -> AIGCDetector:
    global _detector
    with _creation_lock:
        if _detector is None:
            _detector = AIGCDetector()
        return _detector
