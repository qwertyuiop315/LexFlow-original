"""备好听写的测评材料：公开的中文真人录音压成几种样子，原件再用官方程序写一遍，好和手机端的代码对照。

录音是 THCHS-30 官方测试集里的 10 个人，每人等间隔取 20 句。来源、提交号和许可写在 README.md，不放进仓库。
输出的 speech.json 交给 android/tools/evaluate 的 speech 命令。要用 ffmpeg。

用法：
    uv run --no-project --python 3.12 --with sherpa-onnx==2.0.4 --with onnxruntime==1.23.2 --with "numpy<3" \\
        python evaluation/inspect/speech.py THCHS-30目录 输出目录
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
import onnxruntime
import sherpa_onnx

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "android/platform/models"
RATE = 16000
SPEAKERS = ["D4", "D6", "D7", "D8", "D11", "D12", "D13", "D21", "D31", "D32"]
EACH = 20

# 聊天软件的语音多是 AAC、Opus 或 AMR。ffmpeg 自带的编码器里没有 AMR，用同样是 8 kHz 的 GSM 代替。
VERSIONS = {
    "原件": None,
    "AAC 32k": (".m4a", "-ar", 44100, "-c:a", "aac", "-b:a", "32k"),
    "Opus 16k": (".ogg", "-c:a", "libopus", "-b:a", "16k"),
    "电话（GSM）": (".gsm", "-ar", 8000, "-c:a", "libgsm"),
}


def ffmpeg(*arguments: object) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, arguments)], check=True)


def chosen(corpus: Path) -> list[Path]:
    found = []
    for speaker in SPEAKERS:
        numbers = sorted(int(file.name.split("_")[1].split(".")[0]) for file in (corpus / "data").glob(f"{speaker}_*.trn"))
        found += [corpus / f"data/{speaker}_{number}.wav.mp3" for number in numbers[:: len(numbers) // EACH][:EACH]]
    return found


def saved(source: Path, version: str, target: Path) -> None:
    packed = source
    if VERSIONS[version]:
        suffix, *options = VERSIONS[version]
        packed = target.with_suffix(suffix)
        ffmpeg("-i", source, "-ac", 1, *options, packed)
    ffmpeg("-i", packed, "-ac", 1, "-ar", RATE, "-c:a", "pcm_s16le", target)


def sound(file: Path) -> np.ndarray:
    with wave.open(str(file)) as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), np.int16).astype(np.float32) / 32768


class Official:
    """官方程序，用手机上的同一份权重。前后和手机端一样各接半秒安静。"""

    def __init__(self) -> None:
        parts = {part: str(WEIGHTS / f"zipformer-zh-{part}.onnx") for part in ("encoder", "decoder", "joiner")}
        words = onnxruntime.InferenceSession(parts["joiner"]).get_modelmeta().custom_metadata_map["character"].split("\n")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as tokens:
            tokens.write("".join(f"{word} {index}\n" for index, word in enumerate(words)))
            tokens.flush()
            self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(tokens=tokens.name, num_threads=2, **parts)

    def write(self, samples: np.ndarray) -> str:
        quiet, stream = np.zeros(RATE // 2, np.float32), self.recognizer.create_stream()
        stream.accept_waveform(RATE, np.concatenate([quiet, samples, quiet]))
        stream.input_finished()
        while self.recognizer.is_ready(stream):
            self.recognizer.decode_stream(stream)
        return self.recognizer.get_result(stream)


def main(corpus: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    official, items = Official(), []
    for source in chosen(corpus):
        name = source.name.split(".")[0]
        spoken = source.with_suffix(".trn").read_text("utf-8").splitlines()[0].replace(" ", "")
        for number, version in enumerate(VERSIONS):
            file = output / f"{name}-{number}.wav"
            saved(source, version, file)
            items.append({"id": name, "version": version, "file": str(file), "text": spoken})
            if version == "原件":
                items[-1]["official"] = official.write(sound(file))
        print(f"\r{len(items)} 段", end="", flush=True)
    (output / "speech.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
