from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ...llm.config import ProviderConfig, get_active_provider, get_runtime_provider
from ..errors import PROVIDER_CONFIGURATION_ERROR, LegalReasoningRuntimeError
from .base import ReasoningProvider
from .claude_reasoning import ClaudeReasoningProvider
from .fake_reasoning import FakeReasoningProvider
from .glm_reasoning import GLMReasoningProvider
from .openai_compatible_reasoning import DeepSeekReasoningProvider, KimiReasoningProvider
from .openai_reasoning import OpenAIReasoningProvider
from .transport import ReasoningHttpTransport, ReasoningTransportConfig


@dataclass(frozen=True)
class ExternalReasoningSettings:
    provider: str
    api_key: str = field(repr=False)
    model: str
    endpoint: str
    timeout_seconds: float
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"


def create_reasoning_provider(*, environment: Mapping[str, str] | None = None) -> ReasoningProvider:
    values = environment if environment is not None else os.environ
    provider = values.get("LEGAL_REASONING_PROVIDER", "").strip().lower()
    runtime_config: ProviderConfig | None = None
    if not provider:
        # An explicitly injected empty environment keeps the deterministic
        # provider contract used by isolated tests. Runtime calls share the
        # unified LLM selection.
        if environment is not None:
            provider = "fake"
        else:
            runtime_config = get_runtime_provider()
            provider = runtime_config.name
    if provider == "fake":
        return FakeReasoningProvider()
    settings = _settings(provider, values, active=runtime_config)
    transport = ReasoningHttpTransport(
        ReasoningTransportConfig(
            url=settings.endpoint,
            api_key=settings.api_key,
            provider_name=provider,
            timeout_seconds=settings.timeout_seconds,
            auth_header=settings.auth_header,
            auth_scheme=settings.auth_scheme,
            model_name=settings.model,
        )
    )
    if provider == "openai":
        return OpenAIReasoningProvider(transport, model_name=settings.model)
    if provider == "claude":
        return ClaudeReasoningProvider(transport, model_name=settings.model)
    if provider == "glm":
        return GLMReasoningProvider(transport, model_name=settings.model)
    if provider == "deepseek":
        return DeepSeekReasoningProvider(transport, model_name=settings.model)
    if provider == "kimi":
        return KimiReasoningProvider(transport, model_name=settings.model)
    raise AssertionError("unreachable")


def _settings(
    provider: str, environment: Mapping[str, str], *, active: ProviderConfig | None = None
) -> ExternalReasoningSettings:
    timeout = _timeout(environment.get("LEGAL_REASONING_TIMEOUT_SECONDS", "30"))
    if provider in {"openai", "claude", "glm", "deepseek", "kimi"}:
        unified = active or get_active_provider(
            environment={**environment, "LLM_PROVIDER": provider}
        )
        return _validated_settings(
            provider,
            unified.api_key,
            {
                "openai": "OPENAI_API_KEY",
                "claude": "ANTHROPIC_API_KEY",
                "glm": "ZHIPU_API_KEY",
                "deepseek": "DEEPSEEK_API_KEY",
                "kimi": "MOONSHOT_API_KEY",
            }[provider],
            unified.model,
            "LLM_MODEL",
            unified.base_url,
            timeout,
            auth_header="x-api-key" if provider == "claude" else "Authorization",
            auth_scheme="" if provider == "claude" else "Bearer",
        )
    if provider == "__legacy_openai":
        key_name, model_name = "OPENAI_API_KEY", "OPENAI_MODEL"
        api_key = environment.get(key_name, "").strip()
        model = environment.get(model_name, "gpt-4o-mini").strip()
        base_url = environment.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
        return _validated_settings(
            provider, api_key, key_name, model, model_name, base_url, timeout
        )
    if provider == "glm":
        key_name, model_name = "ZHIPU_API_KEY", "ZHIPU_MODEL"
        api_key = environment.get(key_name, "").strip()
        model = environment.get(model_name, "glm-4-flash-250414").strip()
        base_url = environment.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4").strip()
        return _validated_settings(
            provider, api_key, key_name, model, model_name, base_url, timeout
        )
    if provider == "claude":
        key_name, model_name = "ANTHROPIC_API_KEY", "CLAUDE_MODEL"
        api_key = environment.get(key_name, "").strip()
        model = environment.get(model_name, "claude-sonnet-4-20250514").strip()
        base_url = environment.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1").strip()
        return _validated_settings(
            provider,
            api_key,
            key_name,
            model,
            model_name,
            base_url,
            timeout,
            auth_header="x-api-key",
            auth_scheme="",
        )
    raise _configuration_error(
        "Unsupported legal reasoning provider.", {"provider": provider or None}
    )


def _validated_settings(
    provider: str,
    api_key: str,
    key_name: str,
    model: str,
    model_name: str,
    base_url: str,
    timeout: float,
    *,
    auth_header: str = "Authorization",
    auth_scheme: str = "Bearer",
) -> ExternalReasoningSettings:
    missing = [
        name
        for name, value in ((key_name, api_key), (model_name, model), ("base_url", base_url))
        if not value
    ]
    if missing:
        raise _configuration_error(
            "Legal reasoning provider configuration is incomplete.", {"missing_fields": missing}
        )
    parsed = urlsplit(base_url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise _configuration_error("Legal reasoning provider base URL must be HTTPS.")
    path = "/messages" if provider == "claude" else "/chat/completions"
    return ExternalReasoningSettings(
        provider=provider,
        api_key=api_key,
        model=model,
        endpoint=f"{base_url.rstrip('/')}{path}",
        timeout_seconds=timeout,
        auth_header=auth_header,
        auth_scheme=auth_scheme,
    )


def _timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as error:
        raise _configuration_error("LEGAL_REASONING_TIMEOUT_SECONDS must be a number.") from error
    if not 0.1 <= timeout <= 120:
        raise _configuration_error("LEGAL_REASONING_TIMEOUT_SECONDS is outside the allowed range.")
    return timeout


def _configuration_error(message: str, details: dict | None = None) -> LegalReasoningRuntimeError:
    return LegalReasoningRuntimeError(PROVIDER_CONFIGURATION_ERROR, message, details=details)
