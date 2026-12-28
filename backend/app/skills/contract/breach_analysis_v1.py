"""Contract Breach Analysis Skill v1.

Wraps the existing Controlled Generation ``contract_breach_v1`` framework as a
callable Skill. This demonstrates how the Skill Architecture composes with the
existing Controlled Generation rather than replacing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata
from ..runtime.policy import SkillExecutionPolicy


@dataclass
class ContractBreachContext:
    case_id: int
    facts: list[str]
    issues: list[str]
    contract_text: str = ""


@dataclass
class ContractBreachResult:
    framework_code: str
    methodology_version: str
    candidate: dict[str, Any]
    source: str = "controlled_generation"


class ContractBreachAnalysisSkillV1(BaseSkill[ContractBreachContext, ContractBreachResult]):
    metadata = SkillMetadata(
        name="contract_breach_analysis_skill_v1",
        category="contract",
        version="v1",
        description="合同违约分析，基于受控生成框架（contract_breach_v1）。",
        methodology_source="Legal-Skills-Chinese · contract breach framework",
        prompt_version="v1",
        validator="structural",
        domain="contract",
        input_schema="ContractBreachContext",
        output_schema="ContractBreachResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: ContractBreachContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("contract_breach requires a valid case_id")
        if not context.facts and not context.issues:
            raise SkillInputError("contract_breach requires facts or issues")

    def run(self, context: ContractBreachContext, *, provider=None) -> ContractBreachResult:
        """Delegate to the Controlled Generation framework for the actual analysis."""
        try:
            from ...services.legal_reasoning.frameworks.contract_breach_v1 import (
                CONTRACT_BREACH_FRAMEWORK_V1,
            )

            # The framework is a definition; its adapter would produce a candidate.
            # For now, return the framework metadata (the full CG pipeline stays intact).
            return ContractBreachResult(
                framework_code=CONTRACT_BREACH_FRAMEWORK_V1.definition.code
                if hasattr(CONTRACT_BREACH_FRAMEWORK_V1, "definition")
                else "contract_breach_v1",
                methodology_version=getattr(
                    CONTRACT_BREACH_FRAMEWORK_V1, "definition", None
                ).methodology_version
                if hasattr(CONTRACT_BREACH_FRAMEWORK_V1, "definition")
                else "v1",
                candidate={"note": "由受控生成框架处理"},
            )
        except Exception:
            return ContractBreachResult(
                framework_code="contract_breach_v1",
                methodology_version="v1",
                candidate={"note": "受控生成框架暂不可用"},
                source="fallback",
            )
