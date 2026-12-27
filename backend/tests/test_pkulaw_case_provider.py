from __future__ import annotations

import json

import pytest

from app.services.case_retrieval.errors import (
    INVALID_PROVIDER_RESULT,
    PROVIDER_CONFIGURATION_ERROR,
    PROVIDER_FAILED,
    CaseRetrievalError,
)
from app.services.case_retrieval.providers.factory import create_case_retrieval_provider
from app.services.case_retrieval.providers.pkulaw import (
    PkulawCaseProviderConfig,
    PkulawCaseRetrievalProvider,
)
from app.services.case_retrieval.providers.pkulaw_schemas import (
    build_search_arguments,
    parse_search_result,
    resolve_case_search_tool,
)
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.legal_research.errors import LegalResearchError


class MockTransport:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def call_tool(self, tool_name, arguments, *, timeout_seconds=None):
        self.calls.append((tool_name, arguments, timeout_seconds))
        if self.error:
            raise self.error
        return self.result

    def list_tools(self):
        return []


def case_row(**changes):
    value = {
        "gid": "judgment-001",
        "title": "某建设工程施工合同纠纷案",
        "doc_no": "（2024）某民终123号",
        "court": "某市中级人民法院",
        "cause": "建设工程施工合同纠纷",
        "judgmentDate": "2024-06-18",
        "facts": "承包方主张工程款，双方对结算金额存在争议。",
        "reasoning": "法院依据合同和结算资料认定已确认工程量。",
        "url": "https://pkulaw.example.invalid/judgment-001",
    }
    value.update(changes)
    return value


def official_case_row(**changes):
    value = {
        "Title": "江西省某公司诉广东某公司承揽合同纠纷案",
        "CaseFlag": "(2025)最高法民辖35号",
        "Court": "最高人民法院",
        "LastInstanceDate": "2025.06.14",
        "Category": ["民事", "合同纠纷", "承揽合同纠纷"],
        "CaseGrade": ["参考案例"],
        "CaseClassName": "民事指定管辖",
        "TrialStep": ["其他"],
        "Ascertain": "法院查明承揽合同履行和争议事实。",
        "ControversialFocus": "合同履行地和管辖如何认定。",
        "Identified": "法院认为应结合合同约定和实际履行情况判断。",
        "RefereeBasis": "《中华人民共和国民事诉讼法》相关规定。",
        "RefereeResult": "指定管辖。",
        "Url": "[北大法宝](https://www.pkulaw.com/pfnl/test.html?way=mcp)",
    }
    value.update(changes)
    return value


def semantic_case_row(**changes):
    value = {
        "gid": "semantic-case-001",
        "title": "某公司与劳动者劳动争议案",
        "case_number": "（2024）某民终1号",
        "case_type": "民事案件",
        "doc_type": "判决书",
        "courthouse_name": "某市中级人民法院",
        "decision_date": "2024-06-18",
        "cause_of_action": "劳动争议",
        "ascertain": "双方签订劳动合同，发生解除争议。",
        "identified": "法院围绕解除条件和举证责任进行审查。",
        "referee_result": "驳回上诉，维持原判。",
        "url": "https://pkulaw.example.invalid/semantic-case-001",
    }
    value.update(changes)
    return value


def request():
    return CaseSearchRequest(
        case_type="合同纠纷",
        cause_of_action="建设工程施工合同纠纷",
        abstract_facts=["甲方与乙方存在合同关系，双方对结算发生争议。"],
        max_results=5,
    )


def test_factory_requires_explicit_case_endpoint_and_never_falls_back():
    with pytest.raises(CaseRetrievalError) as caught:
        create_case_retrieval_provider(environment={"CASE_RETRIEVAL_PROVIDER": "pkulaw"})
    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR

    provider = create_case_retrieval_provider(
        environment={
            "CASE_RETRIEVAL_PROVIDER": "pkulaw",
            "PKULAW_CASE_MCP_URL": "https://mcp.example.invalid/rpc",
            "PKULAW_CASE_MCP_TOKEN": "Bearer secret",
        }
    )
    assert provider.transport.config.token == "secret"


