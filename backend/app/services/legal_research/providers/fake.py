from __future__ import annotations

from copy import deepcopy

from ..errors import MCP_TIMEOUT, MCP_UNAVAILABLE, LegalResearchError
from ..privacy import guarded_payload
from ..schemas import LegalSearchRequest, ProviderSource


class FakeLegalResearchProvider:
    """Deterministic transport fixture. Its records are deliberately fictional."""

    provider_name = "FAKE_MCP"
    tool_names = {
        "search": "search_laws",
        "article": "get_law_article",
        "version": "get_law_version_status",
    }

    def __init__(self, mode: str = "success") -> None:
        self.mode = mode
        self.requests: list[dict] = []

    def search_laws(self, request: LegalSearchRequest) -> list[ProviderSource]:
        self.requests.append(guarded_payload(request))
        self._raise_transport_error()
        records = deepcopy(_FAKE_RECORDS)
        if self.mode == "malformed":
            return [{"provider": "FAKE_MCP", "unexpected": True}]  # type: ignore[return-value]
        if self.mode == "oversized":
            records[0]["article_text"] = "虚构条文" * 6000
        return records[: request.max_results]  # normalized and validated by the service boundary

    def get_law_article(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        del current_source, timeout_seconds
        self._raise_transport_error()
        return ProviderSource.model_validate(self._find(provider_record_id))

    def get_law_version_status(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        del current_source, timeout_seconds
        self._raise_transport_error()
        return ProviderSource.model_validate(self._find(provider_record_id))

    def _find(self, provider_record_id: str) -> dict:
        for item in _FAKE_RECORDS:
            if item["provider_record_id"] == provider_record_id:
                return deepcopy(item)
        raise LegalResearchError(
            "LEGAL_RESEARCH_SOURCE_VALIDATION_FAILED",
            "Fake provider 中不存在该虚构来源。",
            status_code=404,
        )

    def _raise_transport_error(self) -> None:
        if self.mode == "timeout":
            raise LegalResearchError(
                MCP_TIMEOUT, "Fake MCP 请求超时。", status_code=504, retryable=True
            )
        if self.mode == "unavailable":
            raise LegalResearchError(
                MCP_UNAVAILABLE, "Fake MCP 服务不可用。", status_code=503, retryable=True
            )


_FAKE_RECORDS = [
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-standalone-law-a2",
        "title": "虚构独立合同测试规则",
        "document_type": "LAW",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第二条",
        "article_text": "本虚构条文仅用于测试可独立采用的有效来源。",
        "provider_summary": "独立有效来源的虚构摘要。",
        "promulgation_date": "2021-01-01",
        "effective_date": "2021-02-01",
        "expiry_date": None,
        "status": "effective",
        "version_label": "虚构 2021 版",
        "source_url": "https://example.invalid/fake-law/standalone/a2",
        "raw_response_reference": "fake:standalone:a2",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-law-effective-v1-a1",
        "title": "虚构建设合同研究规则",
        "document_type": "LAW",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第一条",
        "article_text": "本虚构条文仅用于测试：合同研究请求应以已确认事实和争点为基础。",
        "provider_summary": "这是与条文正文不同的虚构数据库摘要。",
        "promulgation_date": "2020-01-01",
        "effective_date": "2020-02-01",
        "expiry_date": None,
        "status": "effective",
        "version_label": "虚构 2020 版",
        "source_url": "https://example.invalid/fake-law/effective-v1/a1",
        "raw_response_reference": "fake:effective-v1:a1",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-law-effective-v1-a1",
        "title": "虚构建设合同研究规则",
        "document_type": "LAW",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第一条",
        "article_text": "本虚构条文仅用于测试：合同研究请求应以已确认事实和争点为基础。",
        "provider_summary": "重复召回记录。",
        "promulgation_date": "2020-01-01",
        "effective_date": "2020-02-01",
        "expiry_date": None,
        "status": "effective",
        "version_label": "虚构 2020 版",
        "source_url": "https://example.invalid/fake-law/effective-v1/a1",
        "raw_response_reference": "fake:duplicate:effective-v1:a1",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-law-amended-v2-a1",
        "title": "虚构建设合同研究规则",
        "document_type": "LAW",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第一条",
        "article_text": "本虚构修订条文仅用于测试：研究结论应记录来源版本。",
        "provider_summary": "虚构修订版摘要。",
        "promulgation_date": "2023-01-01",
        "effective_date": "2023-03-01",
        "expiry_date": None,
        "status": "amended",
        "version_label": "虚构 2023 修订版",
        "source_url": "https://example.invalid/fake-law/amended-v2/a1",
        "raw_response_reference": "fake:amended-v2:a1",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-rule-repealed-a8",
        "title": "虚构已废止工程规定",
        "document_type": "ADMINISTRATIVE_REGULATION",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第八条",
        "article_text": "本虚构条文仅用于测试废止状态。",
        "provider_summary": "已废止的虚构规定。",
        "promulgation_date": "2015-01-01",
        "effective_date": "2015-02-01",
        "expiry_date": "2021-12-31",
        "status": "repealed",
        "version_label": "虚构废止版",
        "source_url": "https://example.invalid/fake-rule/repealed/a8",
        "raw_response_reference": "fake:repealed:a8",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-rule-future-a3",
        "title": "虚构尚未生效规则",
        "document_type": "JUDICIAL_INTERPRETATION",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第三条",
        "article_text": "本虚构条文仅用于测试尚未生效状态。",
        "provider_summary": "尚未生效的虚构规则。",
        "promulgation_date": "2098-01-01",
        "effective_date": "2099-01-01",
        "expiry_date": None,
        "status": "not_yet_effective",
        "version_label": "虚构未来版",
        "source_url": "https://example.invalid/fake-rule/future/a3",
        "raw_response_reference": "fake:future:a3",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-rule-unknown-a5",
        "title": "虚构效力未知规则",
        "document_type": "LAW",
        "issuing_authority": None,
        "jurisdiction": "CN_MAINLAND",
        "article_number": "第五条",
        "article_text": "本虚构条文仅用于测试效力未知状态。",
        "provider_summary": "数据库未提供效力元数据。",
        "promulgation_date": None,
        "effective_date": None,
        "expiry_date": None,
        "status": "unknown",
        "version_label": None,
        "source_url": "https://example.invalid/fake-rule/unknown/a5",
        "raw_response_reference": "fake:unknown:a5",
        "content_kind": "ARTICLE_TEXT",
    },
    {
        "provider": "FAKE_MCP",
        "provider_record_id": "fictional-summary-only",
        "title": "虚构仅摘要记录",
        "document_type": "LAW",
        "issuing_authority": "虚构规则发布机构",
        "jurisdiction": "CN_MAINLAND",
        "article_number": None,
        "article_text": None,
        "provider_summary": "这只是摘要，不是法条正文。",
        "promulgation_date": "2020-01-01",
        "effective_date": "2020-02-01",
        "expiry_date": None,
        "status": "effective",
        "version_label": "虚构摘要记录",
        "source_url": "https://example.invalid/fake-summary",
        "raw_response_reference": "fake:summary-only",
        "content_kind": "SUMMARY_ONLY",
    },
]
