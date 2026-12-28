"""Offline speech anti-spoofing with verified AASIST and Silero weights."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from .aigc_preprocessing import synthetic_score
from .local_vision import VisionError

MODEL_DIR = Path(__file__).resolve().parents[2] / "models/audio"
MAX_SECONDS = 300
SILERO = {
    "name": "Silero VAD",
    "file": "silero_vad.onnx",
    "license": "MIT",
    "sha256": "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3",
    "source": "https://github.com/snakers4/silero-vad",
    "revision": "1e261b036686cd0017d500ee96acd1c4ba572a9d",
}


def ffmpeg_path() -> str:
    bundled = Path(__file__).resolve().parents[3] / "frontend/node_modules/ffmpeg-static/ffmpeg.exe"
    path = (
        os.getenv("LEXFLOW_FFMPEG")
        or shutil.which("ffmpeg")
        or (str(bundled) if bundled.is_file() else "")
    )
    if not path:
        raise VisionError("本地音频解码器尚未安装。", 503)
    return path


def supported_container(data: bytes) -> bool:
    return bool(
        (data.startswith(b"RIFF") and data[8:12] == b"WAVE")
        or data.startswith((b"fLaC", b"OggS", b"ID3", b"\x1a\x45\xdf\xa3"))
        or data[4:8] == b"ftyp"
        or (len(data) > 2 and data[0] == 255 and data[1] & 224 == 224)
    )


def decode_audio(data: bytes) -> tuple[np.ndarray, str]:
    if not supported_container(data):
        raise VisionError("请选择 WAV、FLAC、MP3、M4A、OGG、WebM 或含音轨的 MP4 原件。", 422)
    executable = ffmpeg_path()
    with tempfile.TemporaryDirectory(prefix="lexflow-audio-") as directory:
        source = Path(directory) / "source.media"
        target = Path(directory) / "decoded.f32"
        source.write_bytes(data)
        # Decode to a bounded local file. Never follow URL/playlist protocols.
        try:
            completed = subprocess.run(
                [
                    executable,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-i",
                    str(source),
                    "-map",
                    "0:a:0",
                    "-vn",
                    "-sn",
                    "-dn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-t",
                    str(MAX_SECONDS + 1),
                    "-f",
                    "f32le",
                    "-y",
                    str(target),
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise VisionError("音频解码失败或超过 45 秒。请提供更短的原件。", 422) from exc
        if completed.returncode or not target.is_file():
            raise VisionError("文件无法解码，或未包含音轨。", 422)
        waveform = np.fromfile(target, dtype="<f4")
    if not len(waveform) or not np.isfinite(waveform).all():
        raise VisionError("音频为空或含异常采样值。", 422)
    if len(waveform) > MAX_SECONDS * 16000:
        raise VisionError(f"音频超过 {MAX_SECONDS // 60} 分钟，请分段提交；不会静默截断。", 413)
    if len(waveform) < 16000:
        raise VisionError("音频不足 1 秒，无法形成可复核的分段记录。", 422)
    return waveform, hashlib.sha256(waveform.tobytes()).hexdigest()


def window_starts(length: int, size: int = 64600) -> list[int]:
    if length <= size:
        return [0]
    starts = list(range(0, length - size + 1, size // 2))
    if starts[-1] != length - size:
        starts.append(length - size)
    return starts


def model_input(waveform: np.ndarray, size: int = 64600) -> np.ndarray:
    if not len(waveform):
        raise ValueError("Empty waveform")
    # Exact upstream ASVspoof evaluation contract: raw PCM, repeated if short.
    return np.ascontiguousarray(
        np.tile(waveform, math.ceil(size / len(waveform)))[:size][None], dtype=np.float32
    )


class AudioDetector:
    def __init__(self):
        self.lock = threading.Lock()
        self.session = None
        self.vad = None
        self.manifest = json.loads((MODEL_DIR / "manifest.json").read_text(encoding="utf-8"))

    def status(self):
        models = [self.manifest, SILERO]
        return {
            "models": [{**m, "installed": (MODEL_DIR / m["file"]).is_file()} for m in models],
            "ready": self.session is not None,
            "execution": "local_onnx_cpu",
            "max_seconds": MAX_SECONDS,
            "scope": "语音合成 / 转换线索；不识别说话者身份或音乐版权。",
        }

    def _load(self):
        if self.session is not None:
            return
        import onnxruntime as ort

        for item in [self.manifest, SILERO]:
            path = MODEL_DIR / item["file"]
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]
            ):
                raise VisionError("本地音频模型权重缺失或完整性校验失败。", 503)
        if self.manifest["labels"] != ["spoof", "bonafide"] or self.manifest["fake_index"] != 0:
            raise VisionError("音频模型标签映射不一致。", 503)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(MODEL_DIR / self.manifest["file"]),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self.vad = ort.InferenceSession(
            str(MODEL_DIR / SILERO["file"]),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def speech_mask(self, waveform, progress=None):
        state = np.zeros((2, 1, 128), dtype=np.float32)
        context = np.zeros((1, 64), dtype=np.float32)
        probabilities = []
        for index in range(0, len(waveform), 512):
            piece = np.pad(waveform[index : index + 512], (0, max(0, index + 512 - len(waveform))))[
                None
            ]
            inputs = np.concatenate([context, piece], axis=1).astype(np.float32)
            output, state = self.vad.run(
                None, {"input": inputs, "state": state, "sr": np.asarray(16000, dtype=np.int64)}
            )
            probabilities.append(float(output[0, 0]))
            context = inputs[:, -64:]
            if progress and (len(probabilities) % 32 == 0 or index + 512 >= len(waveform)):
                progress(
                    stage="speech",
                    label="筛选有效语音",
                    completed=len(probabilities),
                    total=math.ceil(len(waveform) / 512),
                    unit="窗口",
                )
        return np.asarray(probabilities)

    def analyze(self, data: bytes, progress=None):
        if not self.lock.acquire(blocking=False):
            raise VisionError("音频模型正在处理另一个任务，请稍后重试。", 429)
        try:
            started = time.perf_counter()
            notify = progress or (lambda **kwargs: None)
            notify(stage="model", label="加载音频检测模型", completed=0, total=0)
            self._load()
            notify(stage="decode", label="解码音轨", completed=0, total=0)
            waveform, pcm_hash = decode_audio(data)
            notify(stage="speech", label="筛选有效语音", completed=0, total=0)
            speech = self.speech_mask(waveform, progress)
            segments = []
            covered = np.zeros(len(waveform), dtype=bool)
            starts = window_starts(len(waveform))
            for window_index, index in enumerate(starts):
                notify(
                    stage="inference",
                    label="逐段检测语音线索",
                    completed=window_index,
                    total=len(starts),
                    unit="片段",
                )
                piece = waveform[index : index + 64600]
                rms = float(np.sqrt(np.mean(piece.astype(np.float64) ** 2)))
                clipping = float(np.mean(np.abs(piece) >= 0.999))
                speech_fraction = float(
                    np.mean(speech[index // 512 : math.ceil((index + len(piece)) / 512)] >= 0.5)
                )
                reason = (
                    "音量过低"
                    if rms < 0.001
                    else "削波严重"
                    if clipping > 0.05
                    else "可识别语音不足"
                    if speech_fraction < 0.2
                    else ""
                )
                score = None
                if not reason:
                    tensor = model_input(piece)
                    logits = self.session.run(None, {"waveform": tensor})[0][0]
                    try:
                        score = round(synthetic_score(logits, "softmax", 0), 6)
                    except ValueError as exc:
                        raise VisionError("音频模型输出异常，未生成结论。", 503) from exc
                    covered[index : index + len(piece)] = True
                segments.append(
                    {
                        "start": round(index / 16000, 4),
                        "end": round((index + len(piece)) / 16000, 4),
                        "score": score,
                        "band": "excluded"
                        if score is None
                        else "high"
                        if score >= 0.8
                        else "low"
                        if score <= 0.2
                        else "uncertain",
                        "rms_dbfs": round(20 * math.log10(max(rms, 1e-12)), 2),
                        "clipping_fraction": round(clipping, 6),
                        "speech_fraction": round(speech_fraction, 4),
                        "excluded_reason": reason,
                        "repeated_padding": len(piece) < 64600,
                        "pcm_sha256": hashlib.sha256(piece.tobytes()).hexdigest(),
                        "model_input_sha256": hashlib.sha256(
                            model_input(piece).tobytes()
                        ).hexdigest(),
                    }
                )
                notify(
                    stage="inference",
                    label="逐段检测语音线索",
                    completed=window_index + 1,
                    total=len(starts),
                    unit="片段",
                )
            scores = [item["score"] for item in segments if item["score"] is not None]
            high = sum(s >= 0.8 for s in scores)
            low = sum(s <= 0.2 for s in scores)
            median = float(np.median(scores)) if scores else None
            coverage = float(np.mean(covered))
            mixed = bool(high and low)
            band = (
                "insufficient"
                if not scores or coverage < 0.5
                else "uncertain"
                if mixed
                else "high"
                if median >= 0.8
                else "low"
                if median <= 0.2
                else "uncertain"
            )
            title = {
                "insufficient": "有效语音不足，无法形成检测结论",
                "uncertain": "音频信号存在分歧或证据不足",
                "high": "模型给分偏高，不能据此认定是合成语音",
                "low": "模型给分偏低，不能据此排除合成语音",
            }[band]
            return {
                "kind": "audio",
                "duration": round(len(waveform) / 16000, 4),
                "sample_rate": 16000,
                "pcm_sha256": pcm_hash,
                "decoder": "ffmpeg-mono-16k-f32-v1",
                "model": self.manifest,
                "vad_model": SILERO,
                "segments": segments,
                "complete": True,
                "processing_ms": round((time.perf_counter() - started) * 1000, 2),
                "summary": {
                    "title": title,
                    "band": band,
                    "median": median,
                    "high": high,
                    "low": low,
                    "uncertain": len(scores) - high - low,
                    "excluded": len(segments) - len(scores),
                    "coverage": round(coverage, 4),
                    "mixed": mixed,
                },
                "method": {
                    "window_samples": 64600,
                    "stride_samples": 32300,
                    "padding": "repeat",
                    "normalization": "none",
                    "speech_threshold": 0.5,
                    "min_speech_fraction": 0.2,
                    "min_rms": 0.001,
                    "max_clipping_fraction": 0.05,
                },
                "limitations": [
                    "这个分数目前不能用来区分真人和合成：30 段公开真人录音里有 22 段也得了 0.8 分以上。",
                    "AASIST 训练于 ASVspoof 2019 LA，分数受开头有没有静音影响很大，中文和电话转码更不可靠。",
                    "分数未经校准，不代表 AI 含量或真实性概率；低分不能排除仿声。",
                    "仅检测合成或语音转换线索，不确认说话者身份、生成工具或侵权事实。",
                    "语音不足、音量过低或严重削波的片段不参与汇总；应结合原始录音和人工听辨。",
                ],
            }
        finally:
            self.lock.release()


_detector = None
_creation_lock = threading.Lock()


def audio_detector():
    global _detector
    with _creation_lock:
        if _detector is None:
            _detector = AudioDetector()
        return _detector
