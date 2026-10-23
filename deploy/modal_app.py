"""Modal CPU deployment. Use only an isolated scripts/prepare-modal.py release."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys


ROOT = Path(os.getenv("LEXFLOW_RELEASE_ROOT", Path(__file__).resolve().parents[1]))
MANIFEST_NAME = "modal-release-manifest.json"
APP_NAME = "lexflow-free-demo"
SECRET_NAME = "lexflow-free-demo"
VOLUME_NAME = "lexflow-demo-originals"
REQUIRED_SECRETS = ("DATABASE_URL", "LEXFLOW_ACCESS_TOKEN", "ADMIN_SETTINGS_TOKEN", "API_KEY_ENCRYPTION_SECRET")
RESOURCES = {"cpu": 2, "memory": 16384, "max_containers": 1, "min_containers": 0,
             "buffer_containers": 0, "scaledown_window": 60, "timeout": 1200, "startup_timeout": 300}


def release_metadata(root: Path = ROOT, *, verify_hashes: bool = True) -> dict:
    """Local validation only: no Modal client, remote call, model inference or DB access."""
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError("Prepare an isolated release with scripts/prepare-modal.py before deploying.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "lexflow.modal.cpu-release.v1":
        raise ValueError("Unexpected Modal release manifest schema.")
    names = set()
    for entry in manifest["files"]:
        value = entry["path"]
        relative = PurePosixPath(value)
        if (not value or relative.is_absolute() or "\\" in value or ":" in value
                or any(part in {"", ".", ".."} for part in value.split("/")) or value in names):
            raise ValueError("Release manifest contains an invalid or duplicate path.")
        names.add(value)
        path = root / relative
        for candidate in (path, *path.parents):
            if candidate.is_symlink() or candidate.is_junction():
                raise ValueError("Release contains a symbolic link or junction.")
        if not path.is_file() or path.stat().st_size != entry["bytes"]:
            raise ValueError(f"Release file missing or changed: {value}")
        if verify_hashes:
            with path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != entry["sha256"]:
                raise ValueError(f"Release hash mismatch: {value}")
    required = {"backend/app/main.py", "backend/app/deployment/modal_gateway.py", "backend/alembic/env.py",
                "backend/alembic.ini", "backend/requirements-cloud.txt", "scripts/verify-local-models.py",
                "deploy/modal_app.py"}
    if not required <= names or manifest["file_count"] != len(names):
        raise ValueError("Release manifest is incomplete.")
    if manifest["total_bytes"] != sum(item["bytes"] for item in manifest["files"]):
        raise ValueError("Release manifest byte count is invalid.")
    # Do not let an added .env/cache/credential file enter a directory upload.
    for path in root.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError("Release contains a symbolic link or junction.")
        if path.is_file() and path.relative_to(root).as_posix() not in names | {MANIFEST_NAME}:
            # Python itself may create these when the deployment module is imported.
            if "__pycache__" in path.parts and path.suffix == ".pyc":
                continue
            raise ValueError(f"Unlisted file in isolated release: {path.relative_to(root)}")
    return manifest


def metadata_summary(manifest: dict) -> dict:
    return {"app_name": APP_NAME, "secret_name": SECRET_NAME, "volume_name": VOLUME_NAME,
            "resources": RESOURCES, "max_concurrent_requests": 16, "gpu": None,
            "required_secret_names": list(REQUIRED_SECRETS), "model_files": manifest["model_file_count"],
            "files": manifest["file_count"], "bytes": manifest["total_bytes"],
            "remote_calls": 0, "monthly_budget_configured_by_this_module": False}


def start_backend():
    """Start the existing production API as one private, non-proxy-trusting worker."""
    import subprocess
    import time
    from urllib.error import URLError
    from urllib.request import urlopen

    missing = [name for name in REQUIRED_SECRETS if not os.getenv(name, "").strip()]
    if missing:
        raise RuntimeError("Missing Modal Secret keys: " + ", ".join(missing))
    if not os.environ["DATABASE_URL"].startswith(("postgresql://", "postgresql+psycopg2://", "postgres://")):
        raise RuntimeError("Modal deployment requires a persistent PostgreSQL DATABASE_URL.")
    Path("/data/uploads").mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "/app/scripts/verify-local-models.py"], check=True, timeout=120)
    subprocess.run([sys.executable, "-m", "alembic", "-c", "/app/backend/alembic.ini", "upgrade", "head"],
                   cwd="/app/backend", check=True, timeout=180)
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000",
         "--workers", "1", "--no-proxy-headers", "--no-access-log"], cwd="/app/backend")
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("LexFlow production API did not start; inspect the container startup log.")
            try:
                with urlopen("http://127.0.0.1:8000/health", timeout=2) as response:
                    if response.status == 200:
                        return process
            except (URLError, TimeoutError):
                pass
            time.sleep(0.25)
        raise RuntimeError("LexFlow API startup timed out.")
    except BaseException:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        raise


def api():
    """Construct the public gateway when Modal starts a container."""
    import subprocess
    from app.deployment.modal_gateway import create_gateway

    state = {"process": None}

    def start():
        state["process"] = start_backend()

    def stop():
        process = state["process"]
        try:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        finally:
            originals.commit()

    return create_gateway(start_backend=start, stop_backend=stop, commit_volume=originals.commit,
                          task_timeout=1100.0)


def configure_app():
    """Build Modal definitions lazily so --check has no SDK or network side effects."""
    import modal

    manifest = release_metadata(verify_hashes=modal.is_local())
    # Whitelist mounts from the signed-by-hash local manifest. Even files added
    # after the validation pass cannot be accidentally included by add_local_dir.
    listed = {entry["path"] for entry in manifest["files"]}

    def ignore_unlisted(base: str):
        directory = (ROOT / base).resolve()

        def ignore(path: Path) -> bool:
            candidate = path if path.is_absolute() else directory / path
            try:
                relative = candidate.relative_to(directory).as_posix()
            except ValueError:
                return True
            name = base + "/" + relative
            return not (name in listed or any(value.startswith(name.rstrip("/") + "/") for value in listed))
        return ignore

    image = (modal.Image.debian_slim(python_version="3.12")
             .apt_install("ffmpeg", "libgomp1", "libglib2.0-0", "libgl1", "fonts-noto-cjk")
             .pip_install_from_requirements(str(ROOT / "backend/requirements-cloud.txt"))
             .env({"LEXFLOW_RELEASE_ROOT": "/app", "PYTHONPATH": "/app/backend:/app/deploy:/app",
                   "LEXFLOW_ENV": "production", "STORAGE_PROVIDER": "local",
                   "ALLOW_PERSISTENT_LOCAL_STORAGE": "true", "UPLOAD_DIR": "/data/uploads",
                   "LEXFLOW_LOCAL_VISION": "true", "LEXFLOW_LOCAL_OCR": "true",
                   "ALLOW_LOCAL_AI_FALLBACK": "false", "LEXFLOW_SEED_DEMO": "false",
                   "LEXFLOW_FFMPEG": "/usr/bin/ffmpeg", "OMP_NUM_THREADS": "2",
                   "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}))
    for base in ("backend", "frontend/public", "scripts", "deploy"):
        image = image.add_local_dir(ROOT / base, "/app/" + base, copy=True, ignore=ignore_unlisted(base))
    image = (image.add_local_file(ROOT / MANIFEST_NAME, "/app/" + MANIFEST_NAME, copy=True)
             .run_commands("python /app/scripts/verify-local-models.py"))
    global originals
    originals = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
    application = modal.App(APP_NAME, include_source=False)
    # A module-level binding is necessary for Modal's remote function import.
    globals()["api"] = application.function(
        image=image, secrets=[modal.Secret.from_name(SECRET_NAME)], volumes={"/data": originals},
        include_source=False, **RESOURCES)(
            modal.concurrent(max_inputs=16)(modal.asgi_app(label="lexflow-free-demo")(api)))
    return application


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate the package locally without calling Modal")
    args = parser.parse_args()
    if not args.check:
        parser.error("Use --check, or run: modal deploy deploy/modal_app.py")
    print(json.dumps(metadata_summary(release_metadata()), ensure_ascii=False, indent=2))
else:
    app = configure_app()
