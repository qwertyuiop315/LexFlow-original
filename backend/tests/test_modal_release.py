"""Release boundary checks; no real models, cloud services or deployment are used."""

import hashlib
import importlib.util
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "prepare_modal_release", REPOSITORY / "scripts/prepare-modal.py"
)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def write(root: Path, name: str, value: bytes | str = b"fixture") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value.encode() if isinstance(value, str) else value)
    return path


def model(root: Path, category: str, name: str) -> dict:
    content = (category + "/" + name).encode()
    write(root, "backend/models/" + category + "/" + name, content)
    return {"file": name, "sha256": hashlib.sha256(content).hexdigest()}


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    for name in release.REQUIRED_FILES:
        write(root, name)
    write(root, "deploy/modal_app.py", (REPOSITORY / "deploy/modal_app.py").read_bytes())
    write(root, "frontend/public/sample-videos/demo.mp4", b"public video")
    general = model(root, "aigc", "siglip/model.onnx")
    general.update(config="siglip/config.json", preprocessor="siglip/preprocessor_config.json")
    write(root, "backend/models/aigc/" + general["config"], "{}")
    config = write(root, "backend/models/aigc/" + general["preprocessor"], "{}")
    general["preprocessor_sha256"] = hashlib.sha256(config.read_bytes()).hexdigest()
    face = model(root, "aigc", "face.onnx")
    face["config"] = "config.json"
    write(root, "backend/models/aigc/config.json", "{}")
    write(root, "backend/models/aigc/preprocessor_config.json", "{}")
    write(root, "backend/models/aigc/manifest.json", json.dumps({"general": general, "face": face}))
    for category in ("vision", "ocr"):
        item = model(root, category, category + ".onnx")
        if category == "vision":
            item["filename"] = item.pop("file")
        write(root, f"backend/models/{category}/manifest.json", json.dumps({"models": [item]}))
    audio = model(root, "audio", "aasist.onnx")
    audio["vad"] = model(root, "audio", "silero.onnx")
    write(root, "backend/models/audio/manifest.json", json.dumps(audio))
    return root


def test_release_copies_only_runtime_models_and_public_sources(source, tmp_path):
    private_names = [
        ".env",
        "backend/.env.production",
        "backend/lexflow.db",
        "backend/uploads/original.mp4",
        "backend/app/.env",
        "backend/app/key.pem",
        "backend/app/session.sqlite-wal",
        "backend/app/credentials.json",
        "backend/app/__pycache__/cached.pyc",
        "backend/app/logs/request.json",
        "frontend/public/.env.local",
        "frontend/public/uploads/private.mp4",
        "frontend/public/secret.db",
        "backend/models/aigc/old.onnx",
        "backend/models/aigc/siglip/model.safetensors",
        ".git/config",
        "backend/.venv/pyvenv.cfg",
    ]
    for name in private_names:
        write(source, name, b"do not copy")
    destination = tmp_path / "release"
    manifest = release.prepare(destination, root=source)
    actual = {item["path"] for item in manifest["files"]}
    assert not actual.intersection(private_names)
    assert "frontend/public/sample-videos/demo.mp4" in actual
    assert "backend/models/aigc/preprocessor_config.json" in actual
    assert "backend/models/aigc/siglip/model.onnx" in actual
    assert manifest["model_file_count"] == 7  # Six ONNX files and one hashed preprocessor.
    assert manifest["file_count"] == len(actual)
    assert manifest["total_bytes"] == sum((destination / name).stat().st_size for name in actual)
    for entry in manifest["files"]:
        path = destination / entry["path"]
        assert entry["bytes"] == path.stat().st_size
        assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_output_must_be_new_and_outside_repository(source, tmp_path):
    with pytest.raises(ValueError, match="outside"):
        release.prepare(source / "dist", root=source)
    existing = tmp_path / "existing"
    existing.mkdir()
    sentinel = write(existing, "keep.txt", "unchanged")
    with pytest.raises(FileExistsError):
        release.prepare(existing, root=source)
    assert sentinel.read_text() == "unchanged"
    assert not (source / "dist").exists()