def test_factory_builds_real_case_provider_with_configured_tool():
    provider = create_case_retrieval_provider(
        environment={
            "CASE_RETRIEVAL_PROVIDER": "pkulaw",
            "PKULAW_CASE_MCP_URL": "https://mcp.example.invalid/rpc",
            "PKULAW_CASE_MCP_TOKEN": "secret-token",
            "PKULAW_CASE_MCP_SEARCH_TOOL": "search_judgment",
        }
    )
    assert isinstance(provider, PkulawCaseRetrievalProvider)
    assert provider.provider_name == "PKULAW_CASE_MCP"
    assert provider.config.search_tool == "search_judgment"


def test_factory_uses_server_tool_discovery_by_default():
    provider = create_case_retrieval_provider(
        environment={
            "CASE_RETRIEVAL_PROVIDER": "pkulaw",
            "PKULAW_CASE_MCP_URL": "https://apim-gateway.pkulaw.com/mcp-case",
            "PKULAW_CASE_MCP_TOKEN": "secret-token",
        }
    )
    assert provider.config.search_tool == "auto"


def test_provider_explains_case_mcp_authentication_failure_without_exposing_token():
    class AuthenticationFailingTransport:
        def list_tools(self):
            from app.services.legal_research.errors import (
                MCP_AUTHENTICATION_FAILED,
                LegalResearchError,
            )

            raise LegalResearchError(
                MCP_AUTHENTICATION_FAILED,
                "authentication failed",
                status_code=401,
            )

    provider = PkulawCaseRetrievalProvider(
        AuthenticationFailingTransport(),  # type: ignore[arg-type]
        PkulawCaseProviderConfig(search_tool="auto", max_results=5),
    )

    with pytest.raises(CaseRetrievalError) as caught:
        provider.search_cases(request())

    assert caught.value.code == PROVIDER_FAILED
    assert caught.value.status_code == 401
    assert "PKULAW_CASE_MCP_TOKEN" in str(caught.value)
    assert caught.value.details["provider_error_code"] == "LEGAL_RESEARCH_MCP_AUTHENTICATION_FAILED"


def test_provider_retries_real_case_search_with_distinct_shared_token_after_authentication_failure():
    class PrimaryTransport:
        def list_tools(self):
            from app.services.legal_research.errors import (
                MCP_AUTHENTICATION_FAILED,
                LegalResearchError,
            )

            raise LegalResearchError(
                MCP_AUTHENTICATION_FAILED, "authentication failed", status_code=401
            )

    class SharedTransport:
        def list_tools(self):
            return [
                {
                    "name": "search_case",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}, "size": {"type": "integer"}},
                    },
                }
            ]

        def call_tool(self, tool_name, arguments, *, timeout_seconds=None):
            assert tool_name == "search_case"
            assert arguments["size"] == 5
            return {"structuredContent": {"data": [semantic_case_row()]}}

    provider = PkulawCaseRetrievalProvider(
        PrimaryTransport(),  # type: ignore[arg-type]
        PkulawCaseProviderConfig(search_tool="auto", max_results=5),
        fallback_transport=SharedTransport(),  # type: ignore[arg-type]
    )

    records = provider.search_cases(request())

    assert len(records) == 1
    assert records[0].provider == "PKULAW_CASE_MCP"
    assert records[0].provider_record_id == "semantic-case-001"


def test_factory_rejects_fake_provider_when_environment_forbids_demo_cases():
    with pytest.raises(CaseRetrievalError) as caught:
        create_case_retrieval_provider(
            environment={
                "CASE_RETRIEVAL_PROVIDER": "fake",
                "CASE_RETRIEVAL_ALLOW_FAKE": "false",
            }
        )
    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR
    assert caught.value.details["required_provider"] == "pkulaw"


