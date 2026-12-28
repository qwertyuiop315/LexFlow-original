from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ElementFrameworkDefinition:
    key: str
    element_type: str
    name: str
    legal_question: str
    burden_party: str | None = None


@dataclass(frozen=True)
class ClaimFrameworkDefinition:
    code: str
    label: str
    elements: tuple[ElementFrameworkDefinition, ...]

    @property
    def required_element_keys(self) -> frozenset[str]:
        return frozenset(element.key for element in self.elements)


@dataclass(frozen=True)
class LegalFrameworkDefinition:
    code: str
    methodology_version: str
    classification_code: str
    element_template_version: str
    claim_definitions: Mapping[str, ClaimFrameworkDefinition]
    supported_defenses: frozenset[str]

    @property
    def supported_claim_types(self) -> frozenset[str]:
        return frozenset(self.claim_definitions)
