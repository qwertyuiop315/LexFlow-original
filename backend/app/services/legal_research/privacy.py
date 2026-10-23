from __future__ import annotations

import re
from typing import Any

from .errors import LegalResearchError, PRIVACY_BOUNDARY_VIOLATION
from .schemas import LegalSearchRequest


ALLOWED_SENT_FIELDS = frozenset({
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
})
FORBIDDEN_SENTINELS = (
    "SENTINEL_PERSON_NAME",
    "SENTINEL_ID_CARD",
    "SENTINEL_PHONE",
    "SENTINEL_BANK_ACCOUNT",
    "SENTINEL_FULL_ADDRESS",
    "SENTINEL_RAW_CONTRACT",
)
HIGH_RISK_PATTERNS = (
    re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    re.compile(r"(?:银行账号|银行卡号|账户)\s*[:：]?\s*\d{12,24}"),
)


def guarded_payload(request: LegalSearchRequest) -> dict[str, Any]:
    serialized = request.model_dump(mode="json")
    payload = {field: serialized[field] for field in ALLOWED_SENT_FIELDS}
    unexpected = set(payload) - ALLOWED_SENT_FIELDS
    text = "\n".join(_walk_strings(payload))
    violations = [sentinel for sentinel in FORBIDDEN_SENTINELS if sentinel in text]
    if any(pattern.search(text) for pattern in HIGH_RISK_PATTERNS):
        violations.append("high_risk_identifier_pattern")
    if unexpected or violations:
        raise LegalResearchError(
            PRIVACY_BOUNDARY_VIOLATION,
            "法律检索请求包含禁止外发的字段或敏感信息。",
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
