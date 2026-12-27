from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

import main as mounted
from app import main
from app.api import system as system_api
from app.services.startup_checks import verify_runtime_configuration

PRODUCTION_SECURITY = {
    "LEXFLOW_ENV": "production",
    "LEXFLOW_ACCESS_TOKEN": "workspace-secret-at-least-24",
    "ADMIN_SETTINGS_TOKEN": "admin-secret-at-least-24-chars",
    "API_KEY_ENCRYPTION_SECRET": Fernet.generate_key().decode("ascii"),
    "LEXFLOW_SEED_DEMO": "false",
    "ALLOW_LOCAL_AI_FALLBACK": "false",
    "STORAGE_PROVIDER": "r2",
    "S3_ENDPOINT_URL": "https://example.invalid",
    "S3_ACCESS_KEY_ID": "test-access-key",
    "S3_SECRET_ACCESS_KEY": "test-secret-key",
    "S3_BUCKET_NAME": "lexflow-private",
}


def test_runtime_security_allows_development_defaults() -> None:
    verify_runtime_configuration({})


def test_runtime_security_accepts_complete_production_configuration() -> None:
    verify_runtime_configuration(PRODUCTION_SECURITY)


@pytest.mark.parametrize(
    "missing",
    ["LEXFLOW_ACCESS_TOKEN", "ADMIN_SETTINGS_TOKEN", "API_KEY_ENCRYPTION_SECRET"],
)
def test_runtime_security_rejects_missing_production_secret(missing: str) -> None:
    environment = {**PRODUCTION_SECURITY, missing: ""}

    with pytest.raises(RuntimeError, match=missing):
        verify_runtime_configuration(environment)


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("LEXFLOW_SEED_DEMO", "LEXFLOW_SEED_DEMO"),
        ("ALLOW_LOCAL_AI_FALLBACK", "ALLOW_LOCAL_AI_FALLBACK"),
    ],
)
def test_runtime_security_rejects_unsafe_production_mode(name: str, message: str) -> None:
    environment = {**PRODUCTION_SECURITY, name: "true"}

    with pytest.raises(RuntimeError, match=message):
        verify_runtime_configuration(environment)


@pytest.mark.parametrize("name", ["LEXFLOW_ACCESS_TOKEN", "ADMIN_SETTINGS_TOKEN"])
def test_runtime_security_rejects_short_production_token(name: str) -> None:
    environment = {**PRODUCTION_SECURITY, name: "too-short"}

    with pytest.raises(RuntimeError, match=name):
        verify_runtime_configuration(environment)


def test_runtime_security_rejects_invalid_encryption_key() -> None:
    environment = {**PRODUCTION_SECURITY, "API_KEY_ENCRYPTION_SECRET": "not-a-fernet-key"}

    with pytest.raises(RuntimeError, match="API_KEY_ENCRYPTION_SECRET"):
        verify_runtime_configuration(environment)


def test_runtime_security_rejects_ephemeral_production_storage() -> None:
    environment = {**PRODUCTION_SECURITY, "STORAGE_PROVIDER": "local"}

    with pytest.raises(RuntimeError, match="临时本地存储"):
        verify_runtime_configuration(environment)


def test_runtime_security_allows_explicit_ephemeral_demo_storage() -> None:
    environment = {
        **PRODUCTION_SECURITY,
        "STORAGE_PROVIDER": "local",
        "ALLOW_EPHEMERAL_STORAGE": "true",
    }

    verify_runtime_configuration(environment)


def test_runtime_security_rejects_incomplete_object_storage() -> None:
    environment = {**PRODUCTION_SECURITY, "S3_BUCKET_NAME": ""}

    with pytest.raises(RuntimeError, match="S3_BUCKET_NAME"):
        verify_runtime_configuration(environment)


def test_workspace_access_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LEXFLOW_ACCESS_TOKEN", raising=False)

    assert system_api.access_status() == {"required": False}
    assert system_api.verify_access() == {"verified": True}


def test_workspace_access_accepts_matching_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")

    assert system_api.access_status() == {"required": True}
    assert system_api.verify_access("deployment-secret") == {"verified": True}


def test_workspace_access_rejects_invalid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")

    with pytest.raises(HTTPException) as caught:
        system_api.verify_access("incorrect")

    assert caught.value.status_code == 401
    assert caught.value.detail["code"] == "WORKSPACE_ACCESS_DENIED"


def test_workspace_access_middleware_protects_business_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")

    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/access/status").json() == {"required": True}
        denied = client.get("/cases/overview")
        allowed = client.get(
            "/cases/overview",
            headers={"X-LexFlow-Access": "deployment-secret"},
        )

    assert denied.status_code == 401
    assert denied.json()["detail"]["code"] == "WORKSPACE_ACCESS_REQUIRED"
    assert allowed.status_code == 200


def test_the_same_paths_stay_open_when_mounted_under_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")
    client = TestClient(mounted.app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/access/status").json() == {"required": True}
    assert client.get("/api/cases/overview").status_code == 401


@pytest.mark.parametrize("host", ["x/health?", "x/pocket/knowledge?"])
def test_a_forged_host_does_not_open_the_door(host: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")
    client = TestClient(main.app)

    assert client.get("/cases/overview", headers={"Host": host}).status_code == 401
    assert client.post("/pocket/handoffs", headers={"Host": host}).status_code == 401
