from __future__ import annotations

from typing import Any

from .errors import COMPARISON_VALIDATION_FAILED, CaseComparisonError
from .prompts import DISCLAIMER
from .schemas import CaseComparisonResponse


def validate_comparison(
    response: CaseComparisonResponse | dict[str, Any],
    context: list[dict[str, Any]],
) -> CaseComparisonResponse:
    try:
        parsed = (
            response
            if isinstance(response, CaseComparisonResponse)
            else CaseComparisonResponse.model_validate(response)
        )
    except Exception as error:
        raise CaseComparisonError(
            COMPARISON_VALIDATION_FAILED, "类案比较结果未通过结构化校验。", status_code=422
        ) from error
    allowed = {int(item["citation_id"]): item for item in context}
    seen: set[int] = set()
    for item in parsed.items:
        if item.citation_id not in allowed or item.citation_id in seen:
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED, "比较结果引用了不存在或重复的案例。", status_code=422
            )
        seen.add(item.citation_id)
        expected = allowed[item.citation_id]
        source = expected["source"]
        if expected.get("legal_treatment") not in {
            "supporting",
            "adverse",
            "distinguished",
            "neutral",
            "mixed",
            "unknown",
        }:
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED, "类案法律处理方式无效。", status_code=422
            )
        if item.source_record_id != int(expected["source_record_id"]) or item.issue_id != int(
            expected["issue_id"]
        ):
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED,
                "比较结果的引用关系与 adopted 案例不一致。",
                status_code=422,
            )
        for field, source_field in (
            ("case_name", "case_name"),
            ("case_number", "case_number"),
            ("court", "court_name"),
        ):
            if getattr(item, field) != source.get(source_field):
                raise CaseComparisonError(
                    COMPARISON_VALIDATION_FAILED,
                    f"比较结果修改了来源字段 {field}。",
                    status_code=422,
                )
        expected_date = source.get("judgment_date")
        if item.judgment_date != expected_date:
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED, "比较结果修改或补充了裁判日期。", status_code=422
            )
        if item.legal_value != expected.get("legal_treatment") and expected.get(
            "legal_treatment"
        ) in {"supporting", "adverse", "distinguished", "neutral"}:
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED,
                "比较结果修改了人工确认的法律处理方式。",
                status_code=422,
            )
    if seen != set(allowed):
        raise CaseComparisonError(
            COMPARISON_VALIDATION_FAILED, "比较结果遗漏了 adopted 案例。", status_code=422
        )
    if parsed.disclaimer != DISCLAIMER:
        raise CaseComparisonError(
            COMPARISON_VALIDATION_FAILED, "比较结果缺少固定免责声明。", status_code=422
        )
    return parsed
