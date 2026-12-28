from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ...legal_research.providers.mcp_transport import McpHttpTransport, McpTransportConfig
from ..errors import PROVIDER_CONFIGURATION_ERROR, CaseRetrievalError
from .fake import FakeCaseRetrievalProvider
from .pkulaw import PkulawCaseProviderConfig, PkulawCaseRetrievalProvider
from .pkulaw_schemas import DEFAULT_CASE_SEARCH_TOOL


@dataclass(frozen=True)
class CaseProviderEnvironmentSettings:
    url: str
    token: str = field(repr=False)
    search_tool: str
    timeout_seconds: float
    max_results: int
    verify_tls: bool

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> CaseProviderEnvironmentSettings:
        # Separate variables are preferred because the current PKULaw endpoint
        # may expose statute tools only.  The shared URL/token are an explicit
        # opt-in fallback for installations where case tools are on the same MCP.
        url = (
            environment.get("PKULAW_CASE_MCP_URL") or environment.get("PKULAW_MCP_URL") or ""
        ).strip()
        token = (
            environment.get("PKULAW_CASE_MCP_TOKEN") or environment.get("PKULAW_MCP_TOKEN") or ""
        ).strip()
        missing = [
            name
            for name, value in (("PKULAW_CASE_MCP_URL", url), ("PKULAW_CASE_MCP_TOKEN", token))
            if not value
        ]
        if missing:
            raise _config("真实类案 Provider 缺少必要配置。", {"missing_fields": missing})
        token = _normalize_token(token)
        parsed = urlsplit(url)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            raise _config("类案 MCP URL 必须是有效的 HTTPS 地址。")
        return cls(
            url=url,
            token=token,
            search_tool=(
                environment.get("PKULAW_CASE_MCP_SEARCH_TOOL") or DEFAULT_CASE_SEARCH_TOOL
            ).strip(),
            timeout_seconds=_number(
                environment.get("PKULAW_CASE_MCP_TIMEOUT_SECONDS"),
                10.0,
                "PKULAW_CASE_MCP_TIMEOUT_SECONDS",
                0.1,
                60.0,
            ),
            max_results=_integer(
                environment.get("PKULAW_CASE_MCP_MAX_RESULTS"),
                20,
                "PKULAW_CASE_MCP_MAX_RESULTS",
                1,
                50,
            ),
            verify_tls=_boolean(
                environment.get("PKULAW_CASE_MCP_VERIFY_TLS"), True, "PKULAW_CASE_MCP_VERIFY_TLS"
            ),
        )


def _normalize_token(value: str) -> str:
    token = value.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        raise _config("类案 MCP Token 不能为空。")
    return token


def create_case_retrieval_provider(*, environment: Mapping[str, str] | None = None):
    values = environment if environment is not None else os.environ
    provider = values.get("CASE_RETRIEVAL_PROVIDER", "fake").strip().lower()
    if provider == "verified_catalog":
        from ...verified_legal_catalog import VerifiedCaseRetrievalProvider

        return VerifiedCaseRetrievalProvider()
    if provider == "fake":
        if not _boolean(
            values.get("CASE_RETRIEVAL_ALLOW_FAKE"),
            True,
            "CASE_RETRIEVAL_ALLOW_FAKE",
        ):
            raise _config(
                "当前环境禁止使用演示类案来源。请配置可用的北大法宝类案 MCP 授权后重试。",
                {"provider": "fake", "required_provider": "pkulaw"},
            )
        return FakeCaseRetrievalProvider()
    if provider != "pkulaw":
        raise _config("不支持的类案 Provider。", {"provider": provider or None})
    settings = CaseProviderEnvironmentSettings.from_environment(values)
    transport = McpHttpTransport(
        McpTransportConfig(
            url=settings.url,
            token=settings.token,
            timeout_seconds=settings.timeout_seconds,
            verify_tls=settings.verify_tls,
        ),
        provider_name="PKULAW_CASE_MCP",
    )
    # A deployment can retain an old case-specific secret while the shared
    # PKULaw legal-research token has been rotated and remains valid.  Keep
    # the case token as the primary credential, but make the independently
    # configured shared credential available for one authenticated retry.
    # This is a credential failover only: it never changes provider, endpoint,
    # query, or the no-fake-data production policy.
    shared_token_value = (values.get("PKULAW_MCP_TOKEN") or "").strip()
    shared_token = _normalize_token(shared_token_value) if shared_token_value else ""
    fallback_transport = None
    if shared_token and shared_token != settings.token:
        fallback_transport = McpHttpTransport(
            McpTransportConfig(
                url=settings.url,
                token=shared_token,
                timeout_seconds=settings.timeout_seconds,
                verify_tls=settings.verify_tls,
            ),
            provider_name="PKULAW_CASE_MCP_SHARED_TOKEN_RETRY",
        )
    return PkulawCaseRetrievalProvider(
        transport,
        PkulawCaseProviderConfig(
            search_tool=settings.search_tool, max_results=settings.max_results
        ),
        fallback_transport=fallback_transport,
    )


def _config(message: str, details: dict | None = None) -> CaseRetrievalError:
    return CaseRetrievalError(
        PROVIDER_CONFIGURATION_ERROR, message, status_code=503, details=details or {}
    )


def _number(value: str | None, default: float, name: str, minimum: float, maximum: float) -> float:
    if not value or not value.strip():
        return default
    try:
        parsed = float(value)
    except ValueError as error:
        raise _config(f"{name} 必须是数字。") from error
    if not minimum <= parsed <= maximum:
        raise _config(f"{name} 超出允许范围。")
    return parsed


def _integer(value: str | None, default: int, name: str, minimum: int, maximum: int) -> int:
    if not value or not value.strip():
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise _config(f"{name} 必须是整数。") from error
    if not minimum <= parsed <= maximum:
        raise _config(f"{name} 超出允许范围。")
    return parsed


def _boolean(value: str | None, default: bool, name: str) -> bool:
    if not value or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise _config(f"{name} 必须是布尔值。")
