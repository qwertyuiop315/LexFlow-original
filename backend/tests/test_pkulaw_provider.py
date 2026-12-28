from __future__ import annotations

import json
from datetime import date

import pytest

from app.services.legal_research.errors import (
    MCP_INVALID_RESPONSE,
    MCP_UNAVAILABLE,
    PROVIDER_CONFIGURATION_ERROR,
    SOURCE_VERSION_UNKNOWN,
    LegalResearchError,
)
from app.services.legal_research.providers.factory import (
    PkulawEnvironmentSettings,
    create_legal_research_provider,
)
from app.services.legal_research.providers.fake import FakeLegalResearchProvider
from app.services.legal_research.providers.pkulaw import (
    PkulawLegalResearchProvider,
    PkulawProviderConfig,
)
from app.services.legal_research.providers.pkulaw_schemas import (
    PkulawToolContract,
    load_builtin_pkulaw_contract,
    to_provider_source,
)
from app.services.legal_research.schemas import LegalSearchRequest


class MockTransport:
    def __init__(self, results: dict[str, dict] | None = None, error=None) -> None:
        self.results = results or {}
        self.error = error
        self.calls = []

    def call_tool(self, tool_name, arguments, *, timeout_seconds=None):
        self.calls.append((tool_name, arguments, timeout_seconds))
        if self.error:
            raise self.error
        return self.results[tool_name]


def synthetic_contract() -> PkulawToolContract:
    return PkulawToolContract(
        search_tool="test-only.search-law",
        article_tool="test-only.get-article",
        build_search_arguments=lambda payload: {"safe_query": payload},
        build_article_arguments=lambda record_id, _current: {"record_id": record_id},
        parse_search_result=lambda result: result["records"],
        parse_article_result=lambda result, _current: result["record"],
    )


def canonical_source(**changes):
    value = {
        "provider_record_id": "public-law-1",
        "title": "公开测试法规",
        "document_type": "LAW",
        "issuing_authority": "公开测试发布机关",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第一条",
        "article_text": "公开测试条文正文。",
        "provider_summary": "与正文分离的公开摘要。",
        "promulgation_date": "2020-01-01",
        "effective_date": "2020-02-01",
        "expiry_date": None,
        "status": "effective",
        "version_label": "公开测试版本",
        "source_url": "https://example.invalid/public-law-1",
        "raw_response_reference": "pkulaw:public-law-1",
    }
    value.update(changes)
    return value


def current_source(**changes):
    return to_provider_source(canonical_source(**changes))


def mcp_content(value):
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(value, ensure_ascii=False),
            }
        ]
    }


def pkulaw_record(**changes):
    value = {
        "gid": "aa00daaeb5a4fe4ebdfb",
        "title": "中华人民共和国民法典",
        "article": "第五百七十七条　公开测试法条正文。",
        "doc_no": "中华人民共和国主席令第45号",
        "timeliness": "现行有效",
        "effectiveness": "法律",
        "issue_department": "全国人民代表大会",
        "issue_date": "2020-05-28",
        "implementation_date": "2021-01-01",
        "lib": "chl",
        "url": "https://pkulaw.example.invalid/chl/aa00daaeb5a4fe4ebdfb.html",
    }
    value.update(changes)
    return value


def request(*, max_results: int = 20) -> LegalSearchRequest:
    return LegalSearchRequest(
        case_type="合同纠纷",
        issue_title="合同效力",
        abstract_facts=["【自然人_001】与【企业_001】签订合同"],
        legal_relationships=["合同关系"],
        key_dates=["2025-03-12"],
        necessary_amounts=["500万元"],
        confirmed_terms=["合同效力"],
        document_types=["LAW"],
        effective_at=date(2025, 3, 12),
        max_results=max_results,
    )


def provider(transport: MockTransport, *, max_results: int = 8):
    return PkulawLegalResearchProvider(
        transport,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=max_results),
        contract=synthetic_contract(),
    )


def test_factory_maps_fake_pkulaw_and_rejects_unknown_without_token_exposure() -> None:
    fake = create_legal_research_provider(environment={"LEGAL_RESEARCH_PROVIDER": "fake"})
    assert isinstance(fake, FakeLegalResearchProvider)

    pkulaw = create_legal_research_provider(
        environment={
            "LEGAL_RESEARCH_PROVIDER": "pkulaw",
            "PKULAW_MCP_URL": "https://mcp.example.invalid/rpc",
            "PKULAW_MCP_TOKEN": "factory-secret-token",
        }
    )
    assert isinstance(pkulaw, PkulawLegalResearchProvider)
    assert pkulaw.provider_name == "PKULAW_MCP"

    with pytest.raises(LegalResearchError) as caught:
        create_legal_research_provider(environment={"LEGAL_RESEARCH_PROVIDER": "unknown"})
    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR
    assert "factory-secret-token" not in str(caught.value.as_detail())


