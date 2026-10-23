from __future__ import annotations

import logging
from dataclasses import dataclass

from ..client import CaseRetrievalClient
from ..errors import CaseRetrievalError, INVALID_PROVIDER_RESULT, PROVIDER_FAILED
from ..schemas import CaseSearchRequest, ProviderCaseRecord
from ...legal_research.errors import LegalResearchError
from ...legal_research.providers.mcp_transport import McpHttpTransport
from .pkulaw_schemas import (
    build_search_arguments,
    parse_search_result,
    resolve_case_search_tool,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PkulawCaseProviderConfig:
    search_tool: str
    max_results: int


class PkulawCaseRetrievalProvider(CaseRetrievalClient):
    provider_name = "PKULAW_CASE_MCP"

    def __init__(
        self,
        transport: McpHttpTransport,
        config: PkulawCaseProviderConfig,
        *,
        fallback_transport: McpHttpTransport | None = None,
    ) -> None:
        self.transport = transport
        self.config = config
        self.fallback_transport = fallback_transport

    def search_cases(self, request: CaseSearchRequest) -> list[ProviderCaseRecord]:
        try:
            result = self._search_with_transport(self.transport, request)
        except LegalResearchError as error:
            if (
                error.code == "LEGAL_RESEARCH_MCP_AUTHENTICATION_FAILED"
                and self.fallback_transport is not None
            ):
                logger.warning(
                    "case_retrieval_shared_token_retry provider=%s reason=%s",
                    self.provider_name,
                    error.code,
                )
                try:
                    result = self._search_with_transport(self.fallback_transport, request)
                except LegalResearchError as fallback_error:
                    raise self._provider_error(fallback_error) from fallback_error
                return parse_search_result(result, provider_name=self.provider_name)
            # Keep the legal-research transport implementation shared, but
            # expose a case-domain failure to the case workflow.
            raise self._provider_error(error) from error
        except CaseRetrievalError:
            raise
        return parse_search_result(result, provider_name=self.provider_name)

    def _search_with_transport(
        self,
        transport: McpHttpTransport,
        request: CaseSearchRequest,
    ) -> dict:
        tool_name = self.config.search_tool
        input_schema: dict | None = None
        if tool_name == "auto":
            tool_name, tool = resolve_case_search_tool(transport.list_tools())
            raw_schema = tool.get("inputSchema") or tool.get("input_schema")
            input_schema = raw_schema if isinstance(raw_schema, dict) else None
        return transport.call_tool(
            tool_name,
            build_search_arguments(
                request,
                max_results=self.config.max_results,
                input_schema=input_schema,
            ),
            timeout_seconds=None,
        )

    @staticmethod
    def _provider_error(error: LegalResearchError) -> CaseRetrievalError:
        if error.code == "LEGAL_RESEARCH_MCP_AUTHENTICATION_FAILED":
            message = (
                "北大法宝类案服务身份验证失败。请由管理员在部署环境中更新 "
                "PKULAW_CASE_MCP_TOKEN，并确认其对应案例智能语义搜索服务。"
            )
        else:
            message = f"北大法宝类案 MCP 调用失败（{error.code}）。"
        return CaseRetrievalError(
            PROVIDER_FAILED,
            message,
            status_code=error.status_code,
            details={
                "provider_error_code": error.code,
                "expected_environment": [
                    "PKULAW_CASE_MCP_URL",
                    "PKULAW_CASE_MCP_TOKEN",
                    "PKULAW_CASE_MCP_SEARCH_TOOL",
                ],
            },
        )
