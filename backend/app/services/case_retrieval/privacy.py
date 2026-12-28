from __future__ import annotations

import re
import unicodedata
from typing import Any

from ..outbound_guard import PLACEHOLDER, exposed_identifiers, walk_strings
from .errors import PRIVACY_BOUNDARY_VIOLATION, CaseRetrievalError
from .schemas import CaseSearchRequest

FORBIDDEN_FIELDS = {
    "case_id",
    "raw_text",
    "client_name",
    "mapping",
    "placeholder_mapping",
    "source_payload",
}
FORBIDDEN_SENTINELS = (
    "SENTINEL_RAW_PROMPT",
    "SENTINEL_ID_NUMBER",
    "SENTINEL_PHONE_NUMBER",
    "SENTINEL_EMAIL",
    "SENTINEL_BANK_ACCOUNT",
    "SENTINEL_FULL_ADDRESS",
)

# 发给类案来源的只该是抽象后的事实，所以比通用检查再严一层。
_MARK = "\ufffc"
_LABEL = re.compile("身份证|手机号|联系电话|银行账号|银行卡")
# 「联系电话 张三处留存」：标签后面跟着占位符和日期以外的内容。
_LABELED_CONTENT = re.compile(
    r"(?:身份证|手机号|联系电话|银行账号|银行卡号)(?:号码|码|号)?(?:\s*:\s*|\s+)"
    rf"(?![\s{_MARK},、。;)]|(?:19|20)\d{{2}}\s*[-./年])\S"
)
# 「【手机号_001】(138****8000)」：提到号码的那段话里，还有说不清是什么的长数字。
_DATE_OR_AMOUNT = re.compile(
    r"(?<![\d*-])(?:(?:19|20)\d{2}-\d{1,2}-\d{1,2}(?![\d*-])|\d+(?:\.\d+)?\s*[元万亿])"
)
_LOOSE_NUMBER = re.compile(r"\d(?:[ -]*[\d*]){6,}")


def guarded_payload(request: CaseSearchRequest) -> dict[str, Any]:
    payload = request.model_dump(mode="json")
    unexpected = set(payload) & FORBIDDEN_FIELDS
    texts = list(walk_strings(payload))
    violations = [
        sentinel for sentinel in FORBIDDEN_SENTINELS if any(sentinel in text for text in texts)
    ]
    identifier_kinds = exposed_identifiers(texts)
    if not identifier_kinds and any(_leaves_something_out(text) for text in texts):
        identifier_kinds = ["没脱敏干净的内容"]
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


def _leaves_something_out(text: str) -> bool:
    plain = unicodedata.normalize("NFKC", text)
    masked = PLACEHOLDER.sub(_MARK, plain)
    return bool(
        _LABELED_CONTENT.search(masked)
        or (_LABEL.search(plain) and _LOOSE_NUMBER.search(_DATE_OR_AMOUNT.sub("，", masked)))
    )
