"""外发内容的最后一道检查：有没有混进没脱敏的号码。

法规检索和类案检索在把查询发给外部来源之前都会调用这里。检查分两步：

1. 先去掉脱敏后留下的占位符（如 ``【手机号_001】``）。占位符本身带着「手机号」
   这样的字样，不去掉就会把已经脱敏的内容误判成明文。
2. 再逐条查找真实号码。每条文字单独检查，避免把上一条末尾的「手机号」
   和下一条开头的日期拼在一起。

只认脱敏模块真正会生成的占位符：固定的前缀，加三到四位序号。把号码塞进占位符的
写法，如 ``【13800000000_001】`` 和 ``【手机号_13800000000】``，仍会被拦下。

规则和手机端的 ``OutboundCheck`` 一致，用 ``contracts/privacy-cases.json`` 核对。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from typing import Any

from .redaction import ENTITY_POLICIES

PLACEHOLDER = re.compile(
    "【(?:{})_\\d{{3,4}}】".format(
        "|".join(
            sorted(
                {re.escape(policy.alias_prefix) for policy in ENTITY_POLICIES.values()},
                key=len,
                reverse=True,
            )
        )
    )
)

# 顺序即报告顺序。每条规则都要求出现真正的号码，只提到「手机号」三个字不算。
_IDENTIFIER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("身份证号", re.compile(r"(?<!\d)\d{17}[\dXx](?![\dXx])")),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)")),
    (
        "带标签的号码",
        re.compile(
            r"(?:身份证|手机号|联系电话|联系方式|固定电话)(?:号码|码|号)?\s*[为是:]?\s*"
            r"(?!(?:19|20)\d{2}\s*[-./年])"
            r"\+?\(?\d[\d*Xx() -]{5,}"
        ),
    ),
    ("固定电话", re.compile(r"(?<![\d.-])0\d{2,3}[ -]\d{7,8}(?!\d)")),
    (
        "银行账号",
        re.compile(
            r"(?:银行账号|银行账户|银行卡号|银行卡|账户|账号|卡号)\s*[为是:]?\s*\d(?:[ -]?\d){11,23}"
            # 62 开头的是银联卡，前面没写「卡号」也算。
            r"|(?<!\d)62\d{2}(?:[ -]?\d{4}){3}(?:[ -]?\d{1,3})?(?!\d)"
        ),
    ),
)


def walk_strings(value: Any) -> Iterator[str]:
    """按顺序取出嵌套结构里的每一段文字。"""

    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from walk_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from walk_strings(item)


def exposed_identifiers(texts: Iterable[str]) -> list[str]:
    """返回没脱敏的号码类别；没有就返回空列表。返回值不含号码本身。"""

    found: list[str] = []
    for text in texts:
        # 全角数字和全角冒号先转成半角，避免换个写法就绕过检查。
        cleaned = PLACEHOLDER.sub(" ", unicodedata.normalize("NFKC", text))
        for kind, pattern in _IDENTIFIER_RULES:
            if kind not in found and pattern.search(cleaned):
                found.append(kind)
    return found
