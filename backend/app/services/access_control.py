"""工作区访问口令：读取配置，校验请求携带的口令。"""

from __future__ import annotations

import hmac
import os


def configured_access_token() -> str:
    return os.getenv("LEXFLOW_ACCESS_TOKEN", "").strip()


def access_token_matches(provided: str | None) -> bool:
    expected = configured_access_token()
    return not expected or bool(provided and hmac.compare_digest(provided, expected))
