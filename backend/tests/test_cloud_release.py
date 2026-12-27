"""Release boundaries and persistent storage are important deployment contracts."""

import importlib.util
from pathlib import Path

import pytest
from test_workspace_access import PRODUCTION_SECURITY

from app.services.startup_checks import verify_runtime_configuration

ROOT = Path(__file__).resolve().parents[2]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_accepts_explicit_persistent_volume(tmp_path):
    verify_runtime_configuration(
        {
            **PRODUCTION_SECURITY,
            "STORAGE_PROVIDER": "local",
            "ALLOW_PERSISTENT_LOCAL_STORAGE": "true",
            "UPLOAD_DIR": str(tmp_path),
        }
    )


@pytest.mark.parametrize("path", ["", "uploads"])
def test_persistent_storage_requires_absolute_path(path):
    with pytest.raises(RuntimeError, match="绝对路径"):
        verify_runtime_configuration(
            {
                **PRODUCTION_SECURITY,
                "STORAGE_PROVIDER": "local",
                "ALLOW_PERSISTENT_LOCAL_STORAGE": "true",
                "UPLOAD_DIR": path,
            }
        )


def test_cloud_config_never_overwrites_secrets(tmp_path):
    config = script("configure-cloud")
    target = tmp_path / ".env"
    config.configure("https://lexflow.example.com", target)
    original = target.read_bytes()
    with pytest.raises(FileExistsError):
        config.configure("https://other.example.com", target)
    assert target.read_bytes() == original
    assert "LEXFLOW_ACCESS_TOKEN=" in original.decode()


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.com",
        "https://example.com/api",
        "https://user:pass@example.com",
        "https://example.com\nSECRET=oops",
    ],
)
def test_cloud_config_rejects_unsafe_origin(tmp_path, origin):
    with pytest.raises(ValueError):
        script("configure-cloud").configure(origin, tmp_path / ".env")


def test_release_excludes_runtime_and_private_files():
    package = script("package-release")
    for path in [
        ".local-vision/uploads/a/result.json",
        ".local-tools/python.exe",
        "backend/.env",
        "backend/data/x.db",
        "frontend/node_modules/x.js",
        "frontend/.next/a.js",
        "frontend/public/.env",
        "frontend/public/bad.key",
    ]:
        assert not package.allowed(Path(path)), path
    for path in [
        "frontend/public/icon.png",
        "backend/app/main.py",
        "backend/tests/test_cloud_release.py",
        "backend/.env.example",
        "deploy/Caddyfile",
    ]:
        assert package.allowed(Path(path)), path


def test_release_rejects_symlink_outside_source(tmp_path):
    package = script("package-release")
    outside = tmp_path / "secret.txt"
    outside.write_text("private")
    root = tmp_path / "repo"
    (root / "frontend/public").mkdir(parents=True)
    link = root / "frontend/public/asset.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is not available on this Windows host")
    with pytest.raises(ValueError, match="link"):
        package.release_files(root)
