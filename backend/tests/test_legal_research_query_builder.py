from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_research.errors import (
    ISSUE_NOT_PUBLISHED,
    PRIVACY_BOUNDARY_VIOLATION,
    LegalResearchError,
)
from app.services.legal_research.privacy import ALLOWED_SENT_FIELDS, guarded_payload
from app.services.legal_research.query_builder import build_case_queries
from app.services.legal_research.schemas import LegalSearchRequest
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


def test_query_builder_requires_published_facts_and_issues(db: Session) -> None:
    case, _ = add_research_case(db)
    case.issue_version = 0

    with pytest.raises(LegalResearchError) as error:
        build_case_queries(db, case)

    assert error.value.code == ISSUE_NOT_PUBLISHED


def test_query_builder_is_deterministic_and_keeps_amount_in_hash_input(db: Session) -> None:
    case, issue = add_research_case(db)

    first, first_hash = build_case_queries(db, case, effective_at=date(2025, 3, 12))
    second, second_hash = build_case_queries(db, case, effective_at=date(2025, 3, 12))

    assert first_hash == second_hash
    assert [item.issue_id for item in first] == [issue.id]
    assert first[0].request.necessary_amounts == ["500万元"]
    assert "建设工程合同纠纷" in first[0].request.confirmed_terms
    assert first[0].query_hash == second[0].query_hash


def test_privacy_guard_uses_exact_whitelist_and_blocks_sentinels() -> None:
    request = LegalSearchRequest(
        case_type="合同纠纷",
        issue_title="付款义务",
        abstract_facts=["SENTINEL_RAW_CONTRACT"],
        confirmed_terms=["付款"],
    )

    with pytest.raises(LegalResearchError) as error:
        guarded_payload(request)

    assert error.value.code == PRIVACY_BOUNDARY_VIOLATION
    safe = LegalSearchRequest(
        case_type="合同纠纷",
        issue_title="付款义务",
        abstract_facts=["【自然人_001】已履行合同"],
        confirmed_terms=["付款"],
    )
    expected = {
        "jurisdiction",
        "case_type",
        "issue_title",
        "abstract_facts",
        "legal_relationships",
        "key_dates",
        "necessary_amounts",
        "confirmed_terms",
        "document_types",
        "effective_at",
        "max_results",
    }
    assert set(ALLOWED_SENT_FIELDS) == expected
    assert set(guarded_payload(safe)) == expected
    assert guarded_payload(safe)["max_results"] == 20
    assert "timeout_seconds" not in guarded_payload(safe)
