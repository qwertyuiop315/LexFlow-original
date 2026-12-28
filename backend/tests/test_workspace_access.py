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


def test_workspace_access_token_may_contain_chinese(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "办公室访问口令")
    client = TestClient(main.app)

    def verify(token: str) -> int:
        # 请求头里只能放字节，页面把口令按 UTF-8 发送。
        return client.post(
            "/access/verify", headers={"X-LexFlow-Access": token.encode()}
        ).status_code

    assert verify("办公室访问口令") == 200
    assert verify("记错的口令") == 401
    assert verify("deployment-secret") == 401


@pytest.mark.parametrize("configured", ["deployment-secret", "管理后台口令"])
def test_admin_token_with_chinese_is_checked_not_crashed(
    configured: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ADMIN_SETTINGS_TOKEN", configured)
    client = TestClient(main.app)

    refused = client.get("/admin/integrations", headers={"X-Admin-Token": "记错的口令".encode()})
    allowed = client.get("/admin/integrations", headers={"X-Admin-Token": configured.encode()})

    assert refused.status_code == 403
    assert allowed.status_code == 200


def test_browser_can_read_why_it_was_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")

    denied = TestClient(main.app).get(
        "/cases/overview", headers={"Origin": "http://localhost:3000"}
    )

    assert denied.status_code == 401
    # 少了这个头，浏览器不让页面读到 401，用户看到的是网络错误。
    assert denied.headers["access-control-allow-origin"] == "http://localhost:3000"


@pytest.mark.parametrize(
    ("environment", "origin"),
    [
        ({}, "http://localhost:3001"),
        ({"CORS_ORIGINS": "https://a.example.com https://b.example.com"}, "https://b.example.com"),
        ({"CORS_ORIGIN_REGEX": r"https://.*\.example\.com"}, "https://preview.example.com"),
    ],
)
def test_local_engine_allows_the_same_origins_as_the_api(
    environment: dict[str, str], origin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    client = TestClient(main.app)

    assert client.get("/vision/status", headers={"Origin": origin}).status_code == 200
    stranger = client.get("/vision/status", headers={"Origin": "https://stranger.invalid"})
    assert stranger.status_code == 403
