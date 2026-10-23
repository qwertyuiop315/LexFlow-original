from __future__ import annotations

import json
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import main as vercel_entrypoint
from app.main import app as core_app
from app import database


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_vercel_services_routes_frontend_and_backend() -> None:
    config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))

    assert config == {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "services": {
            "frontend": {
                "root": "frontend/",
                "framework": "nextjs",
            },
            "backend": {
                "root": "backend/",
                "entrypoint": "main:app",
                "framework": "fastapi",
                "functions": {
                    "**/*.py": {"maxDuration": 60},
                },
            },
        },
        "rewrites": [
            {
                "source": "/api/:path*",
                "destination": {"service": "backend"},
            },
            {
                "source": "/(.*)",
                "destination": {"service": "frontend"},
            },
        ],
    }


def test_vercel_entrypoint_mounts_core_app_at_preserved_api_path() -> None:
    response = TestClient(vercel_entrypoint.app).get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_backend_routes_remain_unprefixed_for_local_uvicorn() -> None:
    route_paths = {route.path for route in core_app.routes}

    assert "/health" in route_paths
    assert "/api/health" not in route_paths


def test_vercel_wrapper_runs_mounted_application_lifespan() -> None:
    events: list[str] = []

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        events.append("startup")
        yield
        events.append("shutdown")

    application = FastAPI(lifespan=lifespan)

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    wrapper = vercel_entrypoint.create_vercel_app(application)
    with TestClient(wrapper) as client:
        assert client.get("/api/health").json() == {"status": "ok"}

    assert events == ["startup", "shutdown"]


def test_postgres_database_url_does_not_create_local_data_directory(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_directory = tmp_path / "read-only-source" / "data"
    monkeypatch.setattr(database, "DATA_DIR", data_directory)

    url = database.resolve_database_url(
        {"DATABASE_URL": "postgres://user:password@example.invalid/lexflow"}
    )

    assert url.startswith("postgresql://")
    assert not data_directory.exists()


def test_sqlite_fallback_creates_local_data_directory(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_directory = tmp_path / "backend" / "data"
    monkeypatch.setattr(database, "DATA_DIR", data_directory)

    url = database.resolve_database_url({})

    assert url == f"sqlite:///{data_directory / 'lexflow.db'}"
    assert data_directory.is_dir()


@pytest.mark.parametrize(
    "environment",
    [
        {"LEXFLOW_ENV": "production"},
        {"LEXFLOW_ENV": "prod"},
        {"VERCEL": "1"},
    ],
)
def test_hosted_runtime_without_database_url_fails_closed(
    environment: dict[str, str],
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_directory = tmp_path / "backend" / "data"
    monkeypatch.setattr(database, "DATA_DIR", data_directory)

    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        database.resolve_database_url(environment)

    assert not data_directory.exists()


def test_vercel_python_project_declares_runtime_dependencies() -> None:
    config = tomllib.loads(
        (PROJECT_ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = config["project"]

    assert project["requires-python"] == ">=3.12,<3.13"
    dependencies = project["dependencies"]
    assert "fastapi==0.115.6" in dependencies
    assert "psycopg2-binary==2.9.10" in dependencies
    assert "cryptography==50.0.0" in dependencies
