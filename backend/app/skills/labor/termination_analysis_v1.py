"""Labor termination review Skill.

It produces a checklist of risk and missing material.  It does not decide
whether a termination is lawful.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata, SkillOutputError
from ..runtime.policy import SkillExecutionPolicy

TERMINATION_CHECKS = (
    ("解除事由", ("解除", "辞退", "严重违纪", "不能胜任")),
    ("制度依据", ("制度", "规章", "员工手册")),
    ("事实依据", ("考核", "违纪", "证据", "事实")),
    ("通知程序", ("通知", "送达", "书面")),
    ("工会程序", ("工会", "意见")),
    ("救济后果", ("赔偿", "补偿", "恢复", "仲裁", "诉讼")),
)


@dataclass
class LaborTerminationContext:
    case_id: int
    facts: list[str]
    issues: list[str]


@dataclass
class TerminationRisk:
    check: str
    status: str
    supporting_facts: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    required_materials: list[str] = field(default_factory=list)


@dataclass
class LaborTerminationResult:
    checks: list[TerminationRisk]
    risks: list[str]
    pending_questions: list[str]
    assessment: str
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class LaborTerminationSkillV1(BaseSkill[LaborTerminationContext, LaborTerminationResult]):
    metadata = SkillMetadata(
        name="labor_termination_analysis_skill_v1",
        category="labor",
        version="v1",
        description="按解除事由、制度、事实、通知、工会和救济后果整理解除审查风险。",
        methodology_source="劳动解除程序与风险审查方法",
        prompt_version="labor-termination-review.v1",
        validator="labor_termination_review_v1",
        domain="labor",
        input_schema="LaborTerminationContext",
        output_schema="LaborTerminationResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: LaborTerminationContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("labor termination requires a valid case_id")
        if not context.facts:
            raise SkillInputError("labor termination requires facts")

    def run(self, context: LaborTerminationContext, *, provider=None) -> LaborTerminationResult:
        result = _deterministic_result(context)
        result.execution_metadata = {
            "execution_mode": "deterministic",
            "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
            "review_status": "pending_review",
        }
        return result

    def validate_output(self, result: LaborTerminationResult) -> None:
        if len(result.checks) != len(TERMINATION_CHECKS) or not result.assessment.strip():
            raise SkillOutputError("termination review must cover all checks")


def _deterministic_result(context: LaborTerminationContext) -> LaborTerminationResult:
    checks: list[TerminationRisk] = []
    risks: list[str] = []
    pending: list[str] = []
    for name, keywords in TERMINATION_CHECKS:
        matched = [fact for fact in context.facts if any(keyword in fact for keyword in keywords)]
        if matched:
            checks.append(
                TerminationRisk(
                    check=name,
                    status="partially_supported",
                    supporting_facts=matched,
                    risks=[f"{name}仍需核验完整性及取得方式"],
                )
            )
            risks.append(f"{name}存在待核验风险")
        else:
            material = f"补充{name}相关材料"
            checks.append(
                TerminationRisk(
                    check=name,
                    status="missing",
                    risks=[f"缺少{name}依据"],
                    required_materials=[material],
                )
            )
            risks.append(f"缺少{name}依据")
            pending.append(material)
    return LaborTerminationResult(
        checks=checks,
        risks=list(dict.fromkeys(risks)),
        pending_questions=list(dict.fromkeys(pending)),
        assessment="已完成解除审查清单整理；结果仅提示风险与缺口，不直接判断解除是否合法。",
    )
