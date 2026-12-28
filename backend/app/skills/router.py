"""Skill Router.

Given a case context (case_type, issue/category hints, request goal), the router
selects one or more matching Skills from the registry. The router is a thin
smarty-pants: it maps case classification to skill keys, then delegates to the
registry for resolution.

This deliberately does NOT define a new workflow. It only decides *which*
capability module answers a given legal task.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .base import BaseSkill
from .registry import SkillRegistry, get_default_registry
from .runtime.policy import SkillUnavailableError


@dataclass
class CaseContext:
    case_id: int
    case_type: str
    issue_titles: list[str] = field(default_factory=list)
    goal: str = ""


# Classification → ordered skill keys that apply to that case type.
# This is the *mapping* from legal practice methodology to capability modules.
CASE_TYPE_SKILL_MAP: dict[str, list[str]] = {
    "合同纠纷": [
        "legal_research/legal_support_planning@v1",
        "contract/breach_analysis@v1",
        "litigation/claim_analysis@v1",
    ],
    "劳动争议": [
        "legal_research/legal_support_planning@v1",
        "labor/employment_relationship@v1",
        "labor/termination_analysis@v1",
        "litigation/claim_analysis@v1",
    ],
    "合同纠纷_x": [],  # placeholder
}


def classify_case(case_type: str) -> str:
    normalized = (case_type or "").strip()
    if "合同" in normalized or "contract" in normalized.lower():
        return "合同纠纷"
    if "劳动" in normalized or "劳动仲裁" in normalized:
        return "劳动争议"
    return "一般诉讼"


class SkillRouter:
    """Resolves skills for a case context via the registry."""

    def __init__(self, registry: SkillRegistry | None = None) -> None:
        self.registry = registry or get_default_registry()

    def select(
        self,
        context: CaseContext,
        *,
        category: str | None = None,
        db=None,
    ) -> list[BaseSkill]:
        classification = classify_case(context.case_type)
        keys = CASE_TYPE_SKILL_MAP.get(classification, [])
        resolved: list[BaseSkill] = []
        for key in keys:
            if category is not None and not key.startswith(f"{category}/"):
                continue
            try:
                resolved.append(self.registry.resolve(key))
            except KeyError as exc:
                # Missing capability is a reviewable runtime condition.  Do
                # not silently reduce the methodology selected for a case.
                if db is not None:
                    try:
                        from .. import models

                        skill_name, version = key.split("@", 1)
                        db.add(
                            models.AIExecutionLog(
                                task_type="skill_router",
                                provider="skill-runtime",
                                model="skill-router",
                                latency_ms=0,
                                success=False,
                                error_code="not_registered",
                                skill_name=skill_name,
                                skill_version=version,
                                execution_mode="unavailable",
                                review_status="unavailable",
                            )
                        )
                        db.flush()
                    except Exception:
                        pass
                raise SkillUnavailableError(key) from exc
        return resolved

    def resolve(self, skill_key: str) -> BaseSkill:
        return self.registry.resolve(skill_key)

    def list_skills(self, category: str | None = None) -> list[dict]:
        return self.registry.list_skills(category)
