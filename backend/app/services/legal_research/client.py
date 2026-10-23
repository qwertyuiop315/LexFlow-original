from __future__ import annotations

from typing import Protocol

from .schemas import LegalSearchRequest, ProviderSource


class LegalResearchClient(Protocol):
    provider_name: str

    def search_laws(self, request: LegalSearchRequest) -> list[ProviderSource]: ...

    def get_law_article(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource: ...

    def get_law_version_status(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource: ...
