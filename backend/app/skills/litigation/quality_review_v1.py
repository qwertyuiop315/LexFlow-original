"""Quality review of a legal analysis draft.

This is a gate/checklist, not another opinion generator. It identifies missing
support, counterarguments and next actions before a report can be published.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata, SkillOutputError
from ..runtime.policy import SkillExecutionPolicy


@dataclass
class LegalAnalysisQualityContext:
    case_id: int
    draft: str
    facts: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    evidence_gaps: list[str] = field(default_factory=list)


@dataclass
class LegalAnalysisQualityResult:
    source_coverage: list[str]
    element_coverage: list[str]
    strongest_counterarguments: list[str]
    weak_points: list[str]
    next_actions: list[str]
    publish_ready: bool
    assessment: str
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class LegalAnalysisQualityReviewSkillV1(
    BaseSkill[LegalAnalysisQualityContext, LegalAnalysisQualityResult]
):
    metadata = SkillMetadata(
        name="legal_analysis_quality_review_skill_v1",
        category="litigation",
        version="v1",
        description="在意见书形成前审查法源覆盖、构成要件、反方观点、薄弱点和补强行动。",
        methodology_source="法律分析质量审查清单",
        prompt_version="legal-analysis-quality-review.v1",
        validator="legal_analysis_quality_review_v1",
        domain="litigation",
        input_schema="LegalAnalysisQualityContext",
        output_schema="LegalAnalysisQualityResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: LegalAnalysisQualityContext) -> None:
        if not context or context.case_id <= 0 or not context.draft.strip():
            raise SkillInputError("quality review requires a case_id and analysis draft")

    def run(
        self, context: LegalAnalysisQualityContext, *, provider=None
    ) -> LegalAnalysisQualityResult:
        missing_sources = [] if context.sources else ["未提供已确认法律依据"]
        missing_elements = (
            [] if context.issues and context.facts else ["争点与事实对应关系尚未完整确认"]
        )
        weak_points = list(context.evidence_gaps)
        if not weak_points:
            weak_points = ["请核验分析中的关键事实是否有可追溯证据"]
        result = LegalAnalysisQualityResult(
            source_coverage=["已提供法源" if context.sources else "法源覆盖待补充"],
            element_coverage=[
                "已提供争点与事实" if context.issues and context.facts else "要件覆盖待补充"
            ],
            strongest_counterarguments=["请从相对方角度复核事实、程序和责任要件"],
            weak_points=weak_points,
            next_actions=["律师复核法源与关键要件", "补充或核验证据缺口"],
            publish_ready=not missing_sources and not missing_elements and not weak_points,
            assessment="质量审查仅标记覆盖情况和风险，不替代律师审查或形成新的法律结论。",
            execution_metadata={
                "execution_mode": "deterministic",
                "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
                "review_status": "pending_review",
            },
        )
        return result

    def validate_output(self, result: LegalAnalysisQualityResult) -> None:
        if not result.assessment.strip() or not result.next_actions:
            raise SkillOutputError("quality review must include an assessment and next actions")
