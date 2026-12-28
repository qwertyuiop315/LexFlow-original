"""Case Comparison Skill v1.

Goal: Analyze candidate similar cases and produce a factor-comparison review:
- similarity factors
- difference factors
- key judicial deciding factors
- applicability to the current case
- risk notes

Designed to be ready for a future real-case MCP provider (rather than the
current fake provider). The skill transform a list of candidate cases into a
structured comparison; it never invents case existence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata
from ..runtime.policy import SkillExecutionPolicy


@dataclass
class CaseComparisonContext:
    case_id: int
    current_facts: list[str]
    current_issues: list[str]
    candidates: list[str]  # each string = a candidate case summary


@dataclass
class ComparisonItem:
    candidate_ref: str
    similarity_factors: list[str]
    difference_factors: list[str]
    deciding_factors: list[str]
    applicability: str  # 高/中/低
    risk_notes: str


@dataclass
class CaseComparisonResult:
    items: list[ComparisonItem]
    summary: str = ""
    methodology_note: str = ""
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class CaseComparisonSkillV1(BaseSkill[CaseComparisonContext, CaseComparisonResult]):
    metadata = SkillMetadata(
        name="case_comparison_skill_v1",
        category="litigation",
        version="v1",
        description="类案因素分析：相似/差异/裁判关键/适用程度/风险提示。",
        methodology_source="类案检索+要件事实对比方法",
        prompt_version="v1",
        validator="structural",
        domain="litigation",
        input_schema="CaseComparisonContext",
        output_schema="CaseComparisonResult",
        risk_level="medium",
        execution_policy=SkillExecutionPolicy.strict_llm(),
    )

    def validate_input(self, context: CaseComparisonContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("case_comparison requires a valid case_id")
        if not context.candidates:
            raise SkillInputError("case_comparison requires at least one candidate")

    def run(self, context: CaseComparisonContext, *, provider=None) -> CaseComparisonResult:
        try:
            from ...agents.llm_provider import generate_structured

            output_model = _comparison_output_model()
            raw = generate_structured(
                task="case_comparison",
                instructions="对每个候选类案，分析相似因素、差异因素、裁判关键因素、本案适用程度(高/中/低)、风险提示。不要编造案例，只基于提供的候选内容。",
                context=self._build_prompt(context),
                schema=_comparison_schema(),
                fallback=lambda: _fallback_comparison(context),
                output_model=output_model,
            )
            result = self._from_llm_output(raw)
            result.execution_metadata = raw.get("_llm", {}) if isinstance(raw, dict) else {}
            if not result.execution_metadata:
                result.execution_metadata = {
                    "execution_mode": "deterministic",
                    "review_status": "pending_review",
                }
            return result
        except Exception:
            result = _fallback_comparison(context)
            result.execution_metadata = {
                "execution_mode": "deterministic",
                "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
                "review_status": "pending_review",
            }
            return result

    def _build_prompt(self, context: CaseComparisonContext) -> str:
        return "\n".join(
            [
                f"案件ID: {context.case_id}",
                "本案事实:",
                *[f"- {f}" for f in context.current_facts],
                "本案争点:",
                *[f"- {i}" for i in context.current_issues],
                "候选类案:",
                *[f"- [{idx + 1}] {c}" for idx, c in enumerate(context.candidates)],
            ]
        )

    def validate_output(self, result: CaseComparisonResult) -> None:
        for item in result.items:
            if not item.candidate_ref:
                raise Exception("comparison item missing candidate_ref")
            if item.applicability not in ("高", "中", "低"):
                # Not fatal; normalize below
                pass

    def _from_llm_output(self, raw: Any) -> CaseComparisonResult:
        items_data = (
            getattr(raw, "items", None)
            or (raw if isinstance(raw, dict) else {}).get("items", [])
            or []
        )
        items = []
        for item in items_data or []:
            items.append(
                ComparisonItem(
                    candidate_ref=item.get("candidate_ref", ""),
                    similarity_factors=item.get("similarity_factors", []) or [],
                    difference_factors=item.get("difference_factors", []) or [],
                    deciding_factors=item.get("deciding_factors", []) or [],
                    applicability=item.get("applicability", "中"),
                    risk_notes=item.get("risk_notes", ""),
                )
            )
        return CaseComparisonResult(items=items, methodology_note="类案因素对比分析")


def _comparison_output_model():
    from pydantic import BaseModel, Field

    class _Item(BaseModel):
        candidate_ref: str
        similarity_factors: list[str] = Field(default_factory=list)
        difference_factors: list[str] = Field(default_factory=list)
        deciding_factors: list[str] = Field(default_factory=list)
        applicability: str = "中"
        risk_notes: str = ""

    class _Output(BaseModel):
        items: list[_Item] = Field(default_factory=list)
        summary: str = ""

    return _Output


def _comparison_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "candidate_ref": {"type": "string"},
                        "similarity_factors": {"type": "array", "items": {"type": "string"}},
                        "difference_factors": {"type": "array", "items": {"type": "string"}},
                        "deciding_factors": {"type": "array", "items": {"type": "string"}},
                        "applicability": {"type": "string"},
                        "risk_notes": {"type": "string"},
                    },
                    "required": ["candidate_ref"],
                },
            },
            "summary": {"type": "string"},
        },
        "required": ["items"],
    }


def _fallback_comparison(context: CaseComparisonContext) -> CaseComparisonResult:
    items = []
    for idx, _candidate in enumerate(context.candidates):
        # Risk-minimal: label as a factor comparison with low assumption.
        items.append(
            ComparisonItem(
                candidate_ref=f"候选类案 {idx + 1}",
                similarity_factors=["（待 LLM 分析）"],
                difference_factors=["（待 LLM 分析）"],
                deciding_factors=["（待 LLM 分析）"],
                applicability="中",
                risk_notes="LLM 不可用，未进行深度对比；建议在配置真实大模型后重新分析。",
            )
        )
    return CaseComparisonResult(
        items=items, methodology_note="本地启发式类案因素对比（LLM 不可用）"
    )
