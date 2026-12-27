from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import date
from typing import Any

from pydantic import ValidationError

from .errors import INVALID_PROVIDER_RESULT, CaseRetrievalError
from .schemas import NormalizedCaseRecord, ProviderCaseRecord


def normalize_records(values: Iterable[Any]) -> list[NormalizedCaseRecord]:
    records: list[NormalizedCaseRecord] = []
    seen: set[tuple[str, str]] = set()
    try:
        for value in values:
            record = (
                value
                if isinstance(value, ProviderCaseRecord)
                else ProviderCaseRecord.model_validate(value)
            )
            normalized = normalize_record(record)
            key = (normalized.source_identity_hash, normalized.content_hash)
            if key not in seen:
                records.append(normalized)
                seen.add(key)
    except (ValidationError, TypeError, ValueError) as error:
        raise CaseRetrievalError(
            INVALID_PROVIDER_RESULT,
            "类案 Provider 返回结果未通过标准化校验。",
            status_code=502,
            details={"error_type": type(error).__name__},
        ) from error
    return records


def normalize_record(record: ProviderCaseRecord) -> NormalizedCaseRecord:
    identity = {
        "provider": record.provider,
        "provider_record_id": record.provider_record_id.strip(),
        "case_number": (record.case_number or "").strip(),
    }
    content = {
        "facts_summary": (record.facts_summary or "").strip(),
        "issue": (record.issue or "").strip(),
        "reasoning_excerpt": (record.reasoning_excerpt or "").strip(),
    }
    return NormalizedCaseRecord(
        provider=record.provider,
        provider_record_id=record.provider_record_id.strip(),
        case_name=_compact_optional(record.case_name),
        case_number=_compact_optional(record.case_number),
        court_name=_compact_optional(record.court_name),
        court_level=_compact_optional(record.court_level),
        jurisdiction=_compact_optional(record.jurisdiction),
        document_type=_compact_optional(record.document_type),
        cause_of_action=_compact_optional(record.cause_of_action),
        procedure=_compact_optional(record.procedure),
        judgment_date=_parse_date(record.judgment_date),
        outcome=_compact_optional(record.outcome),
        provider_summary=_compact_optional(record.facts_summary, 4000),
        source_excerpt=_compact_optional(record.reasoning_excerpt, 10000),
        content_kind="FULL_TEXT"
        if record.reasoning_excerpt
        else ("SUMMARY_ONLY" if record.facts_summary else "UNKNOWN"),
        source_url=_compact_optional(record.source_url, 1000),
        source_identity_hash=_hash(identity),
        content_hash=_hash(content),
    )


def _compact_optional(value: str | None, limit: int = 500) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", value).strip()
    if not value:
        return None
    if len(value) > limit:
        raise ValueError("provider field exceeds allowed length")
    return value


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    normalized = str(value).strip().replace(".", "-").replace("/", "-")
    return date.fromisoformat(normalized)


def _hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
