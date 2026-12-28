"""Employment relationship review Skill.

This Skill organizes the factors a lawyer must verify.  It intentionally
returns a review assessment rather than a definitive legal conclusion.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata, SkillOutputError
from ..runtime.policy import SkillExecutionPolicy

EMPLOYMENT_FACTORS = (
    ("主体", ("公司", "单位", "个人", "雇主", "员工")),
    ("管理控制", ("管理", "安排", "指派", "考核", "规章")),
    ("工作内容", ("工作", "岗位", "职责", "提供劳动")),
    ("报酬支付", ("工资", "薪资", "报酬", "转账")),
    ("工作时间", ("考勤", "工时", "排班", "上班")),
    ("社会保险", ("社保", "保险", "公积金")),
    ("从属性", ("从属", "持续", "接受管理", "劳动关系")),
)


@dataclass
class EmploymentRelationshipContext:
    case_id: int
    facts: list[str]
    issues: list[str]


@dataclass
class EmploymentFactor:
    name: str
    status: str
    supporting_facts: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class EmploymentRelationshipResult:
    factors: list[EmploymentFactor]
    missing: list[str]
    assessment: str
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class EmploymentRelationshipSkillV1(
    BaseSkill[EmploymentRelationshipContext, EmploymentRelationshipResult]
):
    metadata = SkillMetadata(
        name="employment_relationship_skill_v1",
        category="labor",
        version="v1",
        description="按主体、管理、工作、报酬、时间、社保和从属性整理劳动关系审查因素。",
        methodology_source="劳动关系认定因素审查方法",
        prompt_version="employment-relationship.v1",
        validator="labor_factor_review_v1",
        domain="labor",
        input_schema="EmploymentRelationshipContext",
        output_schema="EmploymentRelationshipResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: EmploymentRelationshipContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("employment_relationship requires a valid case_id")
        if not context.facts:
            raise SkillInputError("employment_relationship requires facts")

    def run(
        self, context: EmploymentRelationshipContext, *, provider=None
    ) -> EmploymentRelationshipResult:
        if provider is not None and hasattr(provider, "generate"):
            content, meta = provider.generate(
                messages=self._messages(context),
                task_type="employment_relationship",
                json_schema=_schema(),
                prompt_version=self.metadata.prompt_version,
                skill_name=self.metadata.name,
            )
            result = self._from_payload(json.loads(content), context)
            result.execution_metadata = {
                **meta,
                "execution_mode": "llm",
                "review_status": "pending_review",
            }
            return result
        result = _deterministic_result(context)
        result.execution_metadata = {
            "execution_mode": "deterministic",
            "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
            "review_status": "pending_review",
        }
        return result

    def validate_output(self, result: EmploymentRelationshipResult) -> None:
        if not result.factors or not result.assessment.strip():
            raise SkillOutputError("employment relationship review is incomplete")
        known = {fact for factor in result.factors for fact in factor.supporting_facts}
        if any(fact not in known for factor in result.factors for fact in factor.supporting_facts):
            raise SkillOutputError("factor references are invalid")

    @staticmethod
    def _messages(context: EmploymentRelationshipContext) -> list[dict[str, str]]:
        return [
            {
                "role": "system",
                "content": "按劳动关系审查因素输出结构化复核表。只引用输入事实，不下确定法律结论；结论必须保留待律师核验事项。",
            },
            {
                "role": "user",
                "content": f"事实：{json.dumps(context.facts, ensure_ascii=False)}\n争点：{json.dumps(context.issues, ensure_ascii=False)}",
            },
        ]

    @staticmethod
    def _from_payload(
        payload: dict[str, Any], context: EmploymentRelationshipContext
    ) -> EmploymentRelationshipResult:
        factors = [
            EmploymentFactor(
                name=str(item.get("name") or ""),
                status=str(item.get("status") or "uncertain"),
                supporting_facts=[
                    fact for fact in item.get("supporting_facts", []) if fact in context.facts
                ],
                missing=[str(item) for item in item.get("missing", [])],
                note=str(item.get("note") or ""),
            )
            for item in payload.get("factors", [])
        ]
        return EmploymentRelationshipResult(
            factors=factors,
            missing=[str(item) for item in payload.get("missing", [])],
            assessment=str(payload.get("assessment") or "待律师复核"),
        )


def _deterministic_result(context: EmploymentRelationshipContext) -> EmploymentRelationshipResult:
    factors: list[EmploymentFactor] = []
    missing: list[str] = []
    for name, keywords in EMPLOYMENT_FACTORS:
        matched = [fact for fact in context.facts if any(keyword in fact for keyword in keywords)]
        status = "supporting" if matched else "uncertain"
        factor_missing = [] if matched else [f"补充{name}相关材料"]
        if factor_missing:
            missing.extend(factor_missing)
        factors.append(
            EmploymentFactor(
                name=name,
                status=status,
                supporting_facts=matched,
                missing=factor_missing,
                note="仅表示输入材料中的初步关联",
            )
        )
    supported = sum(factor.status == "supporting" for factor in factors)
    assessment = f"当前材料对{supported}/{len(factors)}项审查因素存在初步支持；不据此直接认定劳动关系成立，仍需律师核验缺失因素。"
    return EmploymentRelationshipResult(
        factors=factors, missing=list(dict.fromkeys(missing)), assessment=assessment
    )


def _schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "factors": {"type": "array"},
            "missing": {"type": "array", "items": {"type": "string"}},
            "assessment": {"type": "string"},
        },
        "required": ["factors", "missing", "assessment"],
    }
