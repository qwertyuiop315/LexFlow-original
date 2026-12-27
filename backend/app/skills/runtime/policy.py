"""Execution policy for legal Skills.

The policy is deliberately separate from workflow code.  A workflow may call
the same Skill in a local review environment or in production, while the
runtime still makes the fallback and failure semantics explicit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

FallbackMode = Literal["none", "deterministic_review_only"]
FailureBehavior = Literal["fail_closed", "return_pending_review", "deterministic_assist"]


class SkillUnavailableError(RuntimeError):
    """Raised when a registered capability cannot be resolved or executed."""

    def __init__(self, skill_key: str, reason: str = "not_registered") -> None:
        self.skill_key = skill_key
        self.reason = reason
        super().__init__(f"Skill unavailable: {skill_key} ({reason})")


@dataclass(frozen=True)
class SkillExecutionPolicy:
    """Runtime safety contract declared by every Skill."""

    allow_fallback: bool = False
    fallback_mode: FallbackMode = "none"
    require_llm: bool = False
    failure_behavior: FailureBehavior = "fail_closed"

    def __post_init__(self) -> None:
        if self.fallback_mode not in {"none", "deterministic_review_only"}:
            raise ValueError(f"Unsupported fallback mode: {self.fallback_mode}")
        if self.failure_behavior not in {
            "fail_closed",
            "return_pending_review",
            "deterministic_assist",
        }:
            raise ValueError(f"Unsupported failure behavior: {self.failure_behavior}")
        if self.fallback_mode == "none" and self.allow_fallback:
            raise ValueError("allow_fallback requires an explicit fallback_mode")
        if self.require_llm and self.allow_fallback:
            raise ValueError("require_llm Skills cannot allow fallback")

    @classmethod
    def strict_llm(cls) -> SkillExecutionPolicy:
        return cls(
            require_llm=True,
            allow_fallback=False,
            fallback_mode="none",
            failure_behavior="fail_closed",
        )

    @classmethod
    def review_only(cls) -> SkillExecutionPolicy:
        return cls(
            require_llm=False,
            allow_fallback=True,
            fallback_mode="deterministic_review_only",
            failure_behavior="return_pending_review",
        )
