from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Mapping, Optional, Protocol, runtime_checkable

from .frameworks.contract_breach_v1 import ContractBreachFrameworkV1
from .frameworks.base import LegalFrameworkDefinition
from .providers.base import ReasoningProvider, ReasoningProviderResponse
from .schemas import ContractReasoningCandidate, ReasoningInputContext


@runtime_checkable
class LegalFrameworkAdapter(Protocol):
    definition: LegalFrameworkDefinition
    provider: ReasoningProvider
    last_response: Optional[ReasoningProviderResponse]

    def analyze(self, context: ReasoningInputContext) -> ContractReasoningCandidate:
        ...


FrameworkFactory = Callable[[Optional[ReasoningProvider]], LegalFrameworkAdapter]


@dataclass(frozen=True)
class FrameworkRegistration:
    classification: str
    framework_code: str
    methodology_version: str
    factory: FrameworkFactory


class FrameworkRegistry:
    """Immutable server-owned mapping from classification to framework adapter."""

    def __init__(self, registrations: tuple[FrameworkRegistration, ...]) -> None:
        by_classification: dict[str, FrameworkRegistration] = {}
        for registration in registrations:
            if registration.classification in by_classification:
                raise ValueError(f"Duplicate framework classification: {registration.classification}")
            adapter = registration.factory(None)
            if adapter.definition.code != registration.framework_code:
                raise ValueError("Framework registration code does not match its adapter definition")
            if adapter.definition.methodology_version != registration.methodology_version:
                raise ValueError("Framework registration methodology does not match its adapter definition")
            by_classification[registration.classification] = registration
        self._registrations: Mapping[str, FrameworkRegistration] = MappingProxyType(by_classification)

    def resolve(
        self,
        classification: str,
        *,
        provider: Optional[ReasoningProvider] = None,
    ) -> LegalFrameworkAdapter:
        registration = self._registrations.get(classification)
        if registration is None:
            raise KeyError(classification)
        return registration.factory(provider)

    def describe(self) -> tuple[dict[str, str], ...]:
        return tuple(
            {
                "classification": registration.classification,
                "framework_code": registration.framework_code,
                "methodology_version": registration.methodology_version,
            }
            for _, registration in sorted(self._registrations.items())
        )


def _contract_factory(provider: Optional[ReasoningProvider]) -> ContractBreachFrameworkV1:
    return ContractBreachFrameworkV1(provider=provider)


DEFAULT_FRAMEWORK_REGISTRY = FrameworkRegistry(
    (
        FrameworkRegistration(
            classification="contract",
            framework_code="contract.breach_liability.v1",
            methodology_version="contract-breach-v1",
            factory=_contract_factory,
        ),
    )
)
