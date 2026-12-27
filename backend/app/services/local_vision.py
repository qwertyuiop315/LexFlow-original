"""Local-only inference. YOLOX decoding follows Megvii's Apache-2.0 ONNX demo."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from collections import OrderedDict
from io import BytesIO
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "vision"
MODEL_FILES = (
    ("YOLOX-Nano", "yolox_nano.onnx", "Apache-2.0", "COCO / 80 classes"),
    ("YuNet", "face_detection_yunet_2023mar.onnx", "MIT", "WIDER FACE / face"),
)
COCO_NAMES = (
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "airplane",
    "bus",
    "train",
    "truck",
    "boat",
    "traffic light",
    "fire hydrant",
    "stop sign",
    "parking meter",
    "bench",
    "bird",
    "cat",
    "dog",
    "horse",
    "sheep",
    "cow",
    "elephant",
    "bear",
    "zebra",
    "giraffe",
    "backpack",
    "umbrella",
    "handbag",
    "tie",
    "suitcase",
    "frisbee",
    "skis",
    "snowboard",
    "sports ball",
    "kite",
    "baseball bat",
    "baseball glove",
    "skateboard",
    "surfboard",
    "tennis racket",
    "bottle",
    "wine glass",
    "cup",
    "fork",
    "knife",
    "spoon",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
    "chair",
    "couch",
    "potted plant",
    "bed",
    "dining table",
    "toilet",
    "tv",
    "laptop",
    "mouse",
    "remote",
    "keyboard",
    "cell phone",
    "microwave",
    "oven",
    "toaster",
    "sink",
    "refrigerator",
    "book",
    "clock",
    "vase",
    "scissors",
    "teddy bear",
    "hair drier",
    "toothbrush",
)
LABELS_ZH = {
    "person": "人物",
    "face": "人脸",
    "car": "汽车",
    "bicycle": "自行车",
    "motorcycle": "摩托车",
    "bus": "巴士",
    "truck": "货车",
    "boat": "船",
    "backpack": "背包",
    "handbag": "手提包",
    "bottle": "瓶子",
    "cup": "杯子",
    "chair": "椅子",
    "couch": "沙发",
    "tv": "屏幕",
    "laptop": "笔记本电脑",
    "cell phone": "手机",
    "book": "书",
    "clock": "时钟",
    "tie": "领带",
}


class VisionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def enabled() -> bool:
    return os.getenv("LEXFLOW_LOCAL_VISION", "false").lower() == "true"


class LocalVision:
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions: OrderedDict[str, dict] = OrderedDict()
        self.yolo = None
        self.face = None
        self.models: list[dict] = []
        self.load_ms = 0.0

    def status(self) -> dict:
        return {
            "enabled": enabled(),
            "ready": self.yolo is not None,
            "runtime": "ONNX Runtime CPU / OpenCV DNN",
            "tracker": "Norfair 2.3.0 / IoU + Kalman",
            "threads": 2,
            "active_sessions": len(self.sessions),
            "load_ms": self.load_ms,
            "models": self.models
            or [
                {
                    "name": name,
                    "file": file,
                    "license": license,
                    "dataset": dataset,
                    "bytes": (MODEL_DIR / file).stat().st_size
                    if (MODEL_DIR / file).exists()
                    else 0,
                }
                for name, file, license, dataset in MODEL_FILES
            ],
            "accuracy": {
                "status": "not_validated",
                "target": 0.95,
                "metric": "Precision and recall at IoU >= 0.5",
            },
            "latency_target_ms": 200,
        }

    def _load(self):
        if self.yolo is not None:
            return
        started = time.perf_counter()
        try:
            import cv2
            import norfair  # noqa: F401
            import numpy as np
            import onnxruntime as ort
        except ImportError as exc:
            raise VisionError("本地视觉依赖未安装，请运行新版启动脚本。", 503) from exc
        for _, file, _, _ in MODEL_FILES:
            if not (MODEL_DIR / file).is_file():
                raise VisionError(f"本地权重缺失：{file}", 503)
        manifest = json.loads((MODEL_DIR / "manifest.json").read_text(encoding="utf-8"))
        for model in manifest["models"]:
            if (
                hashlib.sha256((MODEL_DIR / model["filename"]).read_bytes()).hexdigest()
                != model["sha256"]
            ):
                raise VisionError(f"模型完整性校验失败：{model['name']}", 503)
        cv2.setNumThreads(2)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = True
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        session = ort.InferenceSession(
            str(MODEL_DIR / MODEL_FILES[0][1]),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        # OpenCV's file-path loader cannot open non-ASCII Windows paths.
        face_bytes = np.frombuffer((MODEL_DIR / MODEL_FILES[1][1]).read_bytes(), dtype=np.uint8)
        face = cv2.FaceDetectorYN.create(
            "onnx",
            face_bytes,
            np.empty(0, dtype=np.uint8),
            (320, 320),
            score_threshold=0.75,
            nms_threshold=0.4,
            top_k=200,
        )
        # Warm up outside the timed frame path, and publish only a fully loaded pair.
        session.run(None, {session.get_inputs()[0].name: np.zeros((1, 3, 416, 416), np.float32)})
        face.detect(np.zeros((320, 320, 3), np.uint8))
        from PIL import Image

        encoded = cv2.imencode(".jpg", np.zeros((32, 32, 3), np.uint8))[1].tobytes()
        with Image.open(BytesIO(encoded)) as header:
            header.verify()
        cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_COLOR)
        self.face, self.yolo = face, session
        self.models = [
            {
                "name": name,
                "file": file,
                "license": license,
                "dataset": dataset,
                "sha256": hashlib.sha256((MODEL_DIR / file).read_bytes()).hexdigest(),
                "bytes": (MODEL_DIR / file).stat().st_size,
            }
            for name, file, license, dataset in MODEL_FILES
        ]
        self.load_ms = round((time.perf_counter() - started) * 1000, 2)

    @staticmethod
    def _tracker():
        from norfair import Tracker

        return Tracker(
            distance_function="iou",
            distance_threshold=0.7,
            hit_counter_max=8,
            initialization_delay=0,
            past_detections_length=0,
        )

    def new_session(self, client_id: str | None = None) -> dict:
        with self.lock:
            self._load()
            now = time.monotonic()
            for key in list(self.sessions):
                if now - self.sessions[key]["updated"] > 900 or (
                    client_id is not None and self.sessions[key].get("client_id") == client_id
                ):
                    del self.sessions[key]
            if len(self.sessions) >= 8:
                for key in list(self.sessions):
                    if now - self.sessions[key]["updated"] > 60:
                        del self.sessions[key]
            if len(self.sessions) >= 8:
                raise VisionError("已有 8 个追踪会话，请关闭其他窗口后重试。", 429)
            key = uuid.uuid4().hex
            self.sessions[key] = {
                "tracker": self._tracker(),
                "updated": now,
                "timestamp": -1.0,
                "sequence": -1,
                "epoch": 0,
                "mode": None,
                "client_id": client_id,
            }
            return {"session_id": key, **self.status()}

    def close_session(self, key: str):
        with self.lock:
            self.sessions.pop(key, None)

    def _objects(self, image, confidence: float, nms: float) -> list[dict]:
        import cv2
        import numpy as np

        height, width = image.shape[:2]
        ratio = min(416 / height, 416 / width)
        resized = cv2.resize(image, (max(1, int(width * ratio)), max(1, int(height * ratio))))
        padded = np.full((416, 416, 3), 114, dtype=np.uint8)
        padded[: resized.shape[0], : resized.shape[1]] = resized
        tensor = np.ascontiguousarray(padded.transpose(2, 0, 1), dtype=np.float32)[None]
        predictions = self.yolo.run(None, {self.yolo.get_inputs()[0].name: tensor})[0][0].copy()
        grids, strides = [], []
        for stride in (8, 16, 32):
            y, x = np.meshgrid(np.arange(416 // stride), np.arange(416 // stride), indexing="ij")
            grids.append(np.stack((x, y), axis=-1).reshape(-1, 2))
            strides.append(np.full((x.size, 1), stride))
        grid, stride = np.concatenate(grids), np.concatenate(strides)
        predictions[:, :2] = (predictions[:, :2] + grid) * stride
        predictions[:, 2:4] = np.exp(predictions[:, 2:4]) * stride
        scores = predictions[:, 4:5] * predictions[:, 5:]
        classes = scores.argmax(axis=1)
        best = scores.max(axis=1)
        selected = best >= confidence
        boxes = predictions[selected, :4] / ratio
        classes, best = classes[selected], best[selected]
        boxes[:, :2] -= boxes[:, 2:] / 2
        found = []
        for class_id in np.unique(classes):
            rows = np.flatnonzero(classes == class_id)
            keep = cv2.dnn.NMSBoxes(boxes[rows].tolist(), best[rows].tolist(), confidence, nms)
            for index in np.asarray(keep).reshape(-1):
                row = rows[index]
                x, y, w, h = boxes[row]
                found.append(
                    {
                        "box": [
                            float(max(0, x)),
                            float(max(0, y)),
                            float(min(width, x + w)),
                            float(min(height, y + h)),
                        ],
                        "score": float(best[row]),
                        "label": COCO_NAMES[int(class_id)],
                        "model": "YOLOX-Nano",
                    }
                )
        return sorted(found, key=lambda item: -item["score"])[:60]

    def _faces(self, image, confidence: float, nms: float) -> list[dict]:
        import cv2

        height, width = image.shape[:2]
        ratio = min(1.0, 640 / max(height, width))
        frame = cv2.resize(image, (max(32, int(width * ratio)), max(32, int(height * ratio))))
        sx, sy = width / frame.shape[1], height / frame.shape[0]
        self.face.setInputSize((frame.shape[1], frame.shape[0]))
        self.face.setScoreThreshold(confidence)
        self.face.setNMSThreshold(nms)
        _, faces = self.face.detect(frame)
        if faces is None:
            return []
        return [
            {
                "box": [
                    max(0.0, float(f[0] * sx)),
                    max(0.0, float(f[1] * sy)),
                    min(float(width), float((f[0] + f[2]) * sx)),
                    min(float(height), float((f[1] + f[3]) * sy)),
                ],
                "score": float(f[-1]),
                "label": "face",
                "model": "YuNet",
            }
            for f in faces[:60]
        ]

    def frame(
        self,
        key: str,
        data: bytes,
        timestamp: float,
        sequence: int,
        mode: str,
        confidence: float,
        face_confidence: float,
        nms: float,
    ) -> dict:
        if not self.lock.acquire(blocking=False):
            raise VisionError("推理引擎忙，已跳过该帧。", 429)
        started = time.perf_counter()
        try:
            import cv2
            import numpy as np
            from norfair import Detection
            from PIL import Image

            state = self.sessions.get(key)
            if state is None or time.monotonic() - state["updated"] > 900:
                self.sessions.pop(key, None)
                raise VisionError("追踪会话已过期，请重新开始。", 410)
            if sequence <= state["sequence"]:
                raise VisionError("过期帧已丢弃。", 409)
            try:
                with Image.open(BytesIO(data)) as header:
                    if header.format != "JPEG" or max(header.size) > 1280 or min(header.size) < 32:
                        raise ValueError("Frame size or encoding")
                    header.verify()
                image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            except Exception as exc:
                raise VisionError("帧必须是边长 32–1280 像素的 JPEG。", 422) from exc
            if image is None:
                raise VisionError("无法解码视频帧。", 422)
            height, width = image.shape[:2]
            shape = (width, height)
            if (
                timestamp <= state["timestamp"]
                or mode != state["mode"]
                or shape != state.get("shape")
            ):
                state["tracker"] = self._tracker()
                state["epoch"] += 1
            preprocessed = time.perf_counter()
            objects = self._objects(image, confidence, nms) if mode != "faces" else []
            faces = self._faces(image, face_confidence, nms) if mode != "objects" else []
            inferred = time.perf_counter()
            detections = [
                Detection(
                    points=np.array(item["box"], dtype=float).reshape(2, 2),
                    scores=np.array([item["score"], item["score"]]),
                    label=item["label"],
                    data=item,
                )
                for item in objects + faces
                if item["box"][2] > item["box"][0] and item["box"][3] > item["box"][1]
            ]
            tracked = state["tracker"].update(detections=detections)
            results = []
            for target in tracked:
                item = target.last_detection.data
                predicted = target.last_detection not in detections
                # Kalman predictions bridge brief occlusions; never present them as observations.
                box = target.estimate.reshape(-1) if predicted else np.array(item["box"])
                normal = np.clip(box / np.array([width, height, width, height]), 0, 1)
                results.append(
                    {
                        "track_id": f"{state['epoch']}-{target.id}",
                        "label": item["label"],
                        "label_zh": LABELS_ZH.get(item["label"], item["label"]),
                        "box": [round(float(v), 5) for v in normal],
                        "score": round(item["score"], 4),
                        "predicted": predicted,
                        "model": item["model"],
                    }
                )
            state.update(
                updated=time.monotonic(),
                timestamp=timestamp,
                sequence=sequence,
                mode=mode,
                shape=shape,
            )
            finished = time.perf_counter()
            return {
                "session_id": key,
                "timestamp": timestamp,
                "sequence": sequence,
                "width": width,
                "height": height,
                "detections": results,
                "frame_sha256": hashlib.sha256(data).hexdigest(),
                "timing": {
                    "decode_ms": round((preprocessed - started) * 1000, 2),
                    "inference_ms": round((inferred - preprocessed) * 1000, 2),
                    "tracking_ms": round((finished - inferred) * 1000, 2),
                    "total_ms": round((finished - started) * 1000, 2),
                },
            }
        finally:
            self.lock.release()


local_vision = LocalVision()
