"""Compatibility facade for the unified LLM Gateway.

Existing workflow modules keep this stable import path; transport, Provider
selection, schema validation, audit logging and fallback labeling all live in
``app.services.llm``.
"""

from __future__ import annotations

from ..services.llm.config import ProviderConfig, get_runtime_provider
from ..services.llm.gateway import LLMGatewayError, generate_structured

StructuredOutputError = LLMGatewayError


def provider_config() -> ProviderConfig:
    return get_runtime_provider()


def local_fallback_allowed() -> bool:
    from ..services.llm.gateway import _fallback_allowed

    return _fallback_allowed()


__all__ = [
    "ProviderConfig",
    "StructuredOutputError",
    "generate_structured",
    "local_fallback_allowed",
    "provider_config",
]
