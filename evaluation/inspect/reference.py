"""用电脑端原有的 Python 代码，算出手机端单元测试里的期望值。

测试样本由程序生成，公式和 android/core/inspect 测试里的 Samples.kt 相同，要改两边一起改。
权重就是随安装包发布的那几份。

用法：
    uv run --no-project --python 3.12 --with onnxruntime==1.23.2 --with "numpy<2" --with pillow==11.3.0 \\
        --with sherpa-onnx==2.0.4 --with kaldi-native-fbank==1.24.0 python evaluation/inspect/reference.py
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import kaldi_native_fbank
import numpy as np
import onnxruntime
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "android/platform/models"
sys.path += [str(ROOT / "backend"), str(ROOT / "services/ai-origin")]

import style_model  # noqa: E402
from app.services import local_audio  # noqa: E402
from app.services.aigc_preprocessing import prepare_pixels, synthetic_score  # noqa: E402
from speech import Official, sound  # noqa: E402

TESTS = ROOT / "android/core/inspect/src/test/resources"
TEXTS = json.loads((TESTS / "writing.json").read_text("utf-8"))
VOWELS = [(730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240)]


def pattern(width: int, height: int, scale: int) -> Image.Image:
    """三种颜色各是一组疏密渐变的条纹。"""
    y, x = np.mgrid[0:height, 0:width]
    red, green, blue = x * y // (40 * scale), x * x // (90 * scale) + y, y * y // (70 * scale) + x
    return Image.fromarray((np.stack([red, green, blue], -1) % 256).astype(np.uint8))


def voice(seconds: float, spoken: float) -> np.ndarray:
    """声带脉冲加一点气声，过三个共振峰，每 0.1 秒换一个元音；说到 spoken 秒为止。"""
    memory = [[0.0, 0.0] for _ in range(3)]
    phase, low, seed = 0.0, 0.0, 1
    out = np.zeros(int(seconds * 16000), dtype=np.int16)
    for i in range(len(out)):
        phase += 120 / 16000
        pulse = 1.0 if phase >= 1 else 0.0
        phase -= pulse
        seed = (seed * 1103515245 + 12345) % 2**31
        low = 0.9 * low + 0.1 * (pulse + 0.02 * (seed / 2**30 - 1))
        sound = low * math.sin(math.pi * (i % 1600) / 1600) if i < spoken * 16000 else 0.0
        for k, formant in enumerate(VOWELS[i // 1600 % 3]):
            r = math.exp(-math.pi * (60 + 30 * k) / 16000)
            turn = 2 * r * math.cos(2 * math.pi * formant / 16000)
            sound += turn * memory[k][0] - r * r * memory[k][1]
            memory[k] = [sound, memory[k][0]]
            sound *= 1 - r
        out[i] = round(sound * 900 * 32768)
    return out


def pictures() -> None:
    config = json.loads((ROOT / "backend/models/aigc/community/preprocessor_config.json").read_text())
    session = onnxruntime.InferenceSession(WEIGHTS / "community-forensics-int8.onnx")
    for width, height, scale in [(1000, 700, 5), (640, 480, 5), (300, 420, 2), (3000, 4000, 9), (1500, 40, 1)]:
        pixels = prepare_pixels(pattern(width, height, scale), config)
        score = synthetic_score(session.run(None, {"pixel_values": pixels})[0][0], "sigmoid")
        print(f"画面 {width}×{height}：{score:.6f}  预处理结果 {hashlib.sha256(pixels.tobytes()).hexdigest()}")


def voices() -> None:
    detector = local_audio.AudioDetector()
    detector.vad = onnxruntime.InferenceSession(WEIGHTS / "silero_vad.onnx")
    talking = detector.speech_mask(voice(8.2, 4.5).astype(np.float32) / 32768)
    print(f"说话的把握 {[round(float(p), 4) for p in talking[::20]]}")


def dictation() -> None:
    """听写没有电脑端可比，和官方的特征提取、官方的识别程序比。"""
    options = kaldi_native_fbank.FbankOptions()
    options.frame_opts.dither, options.frame_opts.snip_edges = 0, False
    options.mel_opts.num_bins, options.mel_opts.high_freq = 80, -400
    fbank = kaldi_native_fbank.OnlineFbank(options)
    fbank.accept_waveform(16000, (voice(0.7, 0.5).astype(np.float32) / 32768).tolist())
    fbank.input_finished()
    spectrum = np.array([fbank.get_frame(i) for i in range(fbank.num_frames_ready)])
    # 每一格、每个音高各取平均，差一处都看得出来，又不用存几千个数
    averages = {"格": spectrum.mean(1), "音高": spectrum.mean(0)}
    (TESTS / "spectrum.json").write_text(json.dumps({name: [round(float(v), 4) for v in values] for name, values in averages.items()}, ensure_ascii=False) + "\n", "utf-8")
    print(f"真人录音：{Official().write(sound(TESTS / 'speech.wav'))}")


def writings() -> None:
    model, _ = style_model.load("cn")
    for name, text in TEXTS.items():
        print(f"文字 {name}：{style_model.score(text, 'cn', model)}")


if __name__ == "__main__":
    pictures()
    voices()
    dictation()
    writings()
