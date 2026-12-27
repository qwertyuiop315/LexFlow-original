"""Shared runtime controls for auditable legal Skills."""

__all__ = [
    "FailureBehavior",
    "FallbackMode",
    "SkillExecutionPolicy",
    "SkillUnavailableError",
    "SkillExecutionContext",
    "SkillRuntime",
    "record_skill_audit",
]


def __getattr__(name: str):
    """Load runtime helpers lazily to avoid the base/policy import cycle."""

    if name in {"FailureBehavior", "FallbackMode", "SkillExecutionPolicy", "SkillUnavailableError"}:
        from .policy import (
            FailureBehavior,
            FallbackMode,
            SkillExecutionPolicy,
            SkillUnavailableError,
        )

        return {
            "FailureBehavior": FailureBehavior,
            "FallbackMode": FallbackMode,
            "SkillExecutionPolicy": SkillExecutionPolicy,
            "SkillUnavailableError": SkillUnavailableError,
        }[name]
    if name in {"SkillExecutionContext", "SkillRuntime"}:
        from .runtime import SkillExecutionContext, SkillRuntime

        return {"SkillExecutionContext": SkillExecutionContext, "SkillRuntime": SkillRuntime}[name]
    if name == "record_skill_audit":
        from .audit import record_skill_audit

        return record_skill_audit
    raise AttributeError(name)
