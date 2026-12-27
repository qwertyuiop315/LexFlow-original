from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import date
from typing import Any

from pydantic import ValidationError

from ...clock import utc_now
from .errors import MCP_INVALID_RESPONSE, LegalResearchError
from .schemas import NormalizedLegalSource, ProviderSource


def normalize_sources(values: Iterable[Any]) -> list[NormalizedLegalSource]:
    normalized: list[NormalizedLegalSource] = []
    seen: set[tuple[str, str]] = set()
    try:
        for raw in values:
            source = raw if isinstance(raw, ProviderSource) else ProviderSource.model_validate(raw)
            item = normalize_source(source)
            key = (item.source_identity_hash, item.content_hash)
            if key in seen:
                continue
            seen.add(key)
            normalized.append(item)
    except (ValidationError, TypeError, ValueError) as error:
        raise LegalResearchError(
            MCP_INVALID_RESPONSE,
            "MCP 返回结果未通过标准化校验。",
            status_code=502,
            retryable=False,
            details={"error_type": type(error).__name__},
        ) from error
    return normalized


def normalize_source(source: ProviderSource) -> NormalizedLegalSource:
    title = _compact(source.title)
    article_number = _optional_compact(source.article_number)
    article_text = _optional_compact(source.article_text, limit=20000)
    provider_summary = _optional_compact(source.provider_summary, limit=4000)
    identity_payload = {
        "provider": source.provider,
        "provider_record_id": _compact(source.provider_record_id),
        "jurisdiction": source.jurisdiction.upper(),
        "document_type": source.document_type,
        "article_number": article_number or "",
        "version_label": _optional_compact(source.version_label) or "",
    }
    content_payload = {
        # A provider summary is metadata when authoritative article text exists;
        # summary wording changes must not create duplicate versions of one text.
        "source_text": article_text or provider_summary or "",
        "content_kind": source.content_kind,
    }
    return NormalizedLegalSource(
        provider=source.provider,
        provider_record_id=identity_payload["provider_record_id"],
        title=title,
        document_type=source.document_type,
        issuing_authority=_optional_compact(source.issuing_authority),
        jurisdiction=identity_payload["jurisdiction"],
        article_number=article_number,
        article_text=article_text,
        provider_summary=provider_summary,
        promulgation_date=_date(source.promulgation_date),
        effective_date=_date(source.effective_date),
        expiry_date=_date(source.expiry_date),
        status=source.status,
        version_label=_optional_compact(source.version_label),
        source_url=_optional_compact(source.source_url, limit=1000),
        retrieved_at=utc_now(),
        source_identity_hash=_hash(identity_payload),
        content_hash=_hash(content_payload),
        raw_response_reference=_optional_compact(source.raw_response_reference, limit=500),
        content_kind=source.content_kind,
    )


def _compact(value: str, *, limit: int = 500) -> str:
    normalized = re.sub(r"\s+", " ", value or "").strip()
    if not normalized or len(normalized) > limit:
        raise ValueError("provider field is empty or exceeds its allowed length")
    return normalized


def _optional_compact(value: str | None, *, limit: int = 500) -> str | None:
    if value is None:
        return None
    normalized = re.sub(r"\s+", " ", value).strip()
    if not normalized:
        return None
    if len(normalized) > limit:
        raise ValueError("provider field exceeds its allowed length")
    return normalized


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _hash(value: dict) -> str:
    canonical = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
