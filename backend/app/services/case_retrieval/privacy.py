from __future__ import annotations

from typing import Any

from ..outbound_guard import exposed_identifiers, walk_strings
from .errors import PRIVACY_BOUNDARY_VIOLATION, CaseRetrievalError
from .schemas import CaseSearchRequest

FORBIDDEN_FIELDS = frozenset(
    {
        "raw_facts",
        "raw_text",
        "document_text",
        "full_contract",
        "identity_information",
        "redaction_text",
    }
)
FORBIDDEN_SENTINELS = (
    "SENTINEL_PERSON_NAME",
    "SENTINEL_ID_CARD",
    "SENTINEL_PHONE",
    "SENTINEL_BANK_ACCOUNT",
    "SENTINEL_FULL_ADDRESS",
)


def guarded_payload(request: CaseSearchRequest) -> dict[str, Any]:
    payload = request.model_dump(mode="json")
    unexpected = set(payload) & FORBIDDEN_FIELDS
    texts = list(walk_strings(payload))
    violations = [
        sentinel for sentinel in FORBIDDEN_SENTINELS if any(sentinel in text for text in texts)
    ]
    identifier_kinds = exposed_identifiers(texts)
    if identifier_kinds:
        violations.append("high_risk_identifier_pattern")
    if unexpected or violations:
        raise CaseRetrievalError(
            PRIVACY_BOUNDARY_VIOLATION,
            "类案检索请求包含原文、禁止字段或高风险身份信息。",
            status_code=422,
            details={
                "unexpected_fields": sorted(unexpected),
                "violations": violations,
                "identifier_kinds": identifier_kinds,
            },
        )
    return payload
