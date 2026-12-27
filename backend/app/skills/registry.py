"""Immutable registry mapping skill keys to Skill instances.

This mirrors the existing ``legal_reasoning/registry.py`` pattern but for the
general Skill Architecture. Keys are ``category/name@version``-style identifiers
which the SkillRouter uses to resolve a concrete capability.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .base import BaseSkill, SkillMetadata


@dataclass(frozen=True)
class SkillRegistration:
    skill_key: str
    metadata: SkillMetadata


class SkillRegistry:
    """Immutable mapping from skill key to a Skill factory (or instance)."""

    def __init__(self, skills: Mapping[str, BaseSkill]) -> None:
        for skill_key, skill in skills.items():
            if not isinstance(skill, BaseSkill):
                raise TypeError(f"Skill {skill_key} must be a BaseSkill")
            if skill_key.split("/")[0] != skill.metadata.category:
                raise ValueError(
                    f"Skill key category mismatch: {skill_key} vs {skill.metadata.category}"
                )
            if skill_key.split("@")[-1] != skill.metadata.version:
                raise ValueError(
                    f"Skill key version mismatch: {skill_key} vs {skill.metadata.version}"
                )
        self._skills: Mapping[str, BaseSkill] = MappingProxyType(dict(skills))

    @property
    def skills(self) -> Mapping[str, BaseSkill]:
        return self._skills

    def resolve(self, skill_key: str) -> BaseSkill:
        if skill_key not in self._skills:
            raise KeyError(f"Skill not registered: {skill_key}")
        return self._skills[skill_key]

    def list_skills(self, category: str | None = None) -> list[dict]:
        return [
            skill.describe()
            for key, skill in self._skills.items()
            if category is None or skill.metadata.category == category
        ]

    def __len__(self) -> int:
        return len(self._skills)


# Build the default registry lazily to avoid circular imports.
_default_registry: SkillRegistry | None = None


def get_default_registry() -> SkillRegistry:
    global _default_registry
    if _default_registry is None:
        from ._build import build_default_registry

        _default_registry = build_default_registry()
    return _default_registry
