"""Stable public contracts for the Legal Reasoning Engine."""

from .frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1
from .providers.base import (
    PROVIDER_INTERFACE_VERSION,
    ReasoningProvider,
    ReasoningProviderRequest,
    ReasoningProviderResponse,
)
from .registry import DEFAULT_FRAMEWORK_REGISTRY, FrameworkRegistry, LegalFrameworkAdapter
from .schemas import (
    REASONING_DTO_VERSION,
    ReasoningAdoptionResultDTO,
    ReasoningWorkspaceDTO,
)
from .validator import assert_valid_contract_reasoning, validate_contract_reasoning

__all__ = [
    "CONTRACT_BREACH_FRAMEWORK_V1",
    "DEFAULT_FRAMEWORK_REGISTRY",
    "FrameworkRegistry",
    "LegalFrameworkAdapter",
    "PROVIDER_INTERFACE_VERSION",
    "REASONING_DTO_VERSION",
    "ReasoningAdoptionResultDTO",
    "ReasoningProvider",
    "ReasoningProviderRequest",
    "ReasoningProviderResponse",
    "ReasoningWorkspaceDTO",
    "assert_valid_contract_reasoning",
    "validate_contract_reasoning",
]