@pytest.mark.parametrize("missing", ["PKULAW_MCP_URL", "PKULAW_MCP_TOKEN"])
def test_factory_rejects_missing_pkulaw_configuration_without_fake_fallback(
    missing: str,
) -> None:
    environment = {
        "LEGAL_RESEARCH_PROVIDER": "pkulaw",
        "PKULAW_MCP_URL": "https://mcp.example.invalid/rpc",
        "PKULAW_MCP_TOKEN": "secret-token",
    }
    environment.pop(missing)
    with pytest.raises(LegalResearchError) as caught:
        create_legal_research_provider(environment=environment)
    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR
    assert caught.value.details == {"missing_fields": [missing]}


def test_settings_validate_timeout_result_limit_and_tls() -> None:
    settings = PkulawEnvironmentSettings.from_environment(
        {
            "PKULAW_MCP_URL": "https://mcp.example.invalid/rpc",
            "PKULAW_MCP_TOKEN": "secret-token",
            "PKULAW_MCP_TIMEOUT_SECONDS": "12.5",
            "PKULAW_MCP_MAX_RESULTS": "7",
            "PKULAW_MCP_VERIFY_TLS": "false",
        }
    )
    assert settings.timeout_seconds == 12.5
    assert settings.max_results == 7
    assert settings.verify_tls is False


def test_settings_reject_non_https_url() -> None:
    with pytest.raises(LegalResearchError) as caught:
        PkulawEnvironmentSettings.from_environment(
            {
                "PKULAW_MCP_URL": "http://mcp.example.invalid/rpc",
                "PKULAW_MCP_TOKEN": "secret-token",
            }
        )
    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR


def test_settings_normalize_optional_bearer_prefix_without_exposing_token() -> None:
    settings = PkulawEnvironmentSettings.from_environment(
        {
            "PKULAW_MCP_URL": "https://mcp.example.invalid/rpc",
            "PKULAW_MCP_TOKEN": "Bearer secret-token",
        }
    )
    assert settings.token == "secret-token"


def test_builtin_provider_uses_verified_search_contract() -> None:
    mock = MockTransport(
        {
            "search_article": mcp_content([pkulaw_record()]),
        }
    )
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=3),
    )

    sources = adapter.search_laws(request(max_results=20))

    assert [source.provider_record_id for source in sources] == ["aa00daaeb5a4fe4ebdfb"]
    assert sources[0].article_number == "第五百七十七条"
    assert sources[0].article_text == "公开测试法条正文。"
    assert sources[0].document_type == "LAW"
    assert sources[0].status == "effective"
    assert sources[0].provider_summary is None
    assert mock.calls[0][0] == "search_article"
    assert set(mock.calls[0][1]) == {"text", "size"}
    assert mock.calls[0][1]["size"] == 3
    assert "法律问题：合同效力" in mock.calls[0][1]["text"]
    assert "【自然人_001】" not in mock.calls[0][1]["text"]
    assert "抽象事实" not in mock.calls[0][1]["text"]
    assert "raw_facts" not in mock.calls[0][1]["text"]


def test_builtin_prefers_standard_text_content_over_structured_wrapper() -> None:
    result = mcp_content([pkulaw_record()])
    result["structuredContent"] = {"result": [pkulaw_record()]}
    mock = MockTransport({"search_article": result})
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )

    sources = adapter.search_laws(request())

    assert [item.provider_record_id for item in sources] == ["aa00daaeb5a4fe4ebdfb"]


def test_builtin_search_allows_empty_results() -> None:
    mock = MockTransport({"search_article": mcp_content([])})
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )
    assert adapter.search_laws(request()) == []


def test_builtin_missing_article_remains_empty_without_generated_summary() -> None:
    mock = MockTransport(
        {
            "search_article": mcp_content([pkulaw_record(article="")]),
        }
    )
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )

    source = adapter.search_laws(request())[0]

    assert source.article_number is None
    assert source.article_text is None
    assert source.provider_summary is None
    assert source.content_kind == "SUMMARY_ONLY"


def test_builtin_rejects_non_json_tool_text() -> None:
    mock = MockTransport(
        {
            "search_article": {"content": [{"type": "text", "text": "not-json"}]},
        }
    )
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )
    with pytest.raises(LegalResearchError) as caught:
        adapter.search_laws(request())
    assert caught.value.code == MCP_INVALID_RESPONSE


