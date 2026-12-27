from __future__ import annotations

from datetime import date

import pytest

from app.services.legal_research.errors import (
    MCP_INVALID_RESPONSE,
    MCP_TIMEOUT,
    MCP_UNAVAILABLE,
    LegalResearchError,
)
from app.services.legal_research.normalizer import normalize_sources
from app.services.legal_research.providers.fake import FakeLegalResearchProvider
from app.services.legal_research.schemas import LegalSearchRequest
from app.services.legal_research.validator import validate_sources


def request() -> LegalSearchRequest:
    return LegalSearchRequest(
        case_type="建设工程合同纠纷",
        issue_title="工程价款",
        abstract_facts=["承包人完成工程"],
        confirmed_terms=["工程价款"],
        document_types=["LAW", "ADMINISTRATIVE_REGULATION", "JUDICIAL_INTERPRETATION"],
        effective_at=date(2025, 3, 12),
    )


@pytest.mark.parametrize("mode,code", [("timeout", MCP_TIMEOUT), ("unavailable", MCP_UNAVAILABLE)])
def test_fake_provider_transport_errors_are_explicit(mode: str, code: str) -> None:
    with pytest.raises(LegalResearchError) as error:
        FakeLegalResearchProvider(mode).search_laws(request())
    assert error.value.code == code


@pytest.mark.parametrize("mode", ["malformed", "oversized"])
def test_invalid_fake_responses_fail_normalization(mode: str) -> None:
    with pytest.raises(LegalResearchError) as error:
        normalize_sources(FakeLegalResearchProvider(mode).search_laws(request()))
    assert error.value.code == MCP_INVALID_RESPONSE


def test_normalizer_deduplicates_and_never_promotes_summary_to_article_text() -> None:
    normalized = normalize_sources(FakeLegalResearchProvider().search_laws(request()))
    assert len(normalized) == 7
    summary = next(item for item in normalized if item.content_kind == "SUMMARY_ONLY")
    assert summary.article_text is None
    assert summary.provider_summary
    assert all(item.provider == "FAKE_MCP" for item in normalized)


def test_validator_covers_valid_warning_invalid_and_unknown() -> None:
    results = validate_sources(
        normalize_sources(FakeLegalResearchProvider().search_laws(request())),
        request(),
    )
    statuses = {item.provider_record_id: validation.status for item, validation in results}
    assert statuses["fictional-standalone-law-a2"] == "VALID"
    assert statuses["fictional-law-effective-v1-a1"] == "VALID_WITH_WARNING"
    assert statuses["fictional-law-amended-v2-a1"] == "VALID_WITH_WARNING"
    assert statuses["fictional-rule-repealed-a8"] == "INVALID"
    assert statuses["fictional-rule-future-a3"] == "INVALID"
    assert statuses["fictional-rule-unknown-a5"] == "UNKNOWN"
    assert statuses["fictional-summary-only"] == "INVALID"
