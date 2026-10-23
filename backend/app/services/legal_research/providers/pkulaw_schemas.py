from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..errors import (
    MCP_INVALID_RESPONSE,
    SOURCE_VERSION_UNKNOWN,
    LegalResearchError,
)
from ..schemas import DocumentType, ProviderSource, SourceStatus


SEARCH_TOOL = "search_article"
ARTICLE_TOOL = "get_article"

_DOCUMENT_TYPE_BY_EFFECTIVENESS: dict[str, DocumentType] = {
    "法律": "LAW",
    "行政法规": "ADMINISTRATIVE_REGULATION",
    "司法解释": "JUDICIAL_INTERPRETATION",
    "地方性法规": "LOCAL_REGULATION",
}
_STATUS_BY_TIMELINESS: dict[str, SourceStatus] = {
    "现行有效": "effective",
    "废止或失效": "repealed",
    "已被修改": "amended",
    "尚未施行": "not_yet_effective",
    # The internal status model cannot faithfully represent partial repeal.
    "部分废止或失效": "unknown",
}
_ARTICLE_NUMBER = re.compile(
    r"^(第[〇零一二三四五六七八九十百千万两0-9]+条(?:之[〇零一二三四五六七八九十百千万两0-9]+)?)"
)


class PkulawCanonicalSource(BaseModel):
    """Verified Pkulaw response after provider-specific field mapping."""

    model_config = ConfigDict(extra="forbid")

    provider_record_id: str = Field(min_length=1, max_length=180)
    title: str = Field(min_length=1, max_length=500)
    document_type: DocumentType
    issuing_authority: Optional[str] = Field(default=None, max_length=255)
    jurisdiction: str = Field(default="CN_MAINLAND", min_length=1, max_length=40)
    article_number: Optional[str] = Field(default=None, max_length=120)
    article_text: Optional[str] = Field(default=None, max_length=20000)
    provider_summary: Optional[str] = Field(default=None, max_length=4000)
    promulgation_date: Optional[str] = None
    effective_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status: Optional[SourceStatus] = None
    version_label: Optional[str] = Field(default=None, max_length=160)
    source_url: Optional[str] = Field(default=None, max_length=1000)
    raw_response_reference: Optional[str] = Field(default=None, max_length=500)


SearchArgumentsBuilder = Callable[[dict[str, Any]], dict[str, Any]]
RecordArgumentsBuilder = Callable[[str, Optional[ProviderSource]], dict[str, Any]]
SearchResultParser = Callable[[dict[str, Any]], list[dict[str, Any]]]
RecordResultParser = Callable[[dict[str, Any], Optional[ProviderSource]], dict[str, Any]]


@dataclass(frozen=True)
class PkulawToolContract:
    search_tool: str
    article_tool: str
    build_search_arguments: SearchArgumentsBuilder
    build_article_arguments: RecordArgumentsBuilder
    parse_search_result: SearchResultParser
    parse_article_result: RecordResultParser

    def __post_init__(self) -> None:
        names = {self.search_tool, self.article_tool}
        if len(names) != 2 or any(not item.strip() for item in names):
            raise ValueError("Pkulaw tool contract requires two distinct tool names")


def load_builtin_pkulaw_contract() -> PkulawToolContract:
    return PkulawToolContract(
        search_tool=SEARCH_TOOL,
        article_tool=ARTICLE_TOOL,
        build_search_arguments=_build_search_arguments,
        build_article_arguments=_build_article_arguments,
        parse_search_result=_parse_search_result,
        parse_article_result=_parse_article_result,
    )


def _build_search_arguments(payload: dict[str, Any]) -> dict[str, Any]:
    # search_article performs materially better with a normative question than
    # with a case narrative. Facts, dates and amounts remain available to the
    # downstream LLM ranker, but must not broaden the authoritative-source
    # search into commentary or whole-document results.
    lines = [f"法律问题：{payload['issue_title']}"]
    for label, field in (
        ("法律关系", "legal_relationships"),
        ("检索术语", "confirmed_terms"),
    ):
        values = payload.get(field) or []
        if values:
            lines.append(f"{label}：{'；'.join(values)}")
    return {
        "text": "\n".join(lines),
        "size": min(max(int(payload["max_results"]), 1), 20),
    }


def _build_article_arguments(
    provider_record_id: str,
    current_source: ProviderSource | None,
) -> dict[str, Any]:
    if (
        current_source is None
        or current_source.provider_record_id != provider_record_id
        or not current_source.title.strip()
        or not (current_source.article_number or "").strip()
    ):
        raise LegalResearchError(
            SOURCE_VERSION_UNKNOWN,
            "北大法宝正文查询需要已保存来源的法规标题和条号。",
            status_code=409,
            retryable=False,
        )
    return {
        "title": current_source.title.strip(),
        "number": current_source.article_number.strip(),
    }


def _parse_search_result(result: dict[str, Any]) -> list[dict[str, Any]]:
    payload = _extract_tool_payload(result)
    if not isinstance(payload, list):
        raise _invalid_response("北大法宝 search_article 未返回结果数组。")
    mapped: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            raise _invalid_response("北大法宝 search_article 返回了非对象结果。")
        effectiveness = _string(item, "effectiveness")
        if effectiveness not in _DOCUMENT_TYPE_BY_EFFECTIVENESS:
            # LexFlow currently supports only four authoritative document types.
            continue
        mapped.append(_map_record(item, current_source=None))
    return mapped


def _parse_article_result(
    result: dict[str, Any],
    current_source: ProviderSource | None,
) -> dict[str, Any]:
    payload = _extract_tool_payload(result)
    if not isinstance(payload, dict):
        raise _invalid_response("北大法宝 get_article 未返回法条对象。")
    return _map_record(payload, current_source=current_source)