def test_skill_runtime_source_is_preserved_but_runtime_history_is_excluded(source, tmp_path):
    code = "backend/app/skills/runtime/policy.py"
    write(source, code, "class SkillExecutionPolicy: pass\n")
    private_names = [
        "backend/app/runtime/history.json",
        "frontend/public/runtime/history.json",
        "backend/app/skills/runtime/.env",
        "backend/app/skills/runtime/secret.db",
    ]
    for name in private_names:
        write(source, name, "private")
    manifest = release.prepare(tmp_path / "release", root=source)
    actual = {entry["path"] for entry in manifest["files"]}
    assert code in actual
    assert not actual.intersection(private_names)


def test_changed_model_is_rejected_before_creating_output(source, tmp_path):
    write(source, "backend/models/aigc/face.onnx", b"corrupt")
    destination = tmp_path / "release"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        release.prepare(destination, root=source)
    assert not destination.exists()


@pytest.mark.parametrize(
    "value", ["../../outside.onnx", "/outside.onnx", "C:/outside.onnx", "dir\\file.onnx"]
)
def test_model_manifest_cannot_escape_model_directory(source, tmp_path, value):
    path = source / "backend/models/aigc/manifest.json"
    data = json.loads(path.read_text())
    data["general"]["file"] = value
    path.write_text(json.dumps(data))
    destination = tmp_path / "release"
    with pytest.raises(ValueError):
        release.prepare(destination, root=source)
    assert not destination.exists()


def test_linked_source_is_rejected_even_when_private(source, tmp_path):
    target = write(tmp_path, "secret.txt", "private")
    try:
        (source / "backend/app/.env").symlink_to(target)
    except OSError:
        pytest.skip("Creating symlinks requires platform permission")
    with pytest.raises(ValueError, match="link"):
        release.prepare(tmp_path / "release", root=source)
    assert not (tmp_path / "release").exists()


def test_junction_or_link_output_ancestor_is_rejected(source, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    linked = tmp_path / "linked"
    if sys.platform == "win32":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(linked), str(target)], capture_output=True
        )
        if result.returncode:
            pytest.skip("Creating junctions is unavailable")
    else:
        linked.symlink_to(target, target_is_directory=True)
    try:
        with pytest.raises(ValueError, match="link"):
            release.prepare(linked / "release", root=source)
        assert not (target / "release").exists()
    finally:
        # Remove the link itself only, never recursively follow its target.
        if sys.platform == "win32":
            linked.rmdir()
        else:
            linked.unlink()


def test_check_is_local_and_detects_tampering(source, tmp_path, monkeypatch, capsys):
    destination = tmp_path / "release"
    release.prepare(destination, root=source)
    monkeypatch.setattr(sys, "argv", ["modal_app.py", "--check"])
    namespace = runpy.run_path(str(destination / "deploy/modal_app.py"), run_name="__main__")
    report = json.loads(capsys.readouterr().out)
    assert report["remote_calls"] == 0
    assert report["gpu"] is None
    assert report["resources"]["min_containers"] == 0
    assert report["resources"]["max_containers"] == 1
    assert report["resources"]["scaledown_window"] == 60
    write(destination, "frontend/public/sample-videos/demo.mp4", b"changed video")
    with pytest.raises(ValueError, match="changed|hash"):
        namespace["release_metadata"]()


def test_check_refuses_files_added_after_preparation(source, tmp_path, monkeypatch, capsys):
    destination = tmp_path / "release"
    release.prepare(destination, root=source)
    monkeypatch.setattr(sys, "argv", ["modal_app.py", "--check"])
    namespace = runpy.run_path(str(destination / "deploy/modal_app.py"), run_name="__main__")
    capsys.readouterr()
    write(destination, ".env", "private")
    with pytest.raises(ValueError, match="Unlisted"):
        namespace["release_metadata"]()
