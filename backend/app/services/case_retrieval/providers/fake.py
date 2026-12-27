from __future__ import annotations

from copy import deepcopy

from ..privacy import guarded_payload
from ..schemas import CaseSearchRequest, ProviderCaseRecord


class FakeCaseRetrievalProvider:
    provider_name = "FAKE_CASE_PROVIDER"

    def __init__(self, *, mode: str = "success") -> None:
        self.mode = mode
        self.requests: list[dict] = []

    def search_cases(self, request: CaseSearchRequest) -> list[ProviderCaseRecord]:
        self.requests.append(guarded_payload(request))
        if self.mode == "empty":
            return []
        if self.mode == "malformed":
            return [{"provider": "FAKE_CASE_PROVIDER"}]  # type: ignore[return-value]
        return [
            ProviderCaseRecord.model_validate(item)
            for item in deepcopy(_FAKE_CASES[: request.max_results])
        ]


_FAKE_CASES = [
    {
        "provider": "FAKE_CASE_PROVIDER",
        "provider_record_id": "fake-case-contract-001",
        "case_name": "虚构远星建设合同价款纠纷案",
        "case_number": "（虚构）民终字第001号",
        "court_name": "虚构市中级人民法院",
        "court_level": "中级人民法院",
        "jurisdiction": "CN_MAINLAND",
        "document_type": "民事判决书",
        "cause_of_action": "建设工程施工合同纠纷",
        "procedure": "二审",
        "judgment_date": "2024-06-18",
        "outcome": "部分支持工程价款请求",
        "facts_summary": "虚构施工方完成约定工程，双方对结算金额产生争议。",
        "issue": "已完工程量和结算依据如何认定。",
        "reasoning_excerpt": "本院依据合同约定、结算资料和已确认工程量认定应付价款，并对缺乏证据的部分不予支持。",
        "source_url": "https://example.invalid/fake-cases/contract-001",
    },
    {
        "provider": "FAKE_CASE_PROVIDER",
        "provider_record_id": "fake-case-contract-002",
        "case_name": "虚构海岸工程付款争议案",
        "case_number": "（虚构）民初字第002号",
        "court_name": "虚构区人民法院",
        "court_level": "基层人民法院",
        "jurisdiction": "CN_MAINLAND",
        "document_type": "民事判决书",
        "cause_of_action": "建设工程施工合同纠纷",
        "procedure": "一审",
        "judgment_date": "2023-11-02",
        "outcome": "驳回部分未经结算确认的请求",
        "facts_summary": "虚构项目完成后，承包方主张未支付工程款，发包方对工程量提出异议。",
        "issue": "未完成最终结算时付款请求的证据要求。",
        "reasoning_excerpt": "法院区分已确认工程量与待核工程量，仅在证据达到证明标准的范围内支持请求。",
        "source_url": "https://example.invalid/fake-cases/contract-002",
    },
]