def _extract_tool_payload(result: dict[str, Any]) -> Any:
    content = result.get("content")
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            text = block.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            try:
                return json.loads(text)
            except json.JSONDecodeError as error:
                raise _invalid_response(
                    "北大法宝 MCP 文本内容不是结构化 JSON。",
                    error=error,
                ) from error
    structured = result.get("structuredContent")
    if isinstance(structured, (dict, list)):
        return structured
    raise _invalid_response("北大法宝 MCP 响应缺少结构化文本内容。")


def _map_record(
    item: dict[str, Any],
    *,
    current_source: ProviderSource | None,
) -> dict[str, Any]:
    provider_record_id = _required_string(item, "gid")
    title = _required_string(item, "title")
    if current_source is not None:
        if current_source.provider_record_id != provider_record_id:
            raise _invalid_response("北大法宝返回了与请求不一致的来源 ID。")
        if _compact(current_source.title) != _compact(title):
            raise _invalid_response("北大法宝返回了与请求不一致的法规标题。")

    raw_article = _string(item, "article")
    article_number, article_text = _split_article(raw_article)
    if current_source is not None:
        expected_number = (current_source.article_number or "").strip() or None
        if article_number and expected_number and article_number != expected_number:
            raise _invalid_response("北大法宝返回了与请求不一致的法条编号。")
        article_number = article_number or expected_number

    effectiveness = _string(item, "effectiveness")
    document_type = _DOCUMENT_TYPE_BY_EFFECTIVENESS.get(effectiveness)
    if document_type is None and current_source is not None:
        document_type = current_source.document_type
    if document_type is None:
        raise _invalid_response("北大法宝来源缺少受支持的效力层级。")

    issue_department = _optional_string(item, "issue_department")
    issue_date = _optional_date(item, "issue_date")
    implementation_date = _optional_date(item, "implementation_date")
    source_url = _optional_string(item, "url")
    return {
        "provider_record_id": provider_record_id,
        "title": title,
        "document_type": document_type,
        "issuing_authority": issue_department or _fallback(current_source, "issuing_authority"),
        "jurisdiction": "CN_MAINLAND",
        "article_number": article_number,
        "article_text": article_text,
        # Pkulaw exposes no separate summary field in this contract.
        "provider_summary": None,
        "promulgation_date": issue_date or _fallback(current_source, "promulgation_date"),
        "effective_date": implementation_date or _fallback(current_source, "effective_date"),
        "expiry_date": _fallback(current_source, "expiry_date"),
        "status": _STATUS_BY_TIMELINESS.get(_string(item, "timeliness"), "unknown"),
        "version_label": _fallback(current_source, "version_label"),
        "source_url": source_url or _fallback(current_source, "source_url"),
        "raw_response_reference": f"pkulaw:{provider_record_id}",
    }


def _split_article(value: str) -> tuple[str | None, str | None]:
    normalized = value.strip()
    if not normalized:
        return None, None
    match = _ARTICLE_NUMBER.match(normalized)
    if not match:
        return None, normalized
    number = match.group(1)
    body = normalized[match.end():].lstrip(" \t\u3000：:")
    return number, body or None


def _required_string(value: dict[str, Any], field: str) -> str:
    result = _string(value, field)
    if not result:
        raise _invalid_response(f"北大法宝响应缺少 {field}。")
    return result


def _string(value: dict[str, Any], field: str) -> str:
    raw = value.get(field, "")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise _invalid_response(f"北大法宝响应字段 {field} 类型错误。")
    return raw.strip()


def _optional_string(value: dict[str, Any], field: str) -> str | None:
    return _string(value, field) or None


def _optional_date(value: dict[str, Any], field: str) -> str | None:
    raw = _optional_string(value, field)
    if raw is None:
        return None
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as error:
        raise _invalid_response(
            f"北大法宝响应字段 {field} 不是 ISO 日期。",
            error=error,
        ) from error


def _fallback(source: ProviderSource | None, field: str) -> Any:
    if source is None:
        return None
    value = getattr(source, field)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _compact(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _invalid_response(
    message: str,
    *,
    error: BaseException | None = None,
) -> LegalResearchError:
    details = {"error_type": type(error).__name__} if error is not None else {}
    return LegalResearchError(
        MCP_INVALID_RESPONSE,
        message,
        status_code=502,
        retryable=False,
        details=details,
    )


def to_provider_source(value: dict[str, Any]) -> ProviderSource:
    try:
        source = PkulawCanonicalSource.model_validate(value)
        article_text = (source.article_text or "").strip() or None
        provider_summary = (source.provider_summary or "").strip() or None
        return ProviderSource(
            provider="PKULAW_MCP",
            provider_record_id=source.provider_record_id,
            title=source.title,
            document_type=source.document_type,
            issuing_authority=source.issuing_authority,
            jurisdiction=source.jurisdiction,
            article_number=source.article_number,
            article_text=article_text,
            provider_summary=provider_summary,
            promulgation_date=source.promulgation_date,
            effective_date=source.effective_date,
            expiry_date=source.expiry_date,
            status=source.status or "unknown",
            version_label=source.version_label,
            source_url=source.source_url,
            raw_response_reference=source.raw_response_reference,
            content_kind="ARTICLE_TEXT" if article_text else "SUMMARY_ONLY",
        )
    except (TypeError, ValueError) as error:
        raise _invalid_response(
            "北大法宝 MCP 响应缺少必要字段或字段类型错误。",
            error=error,
        ) from error
