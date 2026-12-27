"""备好画面和文字的测评材料：取画面、做各种转存后的版本，再用电脑端原有的 Python 代码算出对照分数。

材料都是公开的，来源、提交号和许可写在 README.md，不放进仓库。输出的 materials.json 交给
android/tools/evaluate 的 models 命令。

用法：
    uv run --no-project --python 3.12 --with onnxruntime==1.23.2 --with "numpy<2" --with pillow==11.3.0 \\
        --with opencv-python-headless==4.11.0.86 \\
        python evaluation/inspect/prepare.py 作品材料/frontend/public 公开语料目录 输出目录 [没压过的画面权重]
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "android/platform/models"
sys.path += [str(ROOT / "backend"), str(ROOT / "services/ai-origin")]

import style_model  # noqa: E402
from app.services.aigc_preprocessing import prepare_pixels, synthetic_score  # noqa: E402

FRAMES = 6


def ffmpeg(*arguments: object) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, arguments)], check=True)


# —— 画面 ——


def frames(video: Path) -> list[np.ndarray]:
    """和手机上取的是同样几帧：从开头起等间隔，长边不超过 1280。"""
    total, reader = 0, cv2.VideoCapture(str(video))
    while reader.grab():
        total += 1
    wanted, found = {i * total // FRAMES for i in range(FRAMES)}, []
    reader = cv2.VideoCapture(str(video))
    for index in range(total):
        reader.grab()
        if index in wanted:
            frame = reader.retrieve()[1]
            scale = min(1, 1280 / max(frame.shape[:2]))
            found.append(cv2.resize(frame, (int(frame.shape[1] * scale), int(frame.shape[0] * scale))))
    return found


def jpeg(quality: int):
    return lambda frame: cv2.imdecode(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], cv2.IMREAD_COLOR)


def screenshot(frame: np.ndarray) -> np.ndarray:
    """手机竖屏宽 1080，播放器把画面放大或缩小到这么宽。"""
    return cv2.resize(frame, (1080, frame.shape[0] * 1080 // frame.shape[1]))


def recording(frame: np.ndarray) -> np.ndarray:
    """整屏录下来，画面在中间，上下是黑边。"""
    screen, shown = np.zeros((2400, 1080, 3), np.uint8), screenshot(frame)[:2400]
    top = (2400 - shown.shape[0]) // 2
    screen[top : top + shown.shape[0]] = shown
    return screen


def cropped(frame: np.ndarray) -> np.ndarray:
    height, width = frame.shape[0] // 20, frame.shape[1] // 20
    return frame[height:-height, width:-width]


def coarse(frame: np.ndarray) -> np.ndarray:
    """安卓 10 和更早的系统，取出来的画面只有 16 位色。"""
    blue, green, red = (frame[..., i].astype(int) for i in range(3))
    levels = [(blue >> 3) * 33 >> 2, (green >> 2) * 65 >> 4, (red >> 3) * 33 >> 2]
    return np.stack(levels, -1).astype(np.uint8)


CHANGES = {"JPEG 75": jpeg(75), "JPEG 50": jpeg(50), "截图": screenshot, "录屏": recording, "裁掉一成": cropped, "16 位色": coarse}


def pictures(public: Path, output: Path):
    lists = [json.loads((ROOT / f"frontend/lib/aigc-{name}.json").read_text("utf-8")) for name in ("benchmarks", "frontier")]
    for entry in (entry for entries in lists for entry in entries if entry["kind"] == "video"):
        video = public / entry["original"].lstrip("/")
        assert hashlib.sha256(video.read_bytes()).hexdigest() == entry["sha256"], video
        sent = output / "sent.mp4"
        smaller = "scale='if(gt(iw,ih),-2,min(720,iw))':'if(gt(iw,ih),min(720,ih),-2)',crop=trunc(iw/2)*2:trunc(ih/2)*2"
        ffmpeg("-i", video, "-an", "-vf", smaller, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", "600k", sent)
        original = frames(video)
        versions = {"原件": original, "转发压缩": frames(sent)}
        versions |= {name: [change(frame) for frame in original] for name, change in CHANGES.items()}
        for number, (version, shown) in enumerate(versions.items()):
            files = []
            for index, frame in enumerate(shown):
                file = output / "frames" / f"{entry['id']}-{number}-{index}.png"
                cv2.imencode(".png", frame)[1].tofile(file)
                files.append(str(file))
            yield {"id": entry["id"], "kind": "picture", "ai": entry["label"] == "fake", "group": entry["family"], "version": version, "files": files}


# —— 文字 ——


def writings(corpora: Path):
    """去掉空白后重复的只留一条，和当初训练时的办法相同。"""
    data = corpora / "nlpcc/data"
    known = {re.sub(r"\s", "", item["text"]) for item in json.loads((data / "train.json").read_text("utf-8"))}
    for index, item in enumerate(json.loads((data / "test_with_label.json").read_text("utf-8"))):
        key = re.sub(r"\s", "", item["text"])
        if key not in known:
            known.add(key)
            yield {"id": str(index), "kind": "writing", "ai": item["label"] == 1, "group": "NLPCC-2025", "version": "原件", "text": item["text"]}


# —— 对照分数 ——


class Desktop:
    """电脑端原有的代码。画面权重换成手机上压小的那份，另给一份没压的分数看差多少。"""

    def __init__(self, full: Path | None) -> None:
        self.config = json.loads((ROOT / "backend/models/aigc/community/preprocessor_config.json").read_text())
        self.small = onnxruntime.InferenceSession(WEIGHTS / "community-forensics-int8.onnx")
        self.full = full and onnxruntime.InferenceSession(full)
        self.style, _ = style_model.load("cn")

    def scores(self, item: dict) -> dict:
        if item["kind"] == "writing":
            return {"desktop": [style_model.score(item["text"], "cn", self.style)]}
        if item["version"] != "原件":
            return {"desktop": []}
        pixels = [prepare_pixels(Image.open(io.BytesIO(Path(file).read_bytes())), self.config) for file in item["files"]]
        found = {"desktop": [self.look(self.small, frame) for frame in pixels]}
        return found | ({"full": [self.look(self.full, frame) for frame in pixels]} if self.full else {})

    @staticmethod
    def look(session: onnxruntime.InferenceSession, pixels: np.ndarray) -> float:
        return synthetic_score(session.run(None, {"pixel_values": pixels})[0][0], "sigmoid")


def main(public: Path, corpora: Path, output: Path, full: Path | None = None) -> None:
    (output / "frames").mkdir(parents=True, exist_ok=True)
    desktop, items = Desktop(full), []
    for source in (pictures(public, output), writings(corpora)):
        for item in source:
            items.append(item | desktop.scores(item))
            print(f"\r{len(items)} 份", end="", flush=True)
    (output / "materials.json").write_text(json.dumps(items, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
