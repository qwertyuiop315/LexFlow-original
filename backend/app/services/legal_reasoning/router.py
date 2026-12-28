from __future__ import annotations

from .errors import (
    FRAMEWORK_NOT_AVAILABLE,
    UNSUPPORTED_CASE_CLASSIFICATION,
    LegalReasoningRuntimeError,
)
from .providers.base import ReasoningProvider
from .registry import DEFAULT_FRAMEWORK_REGISTRY, FrameworkRegistry

CONTRACT_CLASSIFICATION = "contract"


def classify_case_type(case_type: str) -> str:
    normalized = (case_type or "").strip().lower()
    if "合同" in normalized or "contract" in normalized:
        return CONTRACT_CLASSIFICATION
    raise LegalReasoningRuntimeError(
        UNSUPPORTED_CASE_CLASSIFICATION,
        "Contract Agent V1 only supports contract dispute cases.",
        details={"case_type": case_type},
    )


def get_framework(
    classification: str,
    *,
    provider: ReasoningProvider | None = None,
    registry: FrameworkRegistry = DEFAULT_FRAMEWORK_REGISTRY,
):
    try:
        return registry.resolve(classification, provider=provider)
    except KeyError:
        raise LegalReasoningRuntimeError(
            FRAMEWORK_NOT_AVAILABLE,
            "No server-owned reasoning framework is registered for this classification.",
            details={"classification": classification},
        ) from None
