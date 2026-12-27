"""Reproducible, bounded subset of the public GenBuster-Bench archive."""

from __future__ import annotations

import hashlib
import json
import subprocess
import zlib
from pathlib import Path

import requests
from remotezip import RemoteZip

ROOT = Path(__file__).resolve().parents[2]
REVISION = "68e41ab55726013f1c7455980180114302196c23"
ARCHIVE = (
    f"https://huggingface.co/datasets/l8cv/GenBuster-Bench/resolve/{REVISION}/GenBuster-Bench.zip"
)
REPOSITORY = "https://github.com/l8cv/BusterX/tree/734e280c894caca5eafa79e40aa08e2be1b30a85"
FAMILIES = {
    "gen4.5": "Gen 4.5",
    "hailuo2.3": "Hailuo 2.3",
    "kling2.5_turbo": "Kling 2.5 Turbo",
    "kling2.6": "Kling 2.6",
    "pixverse_v5": "PixVerse V5",
    "seedance1.5_pro": "Seedance 1.5 Pro",
    "seedance2.0": "Seedance 2.0",
    "sora2": "Sora 2",
    "veo3.1": "Veo 3.1",
    "wan2.5": "Wan 2.5",
    "wan2.6": "Wan 2.6",
    "cogvideox": "CogVideoX",
    "easyanimate": "EasyAnimate",
    "hunyuanvideo": "HunyuanVideo",
    "ltxvideo": "LTX-Video",
}
PUBLIC = ROOT / "frontend/public/aigc-frontier"
FFMPEG = ROOT / "frontend/node_modules/ffmpeg-static/ffmpeg"


def digest(file: Path):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main():
    PUBLIC.mkdir(parents=True, exist_ok=True)
    response = requests.get(
        f"https://huggingface.co/datasets/l8cv/GenBuster-Bench/raw/{REVISION}/README.md", timeout=30
    )
    response.raise_for_status()
    if "license: mit" not in response.text:
        raise RuntimeError("Dataset license declaration changed")
    (PUBLIC / "DATASET_CARD.md").write_text(response.text)
    rows = []
    with RemoteZip(ARCHIVE, timeout=60) as archive:
        all_names = sorted(n for n in archive.namelist() if n.endswith(".mp4"))
        prefixes = [
            *[
                f"GenBuster-Bench/wild/fake/{key}/"
                for key in FAMILIES
                if key not in {"cogvideox", "easyanimate", "hunyuanvideo", "ltxvideo"}
            ],
            *[
                f"GenBuster-Bench/id/fake/{key}/"
                for key in ("cogvideox", "easyanimate", "hunyuanvideo", "ltxvideo")
            ],
            "GenBuster-Bench/id/real/",
        ]
        for prefix in prefixes:
            selected = [name for name in all_names if name.startswith(prefix)][
                : 10 if "/real/" in prefix else 2
            ]
            for ordinal, name in enumerate(selected, 1):
                info = archive.getinfo(name)
                if info.file_size > 15_000_000:
                    raise RuntimeError(f"Unexpectedly large entry {name}")
                real = "/real/" in name
                family_key = "real" if real else name.split("/")[-2]
                family = "真实来源" if real else FAMILIES[family_key]
                sample_id = f"gb-{family_key.replace('.', '-').replace('_', '-')}-{ordinal:02}"
                original = PUBLIC / f"{sample_id}.mp4"
                if not original.exists():
                    original.write_bytes(archive.read(name))
                if original.stat().st_size != info.file_size:
                    raise RuntimeError(f"File size mismatch {name}")
                if zlib.crc32(original.read_bytes()) != info.CRC:
                    raise RuntimeError(f"Archive CRC mismatch {name}")
                # Originals are immutable. Browser copies are explicitly derived.
                preview = PUBLIC / f"{sample_id}.webm"
                if not preview.exists():
                    subprocess.run(
                        [
                            str(FFMPEG),
                            "-y",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-i",
                            str(original),
                            "-map",
                            "0:v:0",
                            "-an",
                            "-vf",
                            "scale=960:540:force_original_aspect_ratio=decrease",
                            "-c:v",
                            "libvpx",
                            "-b:v",
                            "1800k",
                            "-deadline",
                            "realtime",
                            "-cpu-used",
                            "8",
                            "-threads",
                            "2",
                            str(preview),
                        ],
                        check=True,
                        timeout=90,
                    )
                rows.append(
                    {
                        "id": sample_id,
                        "title": f"{family} / {ordinal:02}",
                        "family": family,
                        "kind": "video",
                        "label": "real" if real else "fake",
                        "category": "真实视频对照" if real else "生成视频",
                        "engine": "general",
                        "repository": "GenBuster-Bench",
                        "license": "MIT（数据集声明）",
                        "original": f"/aigc-frontier/{original.name}",
                        "path": f"/aigc-frontier/{preview.name}",
                        "sha256": digest(original),
                        "preview_sha256": digest(preview),
                        "revision": REVISION,
                        "source": ARCHIVE,
                        "archive_entry": name,
                        "archive_crc32": f"{info.CRC:08x}",
                        "label_source": f"{REPOSITORY}#dataset--benchmark-preparation",
                        "commercial_clearance": "underlying_rights_not_audited",
                        "collection": "2026 近期生成器" if "/wild/" in name else "跨生成器对照",
                        "release_context": "BusterX 2026/06 Revised Edition; family from archive directory",
                        "source_repository": REPOSITORY,
                    }
                )
                print(f"{sample_id}: {original.stat().st_size} bytes", flush=True)
    (ROOT / "frontend/lib/aigc-frontier.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {"imported": len(rows), "real": sum(r["label"] == "real" for r in rows)},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
