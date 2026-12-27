from __future__ import annotations

import re
from typing import Any

from ..redaction import ENTITY_POLICIES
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
)
LABELED_IDENTIFIER_PATTERN = re.compile(r"(?:身份证|身份证号|手机号|联系电话|银行账号|银行卡号)\s*[:：]?\s*\S+")

# 只认脱敏服务生成的占位符（见 redaction.create_alias）：固定前缀加 3 至 4 位序号。
# 「【手机号_13800138000】」这类夹带真实号码的写法不会被当成占位符。
REDACTION_PLACEHOLDER_PATTERN = re.compile(
    "【(?:"
    + "|".join(sorted({re.escape(policy.alias_prefix) for policy in ENTITY_POLICIES.values()}))
    + ")_[0-9]{3,4}】"
)
PLACEHOLDER_MARK = "【】"
LABELED_PLACEHOLDER_PATTERN = re.compile(
    r"(?:身份证|手机号|联系电话|银行账号|银行卡号)(?:号码|号|码)?\s*(?:为|是|系)?\s*[:：]?\s*" + PLACEHOLDER_MARK
)
# 占位符旁的固定电话、分隔书写的手机号、部分打码的号码等，前两条规则识别不到。
DATE_OR_AMOUNT_PATTERN = re.compile(
    r"(?<![\d*-])(?:(?:19|20)\d{2}-\d{1,2}-\d{1,2}(?![\d*-])|\d+(?:\.\d+)?\s*[元万亿])"
)
LOOSE_NUMBER_PATTERN = re.compile(r"\d(?:[ -]*[\d*]){6,}")


def guarded_payload(request: CaseSearchRequest) -> dict[str, Any]:
    payload = request.model_dump(mode="json")
    unexpected = set(payload) & FORBIDDEN_FIELDS
    text = "\n".join(_walk_strings(payload))
    violations = [sentinel for sentinel in FORBIDDEN_SENTINELS if sentinel in text]
    if any(pattern.search(text) for pattern in HIGH_RISK_PATTERNS) or _has_labeled_identifier(text):
        violations.append("high_risk_identifier_pattern")
    if unexpected or violations:
        raise CaseRetrievalError(
            PRIVACY_BOUNDARY_VIOLATION,
            "类案检索请求包含原文、禁止字段或高风险身份信息。",
            status_code=422,
            details={"unexpected_fields": sorted(unexpected), "violations": violations},
        )
    return payload


def _has_labeled_identifier(text: str) -> bool:
    """标签后只跟脱敏占位符时放行；跟其他内容，或同一段文字里另有号码时仍拦截。"""
    masked = REDACTION_PLACEHOLDER_PATTERN.sub(PLACEHOLDER_MARK, text)
    if LABELED_IDENTIFIER_PATTERN.search(LABELED_PLACEHOLDER_PATTERN.sub(PLACEHOLDER_MARK, masked)):
        return True
    return any(
        LOOSE_NUMBER_PATTERN.search(DATE_OR_AMOUNT_PATTERN.sub(" ， ", masked_line))
        for line, masked_line in zip(text.split("\n"), masked.split("\n"))
        if LABELED_IDENTIFIER_PATTERN.search(line)
    )


def _walk_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item)
