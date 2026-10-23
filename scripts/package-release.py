"""Build a source/model release using explicit roots, with no local work data."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ("backend/app", "backend/alembic", "backend/models", "backend/tests",
               "frontend/app", "frontend/components", "frontend/lib", "frontend/public",
               "frontend/scripts", "frontend/e2e", "scripts", "deploy")
ROOT_FILES = {"README.md", "DEPLOYMENT.md", "LOCAL-WINDOWS.md", "LOCAL-ACCEPTANCE.md",
              "RECORDING-GUIDE.md", "THIRD-PARTY-NOTICE.md", "CLOUD-DEPLOYMENT.md", "LICENSE",
              "Dockerfile", ".dockerignore", "compose.yaml", "render.yaml", "vercel.json",
              "启动本地工作台.cmd", "停止本地工作台.cmd", "打包本地工作台.cmd"}
PRIVATE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".pyc", ".log", ".pem", ".key", ".zip", ".tsbuildinfo"}
PRIVATE_PARTS = {"__pycache__", ".venv", "node_modules", ".next", ".pytest_cache", ".local-vision", ".local-tools", ".external", "uploads", "test-results"}


def allowed(path: Path):
    name = path.name
    if any(part in PRIVATE_PARTS for part in path.parts) or path.suffix.lower() in PRIVATE_SUFFIXES:
        return False
    if name.startswith(".env") and name != ".env.example":
        return False
    value = path.as_posix()
    if value in ROOT_FILES:
        return True
    if any(value.startswith(directory + "/") for directory in DIRECTORIES):
        return True
    if path.parent.as_posix() == "backend":
        return name in {"alembic.ini", "pyproject.toml", "uv.lock", "Dockerfile", ".dockerignore", ".env.example"} or (name.startswith("requirements") and path.suffix == ".txt")
    if path.parent.as_posix() == "frontend":
        return path.suffix in {".json", ".yaml", ".mjs", ".ts"}
    return False


def needed_model_binaries(root):
    directory = root / "backend/models"
    required = set()
    for item in json.loads((directory / "aigc/manifest.json").read_text(encoding="utf-8")).values():
        required.add("backend/models/aigc/" + item["file"])
    for category in ("vision", "ocr"):
        for item in json.loads((directory / category / "manifest.json").read_text(encoding="utf-8"))["models"]:
            required.add(f"backend/models/{category}/" + item.get("file", item.get("filename")))
    audio = json.loads((directory / "audio/manifest.json").read_text(encoding="utf-8"))
    required.update("backend/models/audio/" + item["file"] for item in (audio, audio["vad"]))
    return required


def release_files(root):
    candidates = list(root.iterdir())
    for directory in DIRECTORIES:
        base = root / directory
        if base.is_symlink():
            raise ValueError(f"Release refuses linked directory: {directory}")
        if base.exists():
            candidates.extend(base.rglob("*"))
    for directory in ("backend", "frontend"):
        if (root / directory).exists():
            candidates.extend((root / directory).iterdir())
    result = []
    for path in sorted(set(candidates)):
        relative = path.relative_to(root)
        if not allowed(relative):
            continue
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Release refuses link: {relative}")
        if path.is_file():
            result.append(path)
    return result


def build(version: str, destination: Path, root=ROOT):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version):
        raise ValueError("Invalid release version")
    subprocess.run([sys.executable, str(root / "scripts/verify-local-models.py")], check=True)
    required_binaries = needed_model_binaries(root)
    files = [path for path in release_files(root) if not ("models" in path.parts and path.suffix in {".onnx", ".pth", ".safetensors"} and path.relative_to(root).as_posix() not in required_binaries)]
    names = {path.relative_to(root).as_posix() for path in files}
    required = {"README.md", "LOCAL-WINDOWS.md", "backend/pyproject.toml", "backend/uv.lock",
                "backend/alembic.ini", "frontend/package.json", "frontend/pnpm-lock.yaml", "scripts/start-local-windows.ps1"} | required_binaries
    missing = required - names
    if missing:
        raise ValueError("Missing release files: " + ", ".join(sorted(missing)))
    secret = re.compile(rb"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{24,}|xox[baprs]-[A-Za-z0-9-]{24,}")
    entries = []
    for path in files:
        if path.stat().st_size < 2_000_000 and path.suffix in {".py", ".ts", ".tsx", ".json", ".yaml", ".md", ".sh", ".ps1", ".mjs"} and secret.search(path.read_bytes()):
            raise ValueError(f"Possible embedded credential in {path.relative_to(root)} (value withheld)")
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        entries.append({"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": digest})
    destination.mkdir(parents=True, exist_ok=True)
    basename = f"lexflow-{version}"
    archive = destination / f"{basename}.zip"
    if archive.exists():
        raise ValueError(f"Release already exists: {archive.name}; choose a new version")
    manifest = {"schema": "lexflow.release.v1", "version": version, "created": datetime.now(timezone.utc).isoformat(),
                "type": "source_and_cpu_inference_models", "install_requires_network": True,
                "scope": "Windows local preview; cloud configuration requires separate deployment acceptance",
                "excluded": ["local databases", "uploaded originals", "history", "logs", "secrets", "installed runtimes", "unused training weights"],
                "files": entries}
    temporary = archive.with_suffix(".zip.part")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=1) as bundle:
            for path in files:
                bundle.write(path, basename + "/" + path.relative_to(root).as_posix())
            bundle.writestr(basename + "/RELEASE-MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        with ZipFile(temporary) as bundle:
            corrupt = bundle.testzip()
            if corrupt:
                raise ValueError(f"Corrupt ZIP member: {corrupt}")
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    archive.with_suffix(".manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"archive": str(archive), "bytes": archive.stat().st_size, "files": len(files), "sha256": digest}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", default=datetime.now().strftime("%Y%m%d") + "-local-preview")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        build(args.version, args.output)
    except (ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Packaging stopped: {error}\n")
