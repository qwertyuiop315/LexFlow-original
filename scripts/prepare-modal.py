"""Create an isolated Modal release; this command never deploys or uploads."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = "modal-release-manifest.json"
SCHEMA = "lexflow.modal.cpu-release.v1"
TREES = ("backend/app", "backend/alembic", "frontend/public")
FILES = ("backend/alembic.ini", "backend/requirements-cloud.txt",
         "scripts/verify-local-models.py", "deploy/modal_app.py", "deploy/MODAL-DEPLOYMENT.md")
REQUIRED_FILES = frozenset((*FILES, "backend/app/main.py", "backend/app/database.py",
                            "backend/app/deployment/modal_gateway.py", "backend/alembic/env.py"))
CODE_SUFFIXES = frozenset({".py", ".json", ".yaml", ".yml", ".txt", ".md", ".html", ".j2", ".jinja2"})
PUBLIC_SUFFIXES = frozenset({".json", ".txt", ".md", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif",
                             ".ico", ".mp4", ".webm", ".mov", ".mkv", ".wav", ".mp3", ".flac", ".ogg",
                             ".m4a", ".aac", ".pdf", ".docx", ".ttf", ".otf", ".woff", ".woff2", ".csv"})
PRIVATE_PARTS = frozenset({".git", ".vercel", ".venv", "venv", "node_modules", ".next", "__pycache__",
                           ".pytest_cache", ".local-vision", ".local-tools", ".external", "uploads", "logs",
                           "runtime", "test-results", "playwright-report"})
PRIVATE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3", ".log", ".pyc", ".pem", ".key", ".p12", ".pfx",
                              ".jks", ".keystore", ".zip", ".tsbuildinfo", ".pth", ".safetensors"})
PRIVATE_NAMES = frozenset({"credentials", "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml",
                           "token.json", "tokens.json", "id_rsa", "id_ed25519", "id_ecdsa"})
# Attribution files are explicit; no additional model or training directory is copied.
MODEL_NOTICES = ("aigc/MODEL_CARD.md", "aigc/community/LICENSE", "audio/LICENSE", "audio/NOTICE",
                 "audio/SILERO_LICENSE", "audio/MODEL_CARD.md", "ocr/LICENSE", "ocr/README.md",
                 "vision/YOLOX-LICENSE", "vision/YuNet-LICENSE", "vision/Norfair-LICENSE")


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def reject_links(path: Path) -> None:
    for candidate in (path, *path.parents):
        if is_link(candidate):
            raise ValueError(f"Release refuses a symbolic link or junction: {candidate}")


def safe_relative(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError("Manifest contains an invalid relative path.")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("Manifest paths must stay within their model directory.")
    return path.as_posix()


def private(path: Path) -> bool:
    parts = [part.lower() for part in path.parts]
    name = parts[-1] if parts else ""
    # This is application source, not generated runtime history.
    skill_runtime = parts[:4] == ["backend", "app", "skills", "runtime"]
    return (any((part in PRIVATE_PARTS and not (skill_runtime and index == 3))
                or part.startswith(".env") for index, part in enumerate(parts))
            or name in PRIVATE_NAMES or path.suffix.lower() in PRIVATE_SUFFIXES
            or bool(re.search(r"\.(?:db|sqlite|sqlite3)(?:-|\.)|\.log(?:\.|$)", name))
            or name.endswith(("~", ".bak", ".backup", ".swp", ".swo")))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def model_files(root: Path) -> tuple[set[str], dict[str, str]]:
    """Resolve only runtime weights and the configuration referenced by each manifest."""
    selected: set[str] = set()
    expected: dict[str, str] = {}

    def add(category: str, value: str, sha256: str | None = None) -> None:
        relative = "backend/models/" + category + "/" + safe_relative(value)
        path = root / relative
        reject_links(path)
        if not path.is_file():
            raise ValueError(f"Required model/config is missing: {relative}")
        if path.suffix.lower() not in {".onnx", ".json"}:
            raise ValueError(f"Only CPU ONNX weights and JSON configuration are accepted: {relative}")
        if sha256 is not None:
            if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
                raise ValueError(f"Invalid model SHA-256 in manifest: {relative}")
            if digest(path) != sha256:
                raise ValueError(f"Model/config SHA-256 mismatch: {relative}")
            expected[relative] = sha256
        selected.add(relative)

    manifests = {}
    for category in ("aigc", "vision", "ocr", "audio"):
        add(category, "manifest.json")
        manifests[category] = json.loads((root / f"backend/models/{category}/manifest.json").read_text(encoding="utf-8"))
    for item in manifests["aigc"].values():
        add("aigc", item["file"], item["sha256"])
        add("aigc", item["config"])
        # The face runtime uses this fallback when the manifest omits its preprocessor.
        add("aigc", item.get("preprocessor", "preprocessor_config.json"), item.get("preprocessor_sha256"))
    for category in ("vision", "ocr"):
        for item in manifests[category]["models"]:
            add(category, item.get("file", item.get("filename")), item["sha256"])
    audio = manifests["audio"]
    for item in (audio, audio["vad"]):
        add("audio", item["file"], item["sha256"])
    for notice in MODEL_NOTICES:
        path = root / "backend/models" / notice
        reject_links(path)
        if path.is_file():
            selected.add("backend/models/" + notice)
    return selected, expected


def release_files(root: Path) -> tuple[list[Path], dict[str, str]]:
    reject_links(root.absolute())
    selected, model_hashes = model_files(root)

    def visit(path: Path, base: str) -> None:
        # Refuse links even when their filename would otherwise be excluded.
        reject_links(path)
        relative = path.relative_to(root)
        if private(relative):
            return
        if path.is_dir():
            for child in sorted(path.iterdir()):
                visit(child, base)
        elif path.is_file() and path.suffix.lower() in (PUBLIC_SUFFIXES if base == "frontend/public" else CODE_SUFFIXES):
            selected.add(relative.as_posix())

    for tree in TREES:
        path = root / tree
        reject_links(path)
        if not path.is_dir():
            raise ValueError(f"Required release directory is missing: {tree}")
        visit(path, tree)
    for relative in FILES:
        path = root / relative
        reject_links(path)
        if path.is_file():
            selected.add(relative)
    missing = REQUIRED_FILES - selected
    if missing:
        raise ValueError("Required release files are missing: " + ", ".join(sorted(missing)))
    return [root / relative for relative in sorted(selected)], model_hashes


def prepare(output: Path, *, root: Path = ROOT) -> dict:
    reject_links(root.absolute())
    source = root.resolve()
    requested = output.expanduser().absolute()
    reject_links(requested)
    destination = requested.resolve()
    if destination == source or source in destination.parents:
        raise ValueError("Output must be a new directory outside the source repository.")
    if destination.exists():
        raise FileExistsError(f"Output already exists; nothing was overwritten: {destination}")
    # Validate every input, including model hashes, before creating the destination.
    files, model_hashes = release_files(source)
    destination.mkdir(parents=True, exist_ok=False)
    entries = []
    for path in files:
        reject_links(path)
        relative = path.relative_to(source).as_posix()
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target, follow_symlinks=False)
        checksum = digest(target)
        if relative in model_hashes and checksum != model_hashes[relative]:
            raise ValueError(f"Model changed during preparation; release must not be deployed: {relative}")
        entries.append({"path": relative, "bytes": target.stat().st_size, "sha256": checksum})
    manifest = {
        "schema": SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "fastapi_backend_cpu_models_public_fixtures",
        "app_name": "lexflow-free-demo", "secret_name": "lexflow-free-demo",
        "volume_name": "lexflow-demo-originals", "model_file_count": len(model_hashes),
        "file_count": len(entries), "total_bytes": sum(item["bytes"] for item in entries),
        "manifest_excluded_from_file_hashes": True,
        "excluded": ["environment_files", "local_databases", "uploaded_originals", "runtime_history",
                     "logs", "credentials", "installed_runtimes", "training_weights", "unused_models", ".git"],
        "files": entries,
    }
    (destination / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory outside this source repository")
    args = parser.parse_args()
    try:
        manifest = prepare(args.output)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Preparation stopped: {error}\n")
    print(json.dumps({"output": str(args.output.absolute()), "files": manifest["file_count"],
                      "bytes": manifest["total_bytes"], "model_files": manifest["model_file_count"],
                      "uploaded": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
