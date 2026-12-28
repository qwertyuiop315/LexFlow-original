"""Legal norm application-scope review Skill.

Citation validation answers whether a source is structurally and formally
valid. This Skill answers the narrower question: what application-scope risks
must a lawyer check before relying on that source for this case? It never
creates a source and never makes the final applicability decision.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata, SkillOutputError
from ..runtime.policy import SkillExecutionPolicy


@dataclass
class NormValidationContext:
    case_id: int
    sources: list[dict[str, Any]]
    facts: list[str] = field(default_factory=list)
    case_date: str = ""
    territory: str = ""
    subject: str = ""
    procedure_stage: str = ""


@dataclass
class NormApplicationScope:
    temporal: str = "unknown"
    territorial: str = "unknown"
    subject: str = "unknown"
    procedure: str = "unknown"


@dataclass
class NormValidationResult:
    source_reviews: list[dict[str, Any]]
    validity: str
    application_scope: NormApplicationScope
    risks: list[str]
    confidence: str = "medium"
    assessment: str = ""
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class NormValidationSkillV1(BaseSkill[NormValidationContext, NormValidationResult]):
    metadata = SkillMetadata(
        name="legal_norm_validation_skill_v1",
        category="legal_research",
        version="v1",
        description="检查已验证法律来源在时间、地域、主体和程序上的适用风险，不作最终适用判断。",
        methodology_source="规范效力与适用边界审查方法",
        prompt_version="legal-norm-application.v1",
        validator="norm_application_scope_review_v1",
        domain="litigation",
        input_schema="NormValidationContext",
        output_schema="NormValidationResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: NormValidationContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("norm validation requires a valid case_id")
        if not context.sources:
            raise SkillInputError("norm validation requires validated sources")
        if any(
            not source.get("citation_id") and not source.get("source_id")
            for source in context.sources
        ):
            raise SkillInputError("each norm source requires an immutable source identifier")

    def run(self, context: NormValidationContext, *, provider=None) -> NormValidationResult:
        if provider is not None and hasattr(provider, "generate"):
            content, meta = provider.generate(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是规范适用风险审查助手。只能检查输入来源在时间、地域、主体和程序上的适用风险。"
                            "不得新增法规、条文或案例，不得输出本案最终应适用何法。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "sources": context.sources,
                                "facts": context.facts,
                                "case_date": context.case_date,
                                "territory": context.territory,
                                "subject": context.subject,
                                "procedure_stage": context.procedure_stage,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
                task_type="legal_norm_validation",
                json_schema=_norm_schema(),
                prompt_version=self.metadata.prompt_version,
                skill_name=self.metadata.name,
            )
            payload = json.loads(content)
            allowed_ids = {
                str(source.get("citation_id") or source.get("source_id"))
                for source in context.sources
            }
            reviews = [
                item
                for item in payload.get("source_reviews", [])
                if str(item.get("source_id")) in allowed_ids
            ]
            if {str(item.get("source_id")) for item in reviews} != allowed_ids:
                raise SkillOutputError("norm validation must cover exactly the supplied sources")
            scope = payload.get("application_scope") or {}
            return NormValidationResult(
                source_reviews=reviews,
                validity=str(payload.get("validity") or "review_required"),
                application_scope=NormApplicationScope(
                    temporal=str(scope.get("temporal") or "unknown"),
                    territorial=str(scope.get("territorial") or "unknown"),
                    subject=str(scope.get("subject") or "unknown"),
                    procedure=str(scope.get("procedure") or "unknown"),
                ),
                risks=[str(item) for item in payload.get("risks", [])],
                confidence=str(payload.get("confidence") or "medium"),
                assessment=str(payload.get("assessment") or "适用风险待律师复核。"),
                execution_metadata={
                    **meta,
                    "execution_mode": "llm",
                    "review_status": "pending_review",
                },
            )
        # The conservative local path only identifies review triggers visible in
        # source metadata. It does not infer a legal rule from a title alone.
        risks: list[str] = []
        for source in context.sources:
            if source.get("validation_status") not in {
                "VALID",
                "VALID_WITH_WARNING",
                "valid",
                "valid_with_warning",
            }:
                risks.append(
                    f"来源 {source.get('citation_id') or source.get('source_id')} 的形式效力尚未确认"
                )
            if (
                context.case_date
                and source.get("effective_date")
                and str(context.case_date) < str(source["effective_date"])
            ):
                risks.append("案件事实时间早于来源生效日期，需核验时际适用")
            if source.get("repealed") or source.get("status") in {"废止", "repealed"}:
                risks.append("来源标记为废止或可能失效，需核验过渡规则")
            if source.get("special_law_conflict"):
                risks.append("存在特别法优先适用风险")
        result = NormValidationResult(
            source_reviews=[
                {
                    "source_id": source.get("citation_id") or source.get("source_id"),
                    "source_status": "provided",
                    "risks": [],
                }
                for source in context.sources
            ],
            validity="source_validity_requires_citation_validator",
            application_scope=NormApplicationScope(
                temporal="review_required" if context.case_date else "unknown",
                territorial="review_required" if context.territory else "unknown",
                subject="review_required" if context.subject else "unknown",
                procedure="review_required" if context.procedure_stage else "unknown",
            ),
            risks=list(dict.fromkeys(risks)),
            confidence="medium",
            assessment="已完成适用边界风险整理；最终适用规范、版本和特别法关系仍由律师确认。",
            execution_metadata={
                "execution_mode": "deterministic",
                "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
                "review_status": "pending_review",
            },
        )
        return result

    def validate_output(self, result: NormValidationResult) -> None:
        if result.validity not in {
            "confirmed",
            "review_required",
            "source_validity_requires_citation_validator",
        }:
            raise SkillOutputError("invalid norm validity status")
        if not result.assessment.strip() or not result.source_reviews:
            raise SkillOutputError("norm validation must preserve review context")
        if result.application_scope is None:
            raise SkillOutputError("norm application scope is required")


def _norm_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "source_reviews": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "source_id": {"type": ["string", "integer"]},
                        "source_status": {"type": "string"},
                        "risks": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["source_id", "source_status", "risks"],
                },
            },
            "validity": {
                "type": "string",
                "enum": [
                    "confirmed",
                    "review_required",
                    "source_validity_requires_citation_validator",
                ],
            },
            "application_scope": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    name: {
                        "type": "string",
                        "enum": ["applicable", "risk", "unknown", "review_required"],
                    }
                    for name in ("temporal", "territorial", "subject", "procedure")
                },
                "required": ["temporal", "territorial", "subject", "procedure"],
            },
            "risks": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
            "assessment": {"type": "string"},
        },
        "required": [
            "source_reviews",
            "validity",
            "application_scope",
            "risks",
            "confidence",
            "assessment",
        ],
    }
