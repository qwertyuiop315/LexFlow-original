"""An isolated frontend package must preserve fixtures and exclude local state."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "prepare_vercel_frontend", ROOT / "scripts/prepare-vercel.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


def source_fixture(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    frontend = root / "frontend"
    for name in release.REQUIRED_FILES | {
        "components/Panel.tsx",
        "lib/api.ts",
        "scripts/media.mjs",
    }:
        path = frontend / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}" if name.endswith(".json") else "source fixture", encoding="utf-8")
    for name in [
        "public/icon.png",
        "public/ocr/case.pdf",
        "public/video/example.mp4",
        "public/audio/example.wav",
    ]:
        path = frontend / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"public fixture")
    return root


def test_copy_is_allowlisted_and_public_media_remains_available(tmp_path: Path):
    root = source_fixture(tmp_path)
    private = [
        "frontend/.env",
        "frontend/.env.production",
        "frontend/node_modules/private.js",
        "frontend/.next/private.js",
        "backend/app/main.py",
        "backend/data/cases.db",
        ".local-vision/uploads/original.media",
        "frontend/public/uploads/original.mp4",
        "frontend/public/cases.sqlite-wal",
        "frontend/public/trace.log.1",
        "frontend/public/signing.key",
        "frontend/public/credentials.json",
        "frontend/public/.env.example",
        "frontend/public/models/detector.onnx",
        "frontend/components/.env.local",
        "frontend/app/backend/original.txt",
        "frontend/e2e/private.ts",
        "frontend/unlisted.json",
    ]
    for name in private:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"must never be copied")
    destination = tmp_path / "package"
    manifest = release.prepare(destination, root=root)
    entries = {item["path"] for item in manifest["files"]}
    assert {
        "public/icon.png",
        "public/ocr/case.pdf",
        "public/video/example.mp4",
        "public/audio/example.wav",
    } <= entries
    assert "app/layout.tsx" in entries
    assert not any((destination / name.removeprefix("frontend/")).exists() for name in private)
    assert not (destination / "frontend").exists()
    assert manifest["ready_for_deploy"] is False
    assert manifest["missing_requirements"] == ["backend_origin"]
    assert "rewrites" not in json.loads((destination / "vercel.json").read_text())


@pytest.mark.parametrize(
    "value",
    [
        "",
        "http://backend.example.com",
        "https://backend.example.com/api",
        "https://user:pass@backend.example.com",
        "https://backend.example.com?token=x",
        "https://backend.example.com#x",
        "https://backend.example.com?",
        "https://backend.example.com#",
        "https://backend.example.com\nSECRET=x",
        " https://backend.example.com",
        "https://backend.example.com:",
        "https://backend.example.com:99999",
        "https://bad_host.example.com",
        "https://backend.example.com\\evil",
    ],
)
def test_backend_origin_rejects_paths_credentials_and_injected_configuration(value: str):
    with pytest.raises(ValueError):
        release.backend_origin(value)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://BACKEND.example.com/", "https://backend.example.com"),
        ("https://backend.example.com:8443", "https://backend.example.com:8443"),
        ("https://backend.example.com:443", "https://backend.example.com"),
        ("https://[2001:db8::1]:8443", "https://[2001:db8::1]:8443"),
    ],
)
def test_backend_origin_normalization(value: str, expected: str):
    assert release.backend_origin(value) == expected


def test_config_targets_complete_docker_api_and_manifest_hashes_every_payload_file(tmp_path: Path):
    root = source_fixture(tmp_path)
    original = (root / "frontend/next.config.mjs").read_bytes()
    destination = tmp_path / "package"
    manifest = release.prepare(destination, "https://backend.example.com/", root=root)
    config = json.loads((destination / "vercel.json").read_text())
    assert config["framework"] == "nextjs"
    assert config["rewrites"] == [
        {"source": "/api/:path*", "destination": "https://backend.example.com/api/:path*"}
    ]
    assert config["env"]["NEXT_PUBLIC_API_BASE"] == "/api"
    assert manifest["ready_for_deploy"] is True
    assert manifest["backend_verified"] is False
    assert manifest["missing_requirements"] == []
    assert manifest["file_count"] == len(manifest["files"])
    assert manifest["total_bytes"] == sum(item["bytes"] for item in manifest["files"])
    paths = {item["path"] for item in manifest["files"]}
    actual = {
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    }
    assert actual == paths | {release.MANIFEST_NAME}
    for item in manifest["files"]:
        payload = (destination / item["path"]).read_bytes()
        assert item["bytes"] == len(payload)
        assert item["sha256"] == hashlib.sha256(payload).hexdigest()
    assert (destination / "next.config.mjs").read_bytes() == original
    assert (root / "frontend/next.config.mjs").read_bytes() == original
    assert json.loads((destination / release.MANIFEST_NAME).read_text()) == manifest
    assert "4 MB" in (destination / release.README_NAME).read_text(encoding="utf-8")


@pytest.mark.parametrize("relative", ["frontend", "frontend/public/new", "backend/new", "."])
def test_output_cannot_be_inside_source(tmp_path: Path, relative: str):
    root = source_fixture(tmp_path)
    with pytest.raises(ValueError, match="outside"):
        release.prepare(root / relative, root=root)


def test_existing_destination_is_never_overwritten(tmp_path: Path):
    root = source_fixture(tmp_path)
    destination = tmp_path / "package"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_bytes(b"unchanged")
    with pytest.raises(FileExistsError):
        release.prepare(destination, root=root)
    assert list(destination.iterdir()) == [marker]
    assert marker.read_bytes() == b"unchanged"


@pytest.mark.parametrize(
    "link_name, directory", [("public/external.txt", False), ("public/linked", True)]
)
def test_input_symlinks_are_rejected_before_output_is_created(
    tmp_path: Path, link_name: str, directory: bool
):
    root = source_fixture(tmp_path)
    outside = tmp_path / "outside"
    if directory:
        outside.mkdir()
        (outside / "private.txt").write_bytes(b"private")
    else:
        outside.write_bytes(b"private")
    link = root / "frontend" / link_name
    try:
        link.symlink_to(outside, target_is_directory=directory)
    except OSError:
        pytest.skip("Symlink creation is not available on this Windows host")
    destination = tmp_path / "package"
    with pytest.raises(ValueError, match="linked"):
        release.prepare(destination, root=root)
    assert not destination.exists()


@pytest.mark.skipif(os.name != "nt", reason="Junction behavior is Windows specific")
def test_input_junction_is_rejected(tmp_path: Path):
    root = source_fixture(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_bytes(b"private")
    link = root / "frontend/public/linked"
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True
    )
    if completed.returncode:
        pytest.skip("Junction creation is not available on this Windows host")
    destination = tmp_path / "package"
    with pytest.raises(ValueError, match="linked"):
        release.prepare(destination, root=root)
    assert not destination.exists()


def test_invalid_origin_or_missing_required_file_leaves_no_output(tmp_path: Path):
    root = source_fixture(tmp_path)
    destination = tmp_path / "package"
    with pytest.raises(ValueError):
        release.prepare(destination, "http://backend.example.com", root=root)
    assert not destination.exists()
    (root / "frontend/app/page.tsx").unlink()
    with pytest.raises(ValueError, match="Required frontend"):
        release.prepare(destination, root=root)
    assert not destination.exists()


def test_cli_requires_an_explicit_output_directory():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/prepare-vercel.py")], capture_output=True, text=True
    )
    assert completed.returncode == 2
    assert "--output" in completed.stderr