def test_parser_accepts_structured_mcp_text_and_maps_only_returned_fields():
    result = {
        "content": [
            {"type": "text", "text": json.dumps({"records": [case_row()]}, ensure_ascii=False)}
        ]
    }
    records = parse_search_result(result, provider_name="PKULAW_CASE_MCP")
    assert len(records) == 1
    assert records[0].provider == "PKULAW_CASE_MCP"
    assert records[0].provider_record_id == "judgment-001"
    assert records[0].case_number == "（2024）某民终123号"
    assert records[0].reasoning_excerpt == "法院依据合同和结算资料认定已确认工程量。"


def test_parser_accepts_official_pkulaw_structured_content_contract():
    records = parse_search_result(
        {"structuredContent": {"Message": "成功", "Data": [official_case_row()]}},
        provider_name="PKULAW_CASE_MCP",
    )
    assert records[0].provider_record_id == "(2025)最高法民辖35号"
    assert records[0].case_number == "(2025)最高法民辖35号"
    assert records[0].case_name.startswith("江西省")
    assert records[0].judgment_date == "2025.06.14"
    assert "法院查明" in (records[0].facts_summary or "")
    assert "裁判理由" in (records[0].reasoning_excerpt or "")
    assert "裁判依据" in (records[0].reasoning_excerpt or "")
    assert records[0].source_url == "https://www.pkulaw.com/pfnl/test.html?way=mcp"


def test_parser_accepts_official_semantic_case_lowercase_fields():
    records = parse_search_result(
        {
            "content": [
                {"type": "text", "text": json.dumps([semantic_case_row()], ensure_ascii=False)}
            ]
        },
        provider_name="PKULAW_CASE_MCP",
    )

    assert records[0].provider_record_id == "semantic-case-001"
    assert records[0].case_name == "某公司与劳动者劳动争议案"
    assert records[0].case_number == "（2024）某民终1号"
    assert records[0].court_name == "某市中级人民法院"
    assert records[0].document_type == "判决书"
    assert records[0].judgment_date == "2024-06-18"
    assert "解除条件" in (records[0].reasoning_excerpt or "")


def test_parser_keeps_long_provider_outcome_as_excerpt_without_breaking_record_contract():
    long_outcome = "裁判结果" * 200
    records = parse_search_result(
        {"structuredContent": {"Data": [official_case_row(RefereeResult=long_outcome)]}},
        provider_name="PKULAW_CASE_MCP",
    )

    assert records[0].outcome is not None
    assert len(records[0].outcome) <= 255
    assert records[0].outcome.endswith("…")
    assert f"裁判结果：{long_outcome}" in (records[0].reasoning_excerpt or "")


def test_parser_rejects_unstructured_prose_and_missing_record_id():
    with pytest.raises(CaseRetrievalError) as caught:
        parse_search_result(
            {"content": [{"type": "text", "text": "这不是结构化案例结果"}]},
            provider_name="PKULAW_CASE_MCP",
        )
    assert caught.value.code == INVALID_PROVIDER_RESULT

    with pytest.raises(CaseRetrievalError) as caught:
        parse_search_result(
            {"records": [case_row(gid=None, id=None)]}, provider_name="PKULAW_CASE_MCP"
        )
    assert caught.value.code == INVALID_PROVIDER_RESULT