def test_search_uses_only_guarded_fields_caps_results_and_maps_sources() -> None:
    mock = MockTransport(
        {
            "test-only.search-law": {"records": [canonical_source()]},
        }
    )
    sources = provider(mock, max_results=5).search_laws(request(max_results=20))

    assert len(sources) == 1
    assert sources[0].provider == "PKULAW_MCP"
    assert sources[0].article_text == "公开测试条文正文。"
    assert sources[0].provider_summary == "与正文分离的公开摘要。"
    tool, arguments, _ = mock.calls[0]
    assert tool == "test-only.search-law"
    safe_query = arguments["safe_query"]
    assert set(safe_query) == {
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
    assert safe_query["max_results"] == 5
    assert "timeout_seconds" not in safe_query
    assert "raw_facts" not in safe_query
    assert "raw_text" not in safe_query


def test_search_allows_empty_results() -> None:
    mock = MockTransport({"test-only.search-law": {"records": []}})
    assert provider(mock).search_laws(request()) == []


def test_missing_article_text_stays_empty_and_summary_is_not_promoted() -> None:
    mock = MockTransport(
        {
            "test-only.search-law": {"records": [canonical_source(article_text=None, status=None)]},
        }
    )
    source = provider(mock).search_laws(request())[0]
    assert source.article_text is None
    assert source.provider_summary == "与正文分离的公开摘要。"
    assert source.content_kind == "SUMMARY_ONLY"
    assert source.status == "unknown"


def test_article_and_version_status_use_fixed_contract_tools() -> None:
    mock = MockTransport(
        {
            "test-only.get-article": {"record": canonical_source(status="amended")},
        }
    )
    adapter = provider(mock)
    source = current_source()

    article = adapter.get_law_article("public-law-1", current_source=source, timeout_seconds=4.0)
    version = adapter.get_law_version_status(
        "public-law-1", current_source=source, timeout_seconds=6.0
    )

    assert article.article_text == "公开测试条文正文。"
    assert version.status == "amended"
    assert [item[0] for item in mock.calls] == [
        "test-only.get-article",
        "test-only.get-article",
    ]
    assert mock.calls[0][1] == {"record_id": "public-law-1"}
    assert mock.calls[1][1] == {"record_id": "public-law-1"}


def test_builtin_article_and_version_status_use_title_and_number() -> None:
    remote = pkulaw_record(
        effectiveness="",
        issue_department="",
        issue_date="",
        implementation_date="",
        timeliness="已被修改",
    )
    mock = MockTransport({"get_article": mcp_content(remote)})
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )
    source = current_source(
        provider_record_id=remote["gid"],
        title=remote["title"],
        article_number="第五百七十七条",
        article_text="旧正文。",
    )

    article = adapter.get_law_article(remote["gid"], current_source=source, timeout_seconds=4.0)
    version = adapter.get_law_version_status(
        remote["gid"], current_source=source, timeout_seconds=6.0
    )

    assert article.article_text == "公开测试法条正文。"
    assert version.status == "amended"
    assert version.document_type == source.document_type
    assert version.issuing_authority == source.issuing_authority
    assert [call[0] for call in mock.calls] == ["get_article", "get_article"]
    assert mock.calls[0][1] == {
        "title": "中华人民共和国民法典",
        "number": "第五百七十七条",
    }


def test_builtin_article_requires_saved_title_and_number_context() -> None:
    adapter = PkulawLegalResearchProvider(
        MockTransport({}),  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
    )
    with pytest.raises(LegalResearchError) as caught:
        adapter.get_law_article("public-law-1")
    assert caught.value.code == SOURCE_VERSION_UNKNOWN


def test_partial_repeal_stays_unknown_and_unsupported_document_is_filtered() -> None:
    mock = MockTransport(
        {
            "search_article": mcp_content(
                [
                    pkulaw_record(timeliness="部分废止或失效"),
                    pkulaw_record(
                        gid="unsupported-record",
                        title="公开测试工作文件",
                        effectiveness="两高工作文件",
                    ),
                ]
            ),
        }
    )
    adapter = PkulawLegalResearchProvider(
        mock,  # type: ignore[arg-type]
        PkulawProviderConfig(max_results=20),
        contract=load_builtin_pkulaw_contract(),
    )

    sources = adapter.search_laws(request())

    assert len(sources) == 1
    assert sources[0].status == "unknown"


def test_schema_missing_required_field_is_explicit() -> None:
    broken = canonical_source()
    broken.pop("provider_record_id")
    mock = MockTransport({"test-only.search-law": {"records": [broken]}})
    with pytest.raises(LegalResearchError) as caught:
        provider(mock).search_laws(request())
    assert caught.value.code == MCP_INVALID_RESPONSE


def test_pkulaw_failure_never_falls_back_to_fake() -> None:
    failure = LegalResearchError(
        MCP_UNAVAILABLE,
        "provider unavailable",
        status_code=503,
        retryable=True,
    )
    mock = MockTransport(error=failure)
    with pytest.raises(LegalResearchError) as caught:
        provider(mock).search_laws(request())
    assert caught.value is failure
    assert len(mock.calls) == 1
