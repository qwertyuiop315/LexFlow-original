"""Common Skill abstraction for LexFlow.

A Skill is a versioned legal-methodology capability that transforms validated
context into a structured, auditable result. Skills do not define workflows;
they are invoked by the SkillRouter as part of a larger workflow.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from .runtime.policy import SkillExecutionPolicy

InputContext = TypeVar("InputContext")
OutputResult = TypeVar("OutputResult")


class SkillInputError(RuntimeError):
    """Raised when the input context fails validation."""


class SkillOutputError(RuntimeError):
    """Raised when the LLM/processor result fails validation."""


@dataclass(frozen=True)
class SkillMetadata:
    """Immutable metadata describing a Skill capability.

    Fields align with the extensibility goal (contract / labor / construction /
    criminal) and the audit requirement:
    - ``domain``: practice domain (litigation, contract, labor, construction, criminal)
    - ``input`` / ``output``: schema descriptors (for introspection and validation)
    - ``risk_level``: inherent risk of acting on this Skill's output
    """

    name: str
    category: str
    version: str
    description: str
    methodology_source: str = ""
    prompt_version: str = "v1"
    validator: str = "structural"
    # extended fields
    domain: str = "litigation"
    input_schema: str = "unknown"
    output_schema: str = "unknown"
    risk_level: str = "medium"  # low | medium | high
    execution_policy: SkillExecutionPolicy = field(default_factory=SkillExecutionPolicy.review_only)


@dataclass
class SkillInvocation:
    """Audit record of a single Skill execution."""

    skill_name: str
    skill_version: str
    category: str
    prompt_version: str
    input_digest: str = ""
    output_digest: str = ""
    status: str = "success"  # success | failed
    error_code: str | None = None
    execution_mode: str = "deterministic"
    review_status: str = "pending_review"
    provider: str | None = None
    model: str | None = None
    latency_ms: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SkillExecutionResult[OutputResult]:
    """Uniform contract returned by ``BaseSkill.execute()``.

    Always returned, whether the skill succeeded or failed, so callers can rely
    on a single shape instead of ``(None, invocation)`` ambiguity. When
    ``success`` is False, ``output`` is None and ``invocation.error_code`` is set.
    """

    success: bool
    invocation: SkillInvocation
    output: OutputResult | None = None

    @classmethod
    def success_result(
        cls,
        invocation: SkillInvocation,
        output: OutputResult,
    ) -> SkillExecutionResult[OutputResult]:
        return cls(success=True, invocation=invocation, output=output)

    @classmethod
    def failure_result(
        cls,
        invocation: SkillInvocation,
        error_code: str,
    ) -> SkillExecutionResult[OutputResult]:
        invocation.status = "failed"
        invocation.error_code = error_code
        return cls(success=False, invocation=invocation, output=None)


class BaseSkill[InputContext, OutputResult](ABC):
    """Base class for all LexFlow Skills.

    Concrete skills must implement ``validate_input`` and ``run``. ``run``
    returns a structured result that should pass ``validate_output`` before the
    caller commits it.
    """

    metadata: SkillMetadata

    @abstractmethod
    def validate_input(self, context: InputContext) -> None:
        """Raise SkillInputError if context is invalid."""

    @abstractmethod
    def run(self, context: InputContext, *, provider=None) -> OutputResult:
        """Execute the skill and return a structured result."""

    def validate_output(self, result: OutputResult) -> None:  # noqa: B027 - 可选步骤，默认不检查
        """Optional: raise SkillOutputError if result is invalid."""

    def execute(
        self,
        context: InputContext,
        *,
        provider=None,
    ) -> SkillExecutionResult[OutputResult]:
        """Run validation, execute, validate output; return a uniform result.

        This never raises on Skill runtime errors; instead it returns a
        ``SkillExecutionResult`` with ``success=False`` and a non-null
        ``invocation.error_code``. Callers must check ``success``.
        """
        invocation = SkillInvocation(
            skill_name=self.metadata.name,
            skill_version=self.metadata.version,
            category=self.metadata.category,
            prompt_version=self.metadata.prompt_version,
        )
        started = time.monotonic()
        try:
            self.validate_input(context)
            result = self.run(context, provider=provider)
            self.validate_output(result)
        except (SkillInputError, SkillOutputError) as exc:
            invocation.latency_ms = int((time.monotonic() - started) * 1000)
            invocation.review_status = "blocked"
            invocation.input_digest = _digest(context)
            return SkillExecutionResult.failure_result(invocation, type(exc).__name__)
        except Exception as exc:  # noqa: BLE001 — surface structured errors
            invocation.latency_ms = int((time.monotonic() - started) * 1000)
            invocation.review_status = "blocked"
            invocation.input_digest = _digest(context)
            return SkillExecutionResult.failure_result(invocation, type(exc).__name__)
        invocation.latency_ms = int((time.monotonic() - started) * 1000)
        execution_metadata = getattr(result, "execution_metadata", None)
        if isinstance(execution_metadata, dict):
            invocation.execution_mode = str(
                execution_metadata.get("execution_mode") or invocation.execution_mode
            )
            invocation.provider = execution_metadata.get("provider")
            invocation.model = execution_metadata.get("model")
            invocation.input_digest = str(execution_metadata.get("input_digest") or "")
            invocation.output_digest = str(execution_metadata.get("output_digest") or "")
            invocation.review_status = str(
                execution_metadata.get("review_status") or "pending_review"
            )
        elif isinstance(result, dict) and isinstance(result.get("_llm"), dict):
            metadata = result["_llm"]
            invocation.execution_mode = str(
                metadata.get("execution_mode") or invocation.execution_mode
            )
            invocation.provider = metadata.get("provider")
            invocation.model = metadata.get("model")
        else:
            invocation.execution_mode = "deterministic"
        invocation.input_digest = invocation.input_digest or _digest(context)
        invocation.output_digest = invocation.output_digest or _digest(result)
        if (
            _production_policy_enforced()
            and self.metadata.execution_policy.require_llm
            and invocation.execution_mode != "llm"
        ):
            invocation.status = "failed"
            invocation.error_code = "llm_required"
            invocation.review_status = "blocked"
            return SkillExecutionResult.failure_result(invocation, "llm_required")
        if (
            _production_policy_enforced()
            and not self.metadata.execution_policy.allow_fallback
            and invocation.execution_mode in {"fallback", "deterministic"}
        ):
            invocation.status = "failed"
            invocation.error_code = "fallback_forbidden"
            invocation.review_status = "blocked"
            return SkillExecutionResult.failure_result(invocation, "fallback_forbidden")
        return SkillExecutionResult.success_result(invocation, result)

    def describe(self) -> dict[str, Any]:
        """Public metadata for the audit layer."""
        return {
            "skill": self.metadata.name,
            "version": self.metadata.version.replace("v", "", 1)
            if self.metadata.version.startswith("v")
            else self.metadata.version,
            "category": self.metadata.category,
            "description": self.metadata.description,
            "methodology_source": self.metadata.methodology_source,
            "prompt_version": self.metadata.prompt_version,
            "domain": self.metadata.domain,
            "input_schema": self.metadata.input_schema,
            "output_schema": self.metadata.output_schema,
            "risk_level": self.metadata.risk_level,
            "execution_policy": {
                "allow_fallback": self.metadata.execution_policy.allow_fallback,
                "fallback_mode": self.metadata.execution_policy.fallback_mode,
                "require_llm": self.metadata.execution_policy.require_llm,
                "failure_behavior": self.metadata.execution_policy.failure_behavior,
            },
        }


def _digest(value: Any) -> str:
    """Stable prompt-free digest for Skill audit records."""

    try:
        encoded = json.dumps(
            value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
        )
    except TypeError:
        encoded = repr(value)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _production_policy_enforced() -> bool:
    """Honor the deployment switch without changing offline unit-test behavior."""

    return os.getenv("ALLOW_LOCAL_AI_FALLBACK", "true").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }
