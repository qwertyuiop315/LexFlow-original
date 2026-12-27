"""Prompt-free Skill audit persistence."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def record_skill_audit(db: Any, *, skill: Any, invocation: Any, success: bool) -> None:
    """Flush one Skill-level audit row into the caller's transaction.

    The LLM Gateway already records transport attempts.  This additional row
    records the Skill contract and its final review state, including
    deterministic review-only executions and unavailable capabilities.
    """

    if db is None:
        return
    try:
        from ... import models

        metadata = getattr(skill, "metadata", None)
        with db.begin_nested():
            db.add(
                models.AIExecutionLog(
                    task_type=f"skill:{getattr(metadata, 'name', invocation.skill_name)}",
                    provider=getattr(invocation, "provider", None) or "skill-runtime",
                    model=getattr(invocation, "model", None) or "skill-runtime",
                    latency_ms=getattr(invocation, "latency_ms", 0) or 0,
                    success=success,
                    prompt_version=getattr(invocation, "prompt_version", None),
                    error_code=getattr(invocation, "error_code", None),
                    skill_name=getattr(invocation, "skill_name", None),
                    skill_version=getattr(invocation, "skill_version", None),
                    execution_mode=getattr(invocation, "execution_mode", "deterministic"),
                    input_digest=getattr(invocation, "input_digest", None),
                    output_digest=getattr(invocation, "output_digest", None),
                    review_status=getattr(invocation, "review_status", "pending_review"),
                )
            )
            db.flush()
    except Exception:  # audit must not turn a valid business result into a different result
        logger.exception("Unable to persist Skill execution audit")
