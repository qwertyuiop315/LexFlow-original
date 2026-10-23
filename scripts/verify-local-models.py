"""Fail before startup if any shipped inference weight is missing or altered."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "backend/models"
checks = []
for item in json.loads((root / "aigc/manifest.json").read_text(encoding="utf-8")).values():
    checks.append((root / "aigc" / item["file"], item["sha256"]))
    if item.get("preprocessor_sha256"):
        checks.append((root / "aigc" / item["preprocessor"], item["preprocessor_sha256"]))
for item in json.loads((root / "vision/manifest.json").read_text(encoding="utf-8"))["models"]:
    checks.append((root / "vision" / item["filename"], item["sha256"]))
for item in json.loads((root / "ocr/manifest.json").read_text(encoding="utf-8"))["models"]:
    checks.append((root / "ocr" / item["file"], item["sha256"]))
audio = json.loads((root / "audio/manifest.json").read_text(encoding="utf-8"))
checks.append((root / "audio" / audio["file"], audio["sha256"]))
checks.append((root / "audio" / audio["vad"]["file"], audio["vad"]["sha256"]))
for path, expected in checks:
    if not path.is_file():
        raise SystemExit(f"Missing model: {path.relative_to(root)}")
    with path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != expected:
        raise SystemExit(f"Missing or invalid model: {path.relative_to(root)}")
print(f"Verified {len(checks)} local model/config files (image, face, audio, VAD, OCR, object detection).")
