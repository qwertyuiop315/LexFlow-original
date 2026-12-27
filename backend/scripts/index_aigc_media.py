"""Build actual-frame thumbnails and decoded media metadata for the sample catalog."""

import hashlib
import json
import math
import subprocess
from pathlib import Path

import cv2
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "frontend/public"


def main():
    records = json.loads((ROOT / "frontend/lib/aigc-benchmarks.json").read_text())
    frontier = json.loads((ROOT / "frontend/lib/aigc-frontier.json").read_text())
    records += frontier
    directory = PUBLIC / "aigc-thumbnails"
    directory.mkdir(exist_ok=True)
    index = {}
    for item in records:
        source = PUBLIC / item["original"].lstrip("/")
        seconds = 0
        compatible = {}
        if item["kind"] == "video":
            cap = cv2.VideoCapture(str(source))
            fps = cap.get(cv2.CAP_PROP_FPS) or 25
            frames = 0
            ok, first = cap.read()
            if not ok:
                raise RuntimeError(f"Unreadable media: {source}")
            image = Image.fromarray(cv2.cvtColor(first, cv2.COLOR_BGR2RGB))
            frames += 1
            while cap.grab():
                frames += 1
            seconds = frames / fps
            cap.set(cv2.CAP_PROP_POS_FRAMES, frames // 4)
            ok, representative = cap.read()
            if ok:
                image = Image.fromarray(cv2.cvtColor(representative, cv2.COLOR_BGR2RGB))
            cap.release()
            mp4 = directory / f"{item['id']}.mp4"
            if not mp4.exists() or mp4.stat().st_size < 1000:
                temporary = mp4.with_suffix(".pending.mp4")
                subprocess.run(
                    [
                        str(ROOT / "frontend/node_modules/ffmpeg-static/ffmpeg"),
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(source),
                        "-map",
                        "0:v:0",
                        "-map",
                        "0:a?",
                        "-vf",
                        "scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2",
                        "-c:v",
                        "libx264",
                        "-crf",
                        "20",
                        "-preset",
                        "veryfast",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "128k",
                        "-movflags",
                        "+faststart",
                        "-threads",
                        "2",
                        str(temporary),
                    ],
                    check=True,
                    timeout=90,
                )
                temporary.replace(mp4)
            compatible = {
                "h264_path": f"/aigc-thumbnails/{mp4.name}",
                "h264_sha256": hashlib.sha256(mp4.read_bytes()).hexdigest(),
            }
        else:
            image = Image.open(source).convert("RGB")
        width, height = image.size
        image.thumbnail((480, 270))
        thumb = Image.new("RGB", (480, 270), "#10231a")
        thumb.paste(image, ((480 - image.width) // 2, (270 - image.height) // 2))
        thumb.save(directory / f"{item['id']}.jpg", quality=84)
        index[item["id"]] = {
            "poster": f"/aigc-thumbnails/{item['id']}.jpg",
            "width": width,
            "height": height,
            "duration": round(seconds, 3),
            "bytes": source.stat().st_size,
            **compatible,
        }
    (ROOT / "frontend/lib/aigc-media-index.json").write_text(json.dumps(index, indent=2))
    sheet = Image.new("RGB", (5 * 320, math.ceil(len(frontier) / 5) * 206), "white")
    draw = ImageDraw.Draw(sheet)
    for i, item in enumerate(frontier):
        image = Image.open(directory / f"{item['id']}.jpg").resize((320, 180))
        x, y = i % 5 * 320, i // 5 * 206
        sheet.paste(image, (x, y))
        draw.text((x + 6, y + 184), item["id"], fill="black")
    artifact = ROOT / "artifacts/aigc-expansion"
    artifact.mkdir(parents=True, exist_ok=True)
    sheet.save(artifact / "frontier-contact-sheet.jpg", quality=88)
    print(json.dumps({"indexed": len(index), "new": len(frontier)}))


if __name__ == "__main__":
    main()
