from __future__ import annotations

from dataclasses import dataclass

from ..privacy import guarded_payload
from ..schemas import LegalSearchRequest, ProviderSource
from .mcp_transport import McpHttpTransport
from .pkulaw_schemas import (
    PkulawToolContract,
    load_builtin_pkulaw_contract,
    to_provider_source,
)


@dataclass(frozen=True)
class PkulawProviderConfig:
    max_results: int


class PkulawLegalResearchProvider:
    provider_name = "PKULAW_MCP"

    def __init__(
        self,
        transport: McpHttpTransport,
        config: PkulawProviderConfig,
        *,
        contract: PkulawToolContract | None = None,
    ) -> None:
        self.transport = transport
        self.config = config
        self._configured_contract = contract

    def search_laws(self, request: LegalSearchRequest) -> list[ProviderSource]:
        contract = self._contract()
        safe_payload = guarded_payload(request)
        safe_payload["max_results"] = min(
            int(safe_payload["max_results"]),
            self.config.max_results,
        )
        result = self.transport.call_tool(
            contract.search_tool,
            contract.build_search_arguments(safe_payload),
            timeout_seconds=request.timeout_seconds,
        )
        return [to_provider_source(item) for item in contract.parse_search_result(result)]

    def get_law_article(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        contract = self._contract()
        result = self.transport.call_tool(
            contract.article_tool,
            contract.build_article_arguments(provider_record_id, current_source),
            timeout_seconds=timeout_seconds,
        )
        return to_provider_source(
            contract.parse_article_result(result, current_source)
        )

    def get_law_version_status(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        # Pkulaw exposes no separate version-status tool. get_article returns
        # the current timeliness value together with the authoritative text.
        contract = self._contract()
        result = self.transport.call_tool(
            contract.article_tool,
            contract.build_article_arguments(provider_record_id, current_source),
            timeout_seconds=timeout_seconds,
        )
        return to_provider_source(
            contract.parse_article_result(result, current_source)
        )

    def _contract(self) -> PkulawToolContract:
        return self._configured_contract or load_builtin_pkulaw_contract()
