from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services import integration_status as service


def test_official_local_status_survives_actual_api_response_validation(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import schemas
    from app.api import admin as admin_api
    from app.database import get_db

    monkeypatch.setenv("LEGAL_RESEARCH_PROVIDER", "verified_catalog")
    monkeypatch.setenv("CASE_RETRIEVAL_PROVIDER", "verified_catalog")
    app = FastAPI()
    app.add_api_route(
        "/admin/integrations",
        admin_api.list_integrations,
        response_model=list[schemas.IntegrationStatusOut],
    )
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.get("/admin/integrations")
    assert response.status_code == 200
    rows = {item["code"]: item for item in response.json()}
    for code in ("legal_research", "case_retrieval"):
        assert rows[code]["configured"] is True
        assert rows[code]["mode"] == "local"
        assert not rows[code]["missing_fields"]
        assert "官方" in rows[code]["label"]


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_statuses_do_not_report_demo_services_as_live(db: Session) -> None:
    statuses = service.integration_statuses(
        db,
        environment={
            "LLM_PROVIDER": "deepseek",
            "LLM_MODEL": "deepseek-v4-flash",
            "LEGAL_RESEARCH_PROVIDER": "fake",
            "CASE_RETRIEVAL_PROVIDER": "fake",
        },
    )
    by_code = {item["code"]: item for item in statuses}

    assert by_code["llm"]["configured"] is False
    assert by_code["llm"]["mode"] == "unconfigured"
    assert by_code["legal_research"]["mode"] == "demo"
    assert by_code["case_retrieval"]["mode"] == "demo"
    assert "PKULAW_MCP_TOKEN" in by_code["legal_research"]["missing_fields"]


def test_statuses_expose_only_safe_configuration_metadata(db: Session) -> None:
    secret = "a-private-token-that-must-not-leak"
    statuses = service.integration_statuses(
        db,
        environment={
            "LLM_PROVIDER": "deepseek",
            "DEEPSEEK_API_KEY": secret,
            "LEGAL_RESEARCH_PROVIDER": "pkulaw",
            "PKULAW_MCP_URL": service.PKULAW_LAW_MCP_URL,
            "PKULAW_MCP_TOKEN": secret,
            "CASE_RETRIEVAL_PROVIDER": "pkulaw",
            "PKULAW_CASE_MCP_URL": service.PKULAW_CASE_MCP_URL,
        },
    )

    assert all(item["configured"] for item in statuses)
    assert all(item["mode"] == "live" for item in statuses)
    assert service.PKULAW_LAW_MCP_URL in str(statuses)
    assert service.PKULAW_CASE_MCP_URL in str(statuses)
    assert secret not in str(statuses)


def test_legal_research_connection_test_checks_advertised_tools(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = SimpleNamespace(
        provider_name="PKULAW_MCP",
        transport=SimpleNamespace(
            list_tools=lambda: [
                {"name": "search_article"},
                {"name": "get_article"},
            ]
        ),
        _contract=lambda: SimpleNamespace(
            search_tool="search_article",
            article_tool="get_article",
        ),
    )
    monkeypatch.setattr(service, "create_legal_research_provider", lambda **_: provider)

    result = service.test_integration_connection(
        "legal_research",
        db,
        environment={
            "LEGAL_RESEARCH_PROVIDER": "pkulaw",
            "PKULAW_MCP_TOKEN": "secret",
        },
    )

    assert result["success"] is True
    assert result["advertised_tools"] == ["get_article", "search_article"]


def test_case_connection_test_requires_a_real_case_tool(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = SimpleNamespace(
        provider_name="PKULAW_CASE_MCP",
        transport=SimpleNamespace(
            list_tools=lambda: [
                {"name": "search_case", "description": "案例智能语义搜索"},
            ]
        ),
    )
    monkeypatch.setattr(service, "create_case_retrieval_provider", lambda **_: provider)

    result = service.test_integration_connection(
        "case_retrieval",
        db,
        environment={
            "CASE_RETRIEVAL_PROVIDER": "pkulaw",
            "PKULAW_CASE_MCP_TOKEN": "secret",
        },
    )

    assert result["success"] is True
    assert result["advertised_tools"] == ["search_case"]


def test_demo_provider_connection_test_fails_clearly(db: Session) -> None:
    result = service.test_integration_connection(
        "legal_research",
        db,
        environment={"LEGAL_RESEARCH_PROVIDER": "fake"},
    )

    assert result["success"] is False
    assert result["error_code"] == "LEGAL_RESEARCH_PROVIDER_NOT_LIVE"
    assert "内置法规资料" in result["message"]
