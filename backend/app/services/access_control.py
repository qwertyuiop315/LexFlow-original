"""谁能访问这个部署：工作区口令、管理口令的比对，以及允许哪些网页来源。"""

from __future__ import annotations

import hmac
import os
import re

DEFAULT_ORIGINS = (
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001"
)


def configured_access_token() -> str:
    return os.getenv("LEXFLOW_ACCESS_TOKEN", "").strip()


def access_token_matches(provided: str | None) -> bool:
    expected = configured_access_token()
    return not expected or header_token_matches(provided, expected)


def header_token_matches(provided: str | None, expected: str) -> bool:
    """口令可以有中文：compare_digest 只收 ASCII 文字，所以按字节比。

    请求头按 latin-1 解码，要先还原成客户端发来的 UTF-8 字节。
    """
    return hmac.compare_digest((provided or "").encode("latin-1"), expected.encode("utf-8"))


def allowed_origins() -> list[str]:
    """CORS_ORIGINS 里的网页来源，逗号或空格分隔。"""
    return os.getenv("CORS_ORIGINS", DEFAULT_ORIGINS).replace(",", " ").split()


def allowed_origin_regex() -> str | None:
    return os.getenv("CORS_ORIGIN_REGEX") or None


def origin_allowed(origin: str) -> bool:
    """和跨域中间件同一套规则，供本机引擎自己再把一道关。"""
    origins = allowed_origins()
    regex = allowed_origin_regex()
    return "*" in origins or origin in origins or bool(regex and re.fullmatch(regex, origin))
