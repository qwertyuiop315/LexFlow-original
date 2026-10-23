from __future__ import annotations

from typing import Protocol

from .schemas import CaseSearchRequest, ProviderCaseRecord


class CaseRetrievalClient(Protocol):
    provider_name: str

    def search_cases(self, request: CaseSearchRequest) -> list[ProviderCaseRecord]: ...
