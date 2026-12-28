"""Original-file sampling in a time-bounded local decoder process."""

import base64
import hashlib
import json
import logging
import math
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_lock = threading.Lock()


def sample_original(data: bytes, requested: int, on_progress=None):
    from .local_vision import VisionError

    if not (
        data[4:8] in {b"ftyp", b"moov", b"mdat", b"wide"}
        or data.startswith(b"\x1a\x45\xdf\xa3")
        or (data.startswith(b"RIFF") and data[8:12] == b"AVI ")
    ):
        raise VisionError("文件不是受支持的视频容器。", 422)
    if not _lock.acquire(blocking=False):
        raise VisionError("另一个视频正在解码，请稍后重试。", 429)
    try:
        with tempfile.TemporaryDirectory(prefix="lexflow-aigc-") as directory:
            source = Path(directory) / "source.media"
            source.write_bytes(data)
            output = Path(directory) / "decoded.json"
            progress_file = Path(directory) / "progress.json"
            error_file = Path(directory) / "decoder-error.log"
            errors = error_file.open("wb")
            try:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        str(source),
                        str(requested),
                        str(output),
                        str(progress_file),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=errors,
                )
            except BaseException:
                errors.close()
                raise
            deadline = time.monotonic() + 30
            previous = None
            try:
                while True:
                    try:
                        process.wait(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise VisionError(
                                "原件解码超过 30 秒，请截取更短的片段。", 408
                            ) from None
                        if on_progress and progress_file.exists():
                            value = json.loads(progress_file.read_text())
                            if value != previous:
                                on_progress(**value)
                                previous = value
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                errors.close()
            if process.returncode or not output.exists():
                logging.getLogger(__name__).warning(
                    "Video decoder exit %s: %s",
                    process.returncode,
                    error_file.read_bytes()[-4096:].decode("utf-8", errors="replace"),
                )
                raise VisionError(
                    "原件解码失败。请使用 30 分钟以内、分辨率不超过 4800 万像素的视频。", 422
                )
            result = json.loads(output.read_text())
            result["original_sha256"] = hashlib.sha256(data).hexdigest()
            return result
    finally:
        _lock.release()


def decode(path, requested, progress_path=None):
    import cv2

    cv2.setNumThreads(2)
    # FFmpeg's decoder thread pool is separate from OpenCV's image-op pool.
    cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    last_update = 0

    def notify(label, completed, total):
        nonlocal last_update
        now = time.monotonic()
        if not progress_path or (now - last_update < 0.2 and completed != total):
            return
        last_update = now
        target = Path(progress_path)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(
                {
                    "stage": "decode",
                    "label": label,
                    "completed": completed,
                    "total": total,
                    "unit": "帧",
                }
            )
        )
        try:
            temporary.replace(target)
        except PermissionError:
            # This is a transient progress hint, not the decoded output.
            temporary.unlink(missing_ok=True)

    try:
        width, height, fps = (
            cap.get(cv2.CAP_PROP_FRAME_WIDTH),
            cap.get(cv2.CAP_PROP_FRAME_HEIGHT),
            cap.get(cv2.CAP_PROP_FPS),
        )
        if not (min(width, height) >= 32 and width * height <= 48_000_000):
            raise ValueError("Invalid dimensions or frame rate")
        metadata_fps_valid = math.isfinite(fps) and 0 < fps <= 240
        timestamps = []
        total = 0
        while cap.grab():
            total += 1
            position = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            timestamps.append(position)
            if total > 90_000 or (math.isfinite(position) and position > 1800):
                raise ValueError("Video duration limit")
            if total % 30 == 0:
                notify("统计原件视频帧", total, 0)
        if not total:
            raise ValueError("Empty stream")
        import statistics

        # Average/container FPS may be plausible yet incorrect for VFR. Use
        # monotone decoded timestamps for every file, including the second pass.
        steps = [b - a for a, b in zip(timestamps, timestamps[1:], strict=False) if b > a]
        timestamp_valid = (
            all(math.isfinite(t) and t >= 0 for t in timestamps)
            and all(b >= a for a, b in zip(timestamps, timestamps[1:], strict=False))
            and bool(steps)
        )
        if timestamp_valid:
            origin = timestamps[0]
            timestamps = [t - origin for t in timestamps]
            step = statistics.median(steps)
            duration = timestamps[-1] + step
            fps_source = "decoded_timestamps"
        elif metadata_fps_valid:
            duration = total / fps
            timestamps = [index / fps for index in range(total)]
            fps_source = "container_metadata"
        else:
            raise ValueError("Missing valid frame timing")
        if not 0 < duration <= 1800:
            raise ValueError("Video duration limit")
        count = min(requested, total)
        indices = {min(total - 1, int((i + 0.5) * total / count)) for i in range(count)}
        cap.release()
        cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
        frames = []
        notify("提取采样画面", 0, count)
        for index in range(total):
            if not cap.grab():
                raise ValueError("Incomplete video")
            if index not in indices:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError("Frame retrieval failure")
            ratio = min(1, 1280 / max(frame.shape[:2]))
            frame = cv2.resize(
                frame, (max(32, int(frame.shape[1] * ratio)), max(32, int(frame.shape[0] * ratio)))
            )
            ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if not ok:
                raise ValueError("Frame encoding failure")
            frames.append(
                {
                    "index": index,
                    "time": timestamps[index],
                    "jpeg": "data:image/jpeg;base64,"
                    + base64.b64encode(jpeg.tobytes()).decode("ascii"),
                }
            )
            notify("提取采样画面", len(frames), count)
            if len(frames) == count:
                break
        return {
            "decoder": "opencv-original-v2",
            "strategy": "uniform_frame_midpoints",
            "width": int(width),
            "height": int(height),
            "duration": duration,
            "frames": frames,
            "total_frames": total,
            "fps_source": fps_source,
        }
    finally:
        cap.release()


if __name__ == "__main__":
    decoded = decode(sys.argv[1], int(sys.argv[2]), sys.argv[4] if len(sys.argv) > 4 else None)
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(decoded))
    else:
        print(json.dumps(decoded))
