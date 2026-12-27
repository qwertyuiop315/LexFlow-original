"""听声模型 AASIST 分不分得出真人和合成的说话声。测下来分不出，所以手机端没有带它。

用电脑端原有的代码打分。录音都是公开的，来源和提交号写在 README.md，不放进仓库。要用 ffmpeg。

用法：
    uv run --no-project --python 3.12 --with onnxruntime==1.23.2 --with "numpy<2" \\
        python evaluation/inspect/voice.py 作品材料/frontend/public 公开语料目录 声音权重目录 结果.json
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "backend"))

from app.services import local_audio  # noqa: E402
from app.services.local_vision import VisionError  # noqa: E402

HIGH, LOW, RATE = 0.8, 0.2, 16000

VERSIONS = {
    "原件": None,
    "AAC 32k": (".m4a", "-ar", 44100, "-c:a", "aac", "-b:a", "32k"),
    "Opus 16k": (".ogg", "-c:a", "libopus", "-b:a", "16k"),
    "电话（GSM）": (".gsm", "-ar", 8000, "-c:a", "libgsm"),
}

OPENINGS = {
    "原样": lambda sound: sound,
    "剪掉开口前的安静": lambda sound: sound[onset(sound) :],
    "剪掉再接 0.4 秒空白": lambda sound: np.concatenate([np.zeros(RATE * 2 // 5, np.float32), sound[onset(sound) :]]),
}


def recordings(public: Path, corpora: Path) -> dict[tuple[str, bool], list[Path]]:
    """按来源分组，真假是公开时标明的。"""
    speech, vits = corpora / "ming024_FastSpeech2/demo", corpora / "PlayVoice_vits_chinese/vits_infer_out"
    groups = {
        ("AISHELL-3，中文真人", False): sorted(speech.glob("AISHELL3/*_ground-truth.wav")),
        ("LJSpeech，英文真人", False): sorted(speech.glob("LJSpeech/*_ground-truth.wav")),
        ("LibriTTS，英文真人", False): sorted(speech.glob("LibriTTS/*_ground-truth.wav")),
        ("FastSpeech2，中文合成", True): sorted(speech.glob("AISHELL3/*_synthesized.wav")),
        ("FastSpeech2，英文合成", True): sorted(speech.glob("L*/*_synthesized.wav")),
        ("VITS，中文合成", True): sorted(vits.glob("*.wav")),
        ("ASVspoof 2021，英文合成", True): sorted((public / "open-source-forensics/multimodal-detector").glob("*.flac")),
    }
    return {key: [file for file in files if long_enough(file)] for key, files in groups.items()}


def long_enough(source: Path) -> bool:
    """电脑端不给 1 秒以下的录音打分，会抛出错误。"""
    try:
        local_audio.decode_audio(source.read_bytes())
        return True
    except VisionError:
        return False


def ffmpeg(*arguments: object) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, arguments)], check=True)


def saved(source: Path, version: str, folder: Path) -> Path:
    """按聊天软件、电话的办法压一遍，再解开。"""
    plain, packed = folder / "plain.wav", source
    if VERSIONS[version]:
        suffix, *options = VERSIONS[version]
        packed = folder / f"packed{suffix}"
        ffmpeg("-i", source, "-ac", 1, *options, packed)
    ffmpeg("-i", packed, "-ac", 1, "-c:a", "pcm_s16le", plain)
    return plain


def onset(sound: np.ndarray) -> int:
    """从哪里开始出声：头一处响度超过最响处二十分之一的地方。"""
    loudness = np.sqrt(np.convolve(sound**2, np.ones(320) / 320, "same"))
    return int(np.argmax(loudness > loudness.max() / 20))


def opened(source: Path, opening: str, folder: Path) -> Path:
    target = folder / "opened.wav"
    sound = OPENINGS[opening](local_audio.decode_audio(saved(source, "原件", folder).read_bytes())[0])
    with wave.open(str(target), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes((sound * 32767).astype(np.int16).tobytes())
    return target


def scores(detector: local_audio.AudioDetector, sound: Path) -> list[float]:
    """每 4 秒一个分数，越高越像合成。"""
    return [part["score"] for part in detector.analyze(sound.read_bytes())["segments"] if part["score"] is not None]


def summary(found: dict[tuple[str, bool], list[float]]) -> dict:
    """auc 是随便拿一段合成的和一段真人的，合成那段分数更高的机会，0.5 等于瞎猜。"""
    human, made = ([score for (_, ai), group in found.items() if ai == wanted for score in group] for wanted in (False, True))
    auc = statistics.mean((a > b) + 0.5 * (a == b) for a in made for b in human)
    return {"auc": round(auc, 3)} | {
        name: {"段数": len(group), "0.8 以上": sum(s >= HIGH for s in group), "0.2 以下": sum(s <= LOW for s in group), "中位数": round(statistics.median(group), 3)}
        for name, group in (("真人", human), ("合成", made))
    }


def main(public: Path, corpora: Path, weights: Path, report: Path) -> None:
    detector = local_audio.AudioDetector()
    local_audio.MODEL_DIR = weights
    groups = recordings(public, corpora)
    result: dict = {"转存": {}, "开头": {}}
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for version in VERSIONS:  # 每段录音取各窗的中位数
            heard = {key: [scores(detector, saved(file, version, folder)) for file in files] for key, files in groups.items()}
            middles = {key: [statistics.median(found) for found in group if found] for key, group in heard.items()}
            each = {group: sorted(round(score, 2) for score in found) for (group, _), found in middles.items()}
            result["转存"][version] = summary(middles) | {"各组": each}
        for opening in OPENINGS:  # 只看最前面的 4 秒
            heard = {key: [scores(detector, opened(file, opening, folder))[:1] for file in files] for key, files in groups.items()}
            result["开头"][opening] = summary({key: sum(group, []) for key, group in heard.items()})
    report.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