def test_real_provider_sends_case_query_and_maps_transport_failures():
    transport = MockTransport({"records": [case_row()]})
    provider = PkulawCaseRetrievalProvider(
        transport,
        PkulawCaseProviderConfig(search_tool="search_judgment", max_results=3),
    )
    records = provider.search_cases(request())
    assert records[0].provider == "PKULAW_CASE_MCP"
    assert transport.calls[0][0] == "search_judgment"
    assert "max_results" not in transport.calls[0][1]
    assert "fulltext" in transport.calls[0][1]
    assert "abstract_facts" not in transport.calls[0][1]

    failed = PkulawCaseRetrievalProvider(
        MockTransport(error=LegalResearchError("MCP_TIMEOUT", "timeout", status_code=504)),
        PkulawCaseProviderConfig(search_tool="search_judgment", max_results=3),
    )
    with pytest.raises(CaseRetrievalError) as caught:
        failed.search_cases(request())
    assert caught.value.code == PROVIDER_FAILED
    assert caught.value.details["provider_error_code"] == "MCP_TIMEOUT"


def test_real_provider_discovers_case_tool_and_obeys_its_input_schema():
    transport = MockTransport({"records": [case_row()]})
    transport.list_tools = lambda: [
        {
            "name": "semantic_case_search",
            "description": "基于语义检索司法案例",
            "inputSchema": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            },
        }
    ]
    provider = PkulawCaseRetrievalProvider(
        transport,
        PkulawCaseProviderConfig(search_tool="auto", max_results=3),
    )

    records = provider.search_cases(request())

    assert records[0].provider == "PKULAW_CASE_MCP"
    assert transport.calls == [
        (
            "semantic_case_search",
            {"query": "合同纠纷；结算 建设工程", "limit": 3},
            None,
        )
    ]


def test_tool_resolution_never_invents_a_case_search_tool():
    with pytest.raises(CaseRetrievalError) as caught:
        resolve_case_search_tool([{"name": "get_article", "description": "获取法规正文"}])

    assert caught.value.code == INVALID_PROVIDER_RESULT
    assert caught.value.details["available_tools"] == ["get_article"]


def test_schema_driven_arguments_do_not_send_legacy_case_list_fields():
    arguments = build_search_arguments(
        request(),
        max_results=3,
        input_schema={
            "type": "object",
            "properties": {"keyword": {"type": "string"}, "pageSize": {"type": "integer"}},
        },
    )

    assert arguments == {"keyword": "合同纠纷；结算 建设工程", "pageSize": 3}


def test_semantic_case_search_uses_text_case_type_and_size_schema():
    arguments = build_search_arguments(
        request(),
        max_results=20,
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "case_type": {"type": "string"},
                "size": {"type": "integer"},
            },
        },
    )

    assert arguments == {
        "text": "合同纠纷；结算 建设工程",
        "case_type": "民事案件",
        "size": 10,
    }


def test_business_case_type_is_not_sent_as_pkulaw_document_category():
    arguments = build_search_arguments(request(), max_results=3)

    assert arguments["title"] == "合同纠纷"
    assert arguments["fulltext"] == "结算 建设工程"
    assert "caseClassName" not in arguments

    civil_request = request().model_copy(update={"case_type": "民事案件"})
    civil_arguments = build_search_arguments(civil_request, max_results=3)
    assert civil_arguments["caseClassName"] == "民事"


def test_keyword_case_search_uses_broad_category_and_concise_issue_terms():
    labor_request = CaseSearchRequest(
        case_type="劳动争议",
        cause_of_action="公司以“不能胜任工作”为由解除劳动合同是否违法？",
        abstract_facts=["劳动者主张用人单位未提供培训调岗和提前通知证据。"],
        legal_relationships=["劳动关系", "劳动合同解除"],
        base_terms=["违法解除", "不能胜任工作"],
    )

    arguments = build_search_arguments(
        labor_request,
        max_results=5,
        input_schema={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "fulltext": {"type": "string"},
                "caseClassName": {"type": "string"},
            },
        },
    )

    assert arguments["title"] == "劳动争议"
    assert arguments["fulltext"].split() == [
        "不能胜任工作",
        "劳动合同",
        "解除劳动合同",
        "违法解除",
        "培训",
        "调岗",
        "合同解除",
        "劳动关系",
    ]
    assert "caseClassName" not in arguments
