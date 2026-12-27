"""Execution boundary enforcing Skill policies."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from ..base import BaseSkill, SkillExecutionResult
from .audit import record_skill_audit
from .policy import SkillUnavailableError


@dataclass(frozen=True)
class SkillExecutionContext:
    """Optional request metadata kept outside the Skill input schema."""

    case_id: int | None = None
    db: Any = None
    execution_id: str | None = None


class SkillRuntime:
    """One policy-aware entry point for invoking a Skill."""

    def execute(
        self,
        skill: BaseSkill,
        context: Any,
        *,
        provider: Any = None,
        runtime_context: SkillExecutionContext | None = None,
        enforce_policy: bool | None = None,
    ) -> SkillExecutionResult:
        policy = skill.metadata.execution_policy
        result = skill.execute(context, provider=provider)

        # Production Render configuration sets ALLOW_LOCAL_AI_FALLBACK=false.
        # Tests and offline review can still inspect a deterministic draft, but
        # it is marked pending review and can never be mistaken for an LLM run.
        if enforce_policy is None:
            enforce_policy = os.getenv("ALLOW_LOCAL_AI_FALLBACK", "true").strip().lower() in {
                "0",
                "false",
                "no",
                "off",
            }

        if result.success and enforce_policy:
            # SkillExecutionResult's uniform contract keeps execution metadata
            # on the invocation. Reading a legacy top-level field only failed
            # in production, where policy enforcement is enabled.
            mode = result.invocation.execution_mode
            if policy.require_llm and mode != "llm":
                result = self._failure(result, "llm_required")
            elif mode in {"fallback", "deterministic"} and not policy.allow_fallback:
                result = self._failure(result, "fallback_forbidden")
            elif mode == "fallback" and policy.fallback_mode == "none":
                result = self._failure(result, "fallback_mode_none")

        if runtime_context is not None:
            record_skill_audit(
                runtime_context.db,
                skill=skill,
                invocation=result.invocation,
                success=result.success,
            )
        return result

    @staticmethod
    def _failure(result: SkillExecutionResult, error_code: str) -> SkillExecutionResult:
        result.success = False
        result.output = None
        result.invocation.status = "failed"
        result.invocation.error_code = error_code
        result.invocation.review_status = "blocked"
        return result

    def resolve_and_execute(
        self, registry: Any, skill_key: str, context: Any, **kwargs: Any
    ) -> SkillExecutionResult:
        try:
            skill = registry.resolve(skill_key)
        except KeyError as exc:
            raise SkillUnavailableError(skill_key) from exc
        return self.execute(skill, context, **kwargs)
