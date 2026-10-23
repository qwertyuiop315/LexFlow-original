from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping
from urllib.parse import urlsplit

from ..client import LegalResearchClient
from ..errors import PROVIDER_CONFIGURATION_ERROR, LegalResearchError
from .fake import FakeLegalResearchProvider
from .mcp_transport import McpHttpTransport, McpTransportConfig
from .pkulaw import PkulawLegalResearchProvider, PkulawProviderConfig
from .pkulaw_schemas import PkulawToolContract


DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RESULTS = 20


@dataclass(frozen=True)
class PkulawEnvironmentSettings:
    url: str
    token: str = field(repr=False)
    timeout_seconds: float
    max_results: int
    verify_tls: bool

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str],
    ) -> "PkulawEnvironmentSettings":
        url = environment.get("PKULAW_MCP_URL", "").strip()
        token = environment.get("PKULAW_MCP_TOKEN", "").strip()
        missing = [
            name
            for name, value in (
                ("PKULAW_MCP_URL", url),
                ("PKULAW_MCP_TOKEN", token),
            )
            if not value
        ]
        if missing:
            raise _configuration_error(
                "pkulaw provider 缺少必要配置。",
                details={"missing_fields": missing},
            )
        token = _normalize_token(token)
        parsed_url = urlsplit(url)
        if parsed_url.scheme.lower() != "https" or not parsed_url.netloc:
            raise _configuration_error(
                "PKULAW_MCP_URL 必须是有效的 HTTPS 地址。"
            )
        timeout_seconds = _parse_float(
            environment.get("PKULAW_MCP_TIMEOUT_SECONDS"),
            default=DEFAULT_TIMEOUT_SECONDS,
            name="PKULAW_MCP_TIMEOUT_SECONDS",
            minimum=0.1,
            maximum=60.0,
        )
        max_results = _parse_int(
            environment.get("PKULAW_MCP_MAX_RESULTS"),
            default=DEFAULT_MAX_RESULTS,
            name="PKULAW_MCP_MAX_RESULTS",
            minimum=1,
            maximum=50,
        )
        verify_tls = _parse_bool(
            environment.get("PKULAW_MCP_VERIFY_TLS"),
            default=True,
            name="PKULAW_MCP_VERIFY_TLS",
        )
        return cls(
            url=url,
            token=token,
            timeout_seconds=timeout_seconds,
            max_results=max_results,
            verify_tls=verify_tls,
        )


def _normalize_token(value: str) -> str:
    token = value.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        raise _configuration_error("PKULAW_MCP_TOKEN 不能为空。")
    return token


def create_legal_research_provider(
    *,
    environment: Mapping[str, str] | None = None,
    contract: PkulawToolContract | None = None,
) -> LegalResearchClient:
    values = environment if environment is not None else os.environ
    provider = values.get("LEGAL_RESEARCH_PROVIDER", "fake").strip().lower()
    if provider=="verified_catalog":
        from ...verified_legal_catalog import VerifiedLegalResearchProvider
        return VerifiedLegalResearchProvider()
    if provider == "fake":
        return FakeLegalResearchProvider()
    if provider != "pkulaw":
        raise _configuration_error(
            "不支持的法律研究 provider。",
            details={"provider": provider or None},
        )
    settings = PkulawEnvironmentSettings.from_environment(values)
    transport = McpHttpTransport(
        McpTransportConfig(
            url=settings.url,
            token=settings.token,
            timeout_seconds=settings.timeout_seconds,
            verify_tls=settings.verify_tls,
        ),
        provider_name="PKULAW_MCP",
    )
    return PkulawLegalResearchProvider(
        transport,
        PkulawProviderConfig(max_results=settings.max_results),
        contract=contract,
    )


def _configuration_error(
    message: str,
    *,
    details: dict | None = None,
) -> LegalResearchError:
    return LegalResearchError(
        PROVIDER_CONFIGURATION_ERROR,
        message,
        status_code=503,
        retryable=False,
        details=details or {},
    )


def _parse_float(
    value: str | None,
    *,
    default: float,
    name: str,
    minimum: float,
    maximum: float,
) -> float:
    if value is None or not value.strip():
        return default
    try:
        parsed = float(value)
    except ValueError as error:
        raise _configuration_error(f"{name} 必须是数字。") from error
    if not minimum <= parsed <= maximum:
        raise _configuration_error(f"{name} 超出允许范围。")
    return parsed


def _parse_int(
    value: str | None,
    *,
    default: int,
    name: str,
    minimum: int,
    maximum: int,
) -> int:
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise _configuration_error(f"{name} 必须是整数。") from error
    if not minimum <= parsed <= maximum:
        raise _configuration_error(f"{name} 超出允许范围。")
    return parsed


def _parse_bool(
    value: str | None,
    *,
    default: bool,
    name: str,
) -> bool:
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise _configuration_error(f"{name} 必须是布尔值。")
