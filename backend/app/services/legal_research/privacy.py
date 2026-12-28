from __future__ import annotations

from typing import Any

from ..outbound_guard import exposed_identifiers, walk_strings
from .errors import PRIVACY_BOUNDARY_VIOLATION, LegalResearchError
from .schemas import LegalSearchRequest

ALLOWED_SENT_FIELDS = frozenset(
    {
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
    }
)
FORBIDDEN_SENTINELS = (
    "SENTINEL_PERSON_NAME",
    "SENTINEL_ID_CARD",
    "SENTINEL_PHONE",
    "SENTINEL_BANK_ACCOUNT",
    "SENTINEL_FULL_ADDRESS",
    "SENTINEL_RAW_CONTRACT",
)


def guarded_payload(request: LegalSearchRequest) -> dict[str, Any]:
    serialized = request.model_dump(mode="json")
    payload = {field: serialized[field] for field in ALLOWED_SENT_FIELDS}
    unexpected = set(payload) - ALLOWED_SENT_FIELDS
    texts = list(walk_strings(payload))
    violations = [
        sentinel for sentinel in FORBIDDEN_SENTINELS if any(sentinel in text for text in texts)
    ]
    identifier_kinds = exposed_identifiers(texts)
    if identifier_kinds:
        violations.append("high_risk_identifier_pattern")
    if unexpected or violations:
        raise LegalResearchError(
            PRIVACY_BOUNDARY_VIOLATION,
            "法律检索请求包含禁止外发的字段或敏感信息。",
            status_code=422,
            details={
                "unexpected_fields": sorted(unexpected),
                "violations": violations,
                "identifier_kinds": identifier_kinds,
            },
        )
    return payload
