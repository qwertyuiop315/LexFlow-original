from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models
from app.database import get_db
from tests.legal_research_helpers import add_research_case


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_api_returns_structured_error_and_enforces_case_ownership(db: Session) -> None:
    case, _ = add_research_case(db)
    other_case, _ = add_research_case(db, title="另一虚构案件")

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        generated = client.post(
            f"/cases/{case.id}/legal-research/generate-queries",
            json={"operation_id": "api:generate", "reason": "生成"},
            headers={"Idempotency-Key": "api:generate"},
        )
        assert generated.status_code == 200
        query_id = generated.json()["queries"][0]["id"]

        early = client.post(
            f"/cases/{case.id}/legal-research/queries/{query_id}/run",
            json={"operation_id": "api:early", "reason": "执行"},
            headers={"Idempotency-Key": "api:early"},
        )
        assert early.status_code == 409
        assert early.json()["detail"]["code"] == "LEGAL_RESEARCH_QUERY_NOT_CONFIRMED"

        cross_case = client.post(
            f"/cases/{other_case.id}/legal-research/queries/{query_id}/confirm",
            json={"operation_id": "api:cross", "reason": "错误案件"},
            headers={"Idempotency-Key": "api:cross"},
        )
        assert cross_case.status_code == 404
        assert cross_case.json()["detail"]["code"] == "LEGAL_RESEARCH_QUERY_NOT_FOUND"
    finally:
        main.app.dependency_overrides.clear()
