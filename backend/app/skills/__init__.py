"""LexFlow Skill Architecture.

Skills are discrete, auditable legal-methodology capabilities that can be
invoked as part of a workflow. A Skill composes:

- an input schema (validated context)
- an output schema (structured result)
- a prompt template (versioned methodology)
- a validator (structural checks)
- a metadata block (category, version, description)

Workflows call the ``SkillRouter``; the router selects the matching Skill via
the ``SkillRegistry``; the Skill invokes the LLM Gateway; the result passes the
Validator before being returned. Skills are capability modules, not new page
flows.
"""

from .base import BaseSkill, SkillExecutionResult, SkillInputError, SkillMetadata, SkillOutputError
from .registry import SkillRegistry, SkillRegistration, get_default_registry
from .router import SkillRouter

__all__ = [
    "BaseSkill",
    "SkillExecutionResult",
    "SkillInputError",
    "SkillMetadata",
    "SkillOutputError",
    "SkillRegistry",
    "SkillRegistration",
    "SkillRouter",
    "get_default_registry",
]
