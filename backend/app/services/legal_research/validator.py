from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from ...clock import utc_now
from .schemas import LegalSearchRequest, NormalizedLegalSource, SourceValidation


def validate_sources(
    sources: Iterable[NormalizedLegalSource],
    request: LegalSearchRequest,
) -> list[tuple[NormalizedLegalSource, SourceValidation]]:
    items = list(sources)
    identity_versions: dict[str, set[str]] = {}
    for item in items:
        law_key = f"{item.provider}:{item.title}:{item.article_number or ''}"
        identity_versions.setdefault(law_key, set()).add(item.version_label or "unknown")
    return [
        (
            item,
            validate_source(
                item,
                request,
                has_multiple_versions=len(
                    identity_versions[f"{item.provider}:{item.title}:{item.article_number or ''}"]
                )
                > 1,
            ),
        )
        for item in items
    ]


def validate_source(
    source: NormalizedLegalSource,
    request: LegalSearchRequest,
    *,
    has_multiple_versions: bool = False,
) -> SourceValidation:
    invalid: list[str] = []
    warnings: list[str] = []
    effective_at = request.effective_at or date.today()

    if source.jurisdiction != request.jurisdiction:
        invalid.append("来源法域与检索请求不匹配。")
    if source.document_type not in request.document_types:
        invalid.append("来源文件类型不在检索范围内。")
    if source.content_kind != "ARTICLE_TEXT" or not source.article_text:
        invalid.append("来源只有摘要，缺少可核验的法条正文。")
    if not source.article_number:
        invalid.append("来源缺少条文编号。")
    if source.status == "not_yet_effective" or (
        source.effective_date and source.effective_date > effective_at
    ):
        invalid.append("来源在案件效力时点尚未生效。")
    if source.status == "repealed":
        if not source.expiry_date or effective_at > source.expiry_date:
            invalid.append("来源在案件效力时点已经废止。")
        else:
            warnings.append("来源后续已废止，但在案件效力时点可能有效。")
    if (
        source.expiry_date
        and effective_at > source.expiry_date
        and "来源在案件效力时点已经废止。" not in invalid
    ):
        invalid.append("来源在案件效力时点已经失效。")
    if source.status == "amended":
        warnings.append("来源存在修订状态，采用前应确认具体适用版本。")
    if has_multiple_versions:
        warnings.append("同一法规条文召回多个版本，应核对案件时点。")

    if invalid:
        status = "INVALID"
        messages = invalid + warnings
    elif source.status == "unknown" or not source.effective_date:
        status = "UNKNOWN"
        messages = warnings + ["效力状态待人工核验。"]
    elif warnings:
        status = "VALID_WITH_WARNING"
        messages = warnings
    else:
        status = "VALID"
        messages = []
    return SourceValidation(status=status, messages=messages, validated_at=utc_now())
