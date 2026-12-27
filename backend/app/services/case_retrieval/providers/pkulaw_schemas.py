from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from ..errors import INVALID_PROVIDER_RESULT, CaseRetrievalError
from ..schemas import CaseSearchRequest, ProviderCaseRecord

# The official case services are MCP servers.  Their concrete tool names are
# server metadata, not a LexFlow-owned contract, so production uses discovery
# by default instead of assuming a historical tool name such as get_case_list.
DEFAULT_CASE_SEARCH_TOOL = "auto"


def resolve_case_search_tool(tools: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """Choose only a server-advertised case-search tool, never invent one."""
    candidates: list[tuple[int, str, dict[str, Any]]] = []
    for tool in tools:
        name = tool.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        text = " ".join(
            value
            for value in (name, tool.get("title"), tool.get("description"))
            if isinstance(value, str)
        ).lower()
        score = 0
        if name.lower() in {"search_case", "search_cases", "case_search", "get_case_list"}:
            score += 100
        if any(token in text for token in ("case", "judgment", "案例", "裁判", "文书")):
            score += 20
        if any(token in text for token in ("search", "检索", "查询")):
            score += 10
        if (
            any(token in text for token in ("detail", "详情", "全文", "by_id", "get_case"))
            and score < 100
        ):
            score -= 15
        if score > 0:
            candidates.append((score, name.strip(), tool))
    if not candidates:
        available = [item.get("name") for item in tools if isinstance(item.get("name"), str)]
        raise _invalid_with_details(
            "北大法宝类案 MCP 未公开可识别的案例检索工具。",
            {"available_tools": available},
        )
    candidates.sort(key=lambda item: (-item[0], item[1]))
    _, name, tool = candidates[0]
    return name, tool


def build_search_arguments(
    request: CaseSearchRequest,
    *,
    max_results: int,
    input_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Legacy get_case_list accepted title/fulltext and case filters.  Modern
    # PKULaw MCP services expose their input schema through tools/list; use it
    # to choose an exact query field without guessing unsupported parameters.
    terms = list(
        dict.fromkeys(
            [
                *request.base_terms,
                *request.ai_suggested_terms,
                *request.confirmed_terms,
                *request.legal_relationships,
            ]
        )
    )
    # ``get_case_list`` treats ``title`` as a relatively strict title/案由
    # condition.  An issue title (for example “公司以不能胜任工作为由解除劳动
    # 合同是否违法”) is not an official case title and using it here regularly
    # produces a false zero-result search.  Use the business case category as
    # the broad entry point, then use concise, reviewable legal fact terms in
    # ``fulltext``.  The LLM ranking step still receives only the MCP-returned
    # records and never creates cases.
    title = _search_title(request, terms)
    facts = _search_fulltext(request, terms)
    arguments: dict[str, Any] = {
        "title": title or None,
        "fulltext": facts or None,
        # caseClassName is a PKULaw document category (for example 民事、
        # 行政、刑事), not a LexFlow business case type such as 劳动争议 or
        # 合同纠纷. Passing the latter makes the real MCP legitimately return
        # zero records, so send it only when the value is in the provider's
        # known category vocabulary.
        "caseClassName": _pkulaw_case_class(request.case_type),
        "court": request.court_levels[0] if request.court_levels else None,
    }
    start_date = request.date_range.get("start") or request.date_range.get("start_date")
    end_date = request.date_range.get("end") or request.date_range.get("end_date")
    if start_date:
        arguments["startLastInstanceDate"] = _pkulaw_date(start_date)
    if end_date:
        arguments["endLastInstanceDate"] = _pkulaw_date(end_date)
    arguments = {key: value for key, value in arguments.items() if value not in (None, "")}
    properties = input_schema.get("properties", {}) if isinstance(input_schema, dict) else {}
    if not isinstance(properties, dict) or not properties:
        return arguments

    query_text = "；".join(item for item in (title, facts) if item)
    for name in ("query", "keyword", "keywords", "search_text", "searchText", "text", "content"):
        if name in properties and name not in arguments and query_text:
            arguments[name] = query_text
            break
    if "case_type" in properties:
        document_case_type = _pkulaw_search_case_type(request.case_type)
        if document_case_type:
            arguments["case_type"] = document_case_type
    if "doc_type" in properties:
        # Keep the semantic service broad unless the workflow has an explicit
        # document-type constraint.  A recommendation should not silently
        # exclude rulings merely because it guessed a document type.
        requested_doc_type = getattr(request, "document_type", None)
        if requested_doc_type:
            arguments["doc_type"] = requested_doc_type
    if "courthouse_name" in properties and request.jurisdiction:
        # jurisdiction is an abstract LexFlow field and is not a courthouse
        # name.  Do not send it to a strict provider field.
        pass
    if "courthouse_province" in properties:
        province = _province_from_jurisdiction(request.jurisdiction)
        if province:
            arguments["courthouse_province"] = province
    if "decision_date_start" in properties:
        start_date = request.date_range.get("start") or request.date_range.get("start_date")
        if start_date:
            arguments["decision_date_start"] = str(start_date)
    if "decision_date_end" in properties:
        end_date = request.date_range.get("end") or request.date_range.get("end_date")
        if end_date:
            arguments["decision_date_end"] = str(end_date)
    for name in ("limit", "pageSize", "page_size", "max_results", "maxResults"):
        if name in properties:
            arguments[name] = max_results
            break
    if "size" in properties:
        arguments["size"] = min(max_results, 10)
    # MCP schemas are authoritative.  Do not submit local-only field names.
    return {key: value for key, value in arguments.items() if key in properties}


def _search_title(request: CaseSearchRequest, terms: list[str]) -> str:
    """Return a provider-friendly broad title condition, never an issue question."""
    case_type = (request.case_type or "").strip()
    if case_type:
        return case_type
    cause = (request.cause_of_action or "").strip()
    if (
        cause
        and len(cause) <= 32
        and not any(marker in cause for marker in ("是否", "？", "?", "。"))
    ):
        return cause
    return next((term for term in terms if len(term) <= 32), "")


def _search_fulltext(request: CaseSearchRequest, terms: list[str]) -> str:
    """Build a short high-signal query for PKULaw keyword case search.

    The provider is a keyword search tool, not an embedding endpoint.  Passing
    every extracted fact makes all terms mandatory on some PKULaw deployments;
    extract quoted reasons and stable legal phrases instead.  This is a search
    broadening policy only, never a source or case-content fallback.
    """
    source_text = "；".join(
        value
        for value in [
            request.cause_of_action or "",
            *request.abstract_facts,
            *request.legal_relationships,
            *terms,
        ]
        if value
    )
    candidates: list[str] = []
    candidates.extend(re.findall(r"[“\"']([^”\"']{2,30})[”\"']", source_text))
    # These phrases describe recurring legal issues and are intentionally
    # limited to retrieval vocabulary, rather than manufacturing a conclusion.
    legal_phrases = (
        "劳动合同",
        "解除劳动合同",
        "违法解除",
        "不能胜任工作",
        "培训",
        "调岗",
        "书面通知",
        "经济补偿",
        "赔偿金",
        "合同解除",
        "合同履行",
        "违约责任",
        "工程款",
        "结算",
        "付款",
        "建设工程",
    )
    candidates.extend(phrase for phrase in legal_phrases if phrase in source_text)
    # A short explicit term can be useful when the workflow has already
    # distilled one.  Do not pass long issue questions or raw fact paragraphs.
    candidates.extend(
        term
        for term in terms
        if 2 <= len(term) <= 32
        and not any(marker in term for marker in ("是否", "？", "?", "。", "；"))
    )
    deduplicated = list(dict.fromkeys(item.strip() for item in candidates if item and item.strip()))
    return " ".join(deduplicated[:8])


def parse_search_result(result: dict[str, Any], *, provider_name: str) -> list[ProviderCaseRecord]:
    rows = _extract_rows(result)
    if rows is None:
        raise _invalid("北大法宝类案 MCP 响应缺少结构化案例列表。")
    records: list[ProviderCaseRecord] = []
    try:
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("案例记录不是对象。")
            records.append(_to_record(row, provider_name=provider_name))
    except (ValidationError, TypeError, ValueError) as error:
        raise _invalid("北大法宝类案 MCP 返回的案例记录未通过字段校验。", error) from error
    return records


def _extract_rows(result: dict[str, Any]) -> list[Any] | None:
    # MCP servers commonly return JSON in content[].text, while some gateways
    # expose the tool result directly.  We accept only structured JSON; no
    # markdown or prose is converted into a fake case.
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        rows = _rows_from_value(structured)
        if rows is not None:
            return rows
    if isinstance(result.get("content"), list):
        for item in result["content"]:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            text = item.get("text")
            if not isinstance(text, str):
                continue
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError:
                continue
            rows = _rows_from_value(decoded)
            if rows is not None:
                return rows
        return None
    return _rows_from_value(result)


def _rows_from_value(value: Any) -> list[Any] | None:
    if isinstance(value, list):
        return value
    if not isinstance(value, dict):
        return None
    for key in ("Data", "data", "cases", "records", "items", "results"):
        candidate = value.get(key)
        if isinstance(candidate, list):
            return candidate
        if key in {"data", "Data"} and isinstance(candidate, dict):
            nested = _rows_from_value(candidate)
            if nested is not None:
                return nested
    return None


def _to_record(row: dict[str, Any], *, provider_name: str) -> ProviderCaseRecord:
    def value(*names: str) -> Any:
        for name in names:
            if name in row and row[name] not in (None, ""):
                return row[name]
        return None

    provider_record_id = value(
        "provider_record_id",
        "record_id",
        "case_id",
        "doc_id",
        "gid",
        "id",
        "CaseFlag",
        "唯一标识",
        "文书ID",
    )
    if provider_record_id is None:
        raise ValueError("案例缺少 provider record id。")
    return ProviderCaseRecord(
        provider=provider_name,
        provider_record_id=str(provider_record_id),
        case_name=_string(value("case_name", "Title", "title", "name", "案件名称", "文书名称")),
        case_number=_string(value("case_number", "CaseFlag", "case_no", "doc_no", "案号")),
        court_name=_string(
            value(
                "court_name",
                "LastInstanceCourt",
                "Court",
                "court",
                "courthouse_name",
                "法院",
                "审理法院",
            )
        ),
        court_level=_string(value("court_level", "法院层级")),
        jurisdiction=_string(value("jurisdiction", "地区", "地域")),
        document_type=_join(
            value("document_type", "DocumentAttr", "doc_type", "文书类型", "案件类型")
        ),
        cause_of_action=_join(value("cause_of_action", "Category", "cause", "案由")),
        procedure=_join(value("procedure", "TrialStep", "审级", "审理程序"))
        or _string(value("CaseClassName")),
        judgment_date=_string(
            value(
                "judgment_date",
                "LastInstanceDate",
                "judgmentDate",
                "decision_date",
                "裁判日期",
                "日期",
            )
        ),
        # The provider's ``RefereeResult`` is often a full judgment excerpt,
        # while the normalized persistence field is a short outcome label.
        # Preserve the original text verbatim in the source excerpt below and
        # keep this display field within the established database contract.
        outcome=_short_text(
            value("outcome", "RefereeResult", "referee_result", "result", "裁判结果", "判决结果"),
            255,
        ),
        facts_summary=_case_summary(row),
        issue=_string(value("issue", "ControversialFocus", "issues", "争点", "争议焦点")),
        reasoning_excerpt=_case_reasoning(row),
        source_url=_extract_url(value("source_url", "Url", "url", "文书链接", "原文链接")),
    )


def _string(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return None
    return str(value)


def _short_text(value: Any, maximum: int) -> str | None:
    text = _string(value)
    if not text:
        return text
    normalized = " ".join(text.split())
    return normalized if len(normalized) <= maximum else f"{normalized[: maximum - 1]}…"


def _join(value: Any) -> str | None:
    if isinstance(value, list):
        values = [
            str(item).strip()
            for item in value
            if item not in (None, "") and not isinstance(item, (dict, list))
        ]
        return "；".join(values) if values else None
    return _string(value)


def _case_reasoning(row: dict[str, Any]) -> str | None:
    # Preserve generic provider fields verbatim.  The official PKULaw case
    # response gets labeled sections so the audit/source view can distinguish
    # fact finding, focus, reasoning, basis, and result.
    if not any(
        name in row
        for name in (
            "Identified",
            "identified",
            "RefereeBasis",
            "referee_basis",
            "ControversialFocus",
            "controversial_focus",
            "RefereeResult",
            "referee_result",
        )
    ):
        return _string(
            next(
                (
                    row.get(name)
                    for name in ("reasoning_excerpt", "reasoning", "裁判理由", "裁判说理")
                    if row.get(name) not in (None, "")
                ),
                None,
            )
        )
    parts = []
    focus = _string(
        next(
            (
                row.get(name)
                for name in ("ControversialFocus", "controversial_focus")
                if row.get(name) not in (None, "")
            ),
            None,
        )
    )
    if focus:
        parts.append(f"争议焦点：{focus}")
    for label, names in (
        ("裁判理由", ("Identified", "identified", "reasoning_excerpt", "reasoning")),
        ("裁判依据", ("RefereeBasis", "referee_basis")),
        ("裁判结果", ("RefereeResult", "referee_result")),
    ):
        value = next((row.get(name) for name in names if row.get(name) not in (None, "")), None)
        text = _string(value)
        if text:
            parts.append(f"{label}：{text}")
    return "\n".join(parts) if parts else None


def _case_summary(row: dict[str, Any]) -> str | None:
    if not any(
        name in row
        for name in (
            "Ascertain",
            "ascertain",
            "CaseGrade",
            "case_grade",
            "Category",
            "category",
            "Core",
        )
    ):
        return _string(
            next(
                (
                    row.get(name)
                    for name in ("facts_summary", "fact_summary", "facts", "事实摘要", "案情摘要")
                    if row.get(name) not in (None, "")
                ),
                None,
            )
        )
    parts = []
    for label, names in (
        ("参照级别", ("CaseGrade", "case_grade")),
        ("案由分类", ("Category", "category", "cause_of_action")),
        ("权责关键词", ("CriminalPunish", "Core")),
        ("法院查明事实", ("Ascertain", "ascertain")),
    ):
        value = next((row.get(name) for name in names if row.get(name) not in (None, "")), None)
        text = _join(value)
        if text:
            parts.append(f"{label}：{text}")
    return "\n".join(parts) if parts else None


def _extract_url(value: Any) -> str | None:
    text = _string(value)
    if not text:
        return None
    match = re.search(r"https?://[^)\s]+", text)
    return match.group(0) if match else text


def _pkulaw_date(value: str) -> str:
    # Official examples use YYYY.M.D; accept ISO input from LexFlow and emit
    # the documented dotted form without inventing a date.
    match = re.fullmatch(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", str(value).strip())
    if not match:
        return str(value).strip()
    return f"{match.group(1)}.{int(match.group(2))}.{int(match.group(3))}"


def _pkulaw_case_class(value: str | None) -> str | None:
    if not value:
        return None
    normalized = "".join(value.split())
    aliases = {
        "民事": "民事",
        "民事案件": "民事",
        "民事纠纷": "民事",
        "行政": "行政",
        "行政案件": "行政",
        "刑事": "刑事",
        "刑事案件": "刑事",
        "国家赔偿": "国家赔偿",
        "执行": "执行",
    }
    return aliases.get(normalized)


def _pkulaw_search_case_type(value: str | None) -> str | None:
    """Map LexFlow business types to the semantic API's document category."""
    if not value:
        return None
    normalized = "".join(value.split())
    if normalized in {"刑事", "刑事案件"}:
        return "刑事案件"
    if normalized in {"行政", "行政案件"}:
        return "行政案件"
    if normalized in {"国家赔偿"}:
        return "国家赔偿案件"
    if normalized in {"执行", "执行案件"}:
        return "执行案件"
    if normalized in {"民事", "民事案件", "劳动争议", "合同纠纷", "建设工程纠纷"}:
        return "民事案件"
    return None


def _province_from_jurisdiction(value: str | None) -> str | None:
    if not value:
        return None
    # Only pass an explicit Chinese province/region name.  Internal values
    # such as CN_MAINLAND are not meaningful to the MCP field.
    text = "".join(value.split())
    if text.endswith(("省", "市", "自治区", "特别行政区")) and text != "CN_MAINLAND":
        return text
    return None


def _invalid(message: str, error: BaseException | None = None) -> CaseRetrievalError:
    return CaseRetrievalError(
        INVALID_PROVIDER_RESULT,
        message,
        status_code=502,
        details={"error_type": type(error).__name__} if error else {},
    )


def _invalid_with_details(message: str, details: dict[str, Any]) -> CaseRetrievalError:
    return CaseRetrievalError(
        INVALID_PROVIDER_RESULT,
        message,
        status_code=502,
        details=details,
    )
