"""Assemble the default Skill registry from registered skill modules.

Adding a new Skill:
1. Implement a BaseSkill subclass with metadata.
2. Import it here.
3. Register it with a key of the form ``category/name@version``.
"""

from __future__ import annotations

from .base import BaseSkill
from .contract.breach_analysis_v1 import ContractBreachAnalysisSkillV1
from .litigation.case_comparison_v1 import CaseComparisonSkillV1
from .litigation.claim_analysis_v1 import ClaimAnalysisSkillV1
from .labor.employment_relationship_v1 import EmploymentRelationshipSkillV1
from .labor.termination_analysis_v1 import LaborTerminationSkillV1
from .legal_research.legal_support_planning_v1 import LegalSupportPlanningSkillV1
from .litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1
from .litigation.quality_review_v1 import LegalAnalysisQualityReviewSkillV1
from .legal_research.norm_validation_v1 import NormValidationSkillV1
from .registry import SkillRegistry

# Skill key → Skill instance
_DEFAULT_SKILLS: dict[str, BaseSkill] = {
    "litigation/claim_analysis@v1": ClaimAnalysisSkillV1(),
    "litigation/evidence_analysis@v1": EvidenceAnalysisSkillV1(),
    "litigation/case_comparison@v1": CaseComparisonSkillV1(),
    "legal_research/legal_support_planning@v1": LegalSupportPlanningSkillV1(),
    "legal_research/norm_validation@v1": NormValidationSkillV1(),
    "litigation/legal_analysis_quality_review@v1": LegalAnalysisQualityReviewSkillV1(),
    "contract/breach_analysis@v1": ContractBreachAnalysisSkillV1(),
    "labor/employment_relationship@v1": EmploymentRelationshipSkillV1(),
    "labor/termination_analysis@v1": LaborTerminationSkillV1(),
}


def build_default_registry() -> SkillRegistry:
    return SkillRegistry(_DEFAULT_SKILLS)
