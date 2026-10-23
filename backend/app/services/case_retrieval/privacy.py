from __future__ import annotations

import re
from typing import Any

from .errors import CaseRetrievalError, PRIVACY_BOUNDARY_VIOLATION
from .schemas import CaseSearchRequest


FORBIDDEN_FIELDS = frozenset({
    "raw_facts",
    "raw_text",
    "document_text",
    "full_contract",
    "identity_information",
    "redaction_text",
})
FORBIDDEN_SENTINELS = (
    "SENTINEL_PERSON_NAME",
    "SENTINEL_ID_CARD",
    "SENTINEL_PHONE",
    "SENTINEL_BANK_ACCOUNT",
    "SENTINEL_FULL_ADDRESS",
)
HIGH_RISK_PATTERNS = (
    re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    re.compile(r"(?:身份证|身份证号|手机号|联系电话|银行账号|银行卡号)\s*[:：]?\s*\S+"),
)


def guarded_payload(request: CaseSearchRequest) -> dict[str, Any]:
    payload = request.model_dump(mode="json")
    unexpected = set(payload) & FORBIDDEN_FIELDS
    text = "\n".join(_walk_strings(payload))
    violations = [sentinel for sentinel in FORBIDDEN_SENTINELS if sentinel in text]
    if any(pattern.search(text) for pattern in HIGH_RISK_PATTERNS):
        violations.append("high_risk_identifier_pattern")
    if unexpected or violations:
        raise CaseRetrievalError(
            PRIVACY_BOUNDARY_VIOLATION,
            "类案检索请求包含原文、禁止字段或高风险身份信息。",
            status_code=422,
            details={"unexpected_fields": sorted(unexpected), "violations": violations},
        )
    return payload


def _walk_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item)
