"""Claim Analysis Skill v1.

Goal: Given facts, issues, case type, and requested relief, evaluate a fixed
set of six statutory/request categories and return a structured decision for
each, without defaulting to "damages." Fail-closed: if the model fails to
return a valid claim_type for an applicable claim, it is excluded rather than
assumed.

This is the primary fix for the historical issue where the GLM defaulted to
BREACH_DAMAGES across many cases.

The methodology aligns with the Controlled Generation design principles:
- claims are enumerated up-front (no free-form generation)
- the model only fills in "applicable" / "reason" / supporting facts
- any claim whose code the model does not select is treated as not applicable
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata
from ..runtime.policy import SkillExecutionPolicy
from .claim_frameworks import (
    CONTRACT_CLAIMS,
    DEFAULT_CLAIM_FRAMEWORK_REGISTRY,
)

# The six canonical request categories analyzed by this skill.
CLAIM_DEFINITIONS = {
    key: {"label": item.label, "description": item.description}
    for key, item in CONTRACT_CLAIMS.items()
}

# Requests explicitly excluded from defaulting-to-damages logic.
NON_DAMAGE_KEYS = {
    "performance",
    "termination",
    "restitution",
    "confirm_legal_relationship",
    "fees_labor",
}


@dataclass
class ClaimAnalysisContext:
    case_id: int
    case_type: str
    request_goal: str  # 请求目标表述
    facts: list[str]  # confirmed facts text
    issues: list[str]  # confirmed issue titles


@dataclass
class ClaimDecision:
    claim_type: str
    label: str
    applicable: bool
    reason: str = ""
    supporting_facts: list[str] = field(default_factory=list)
    excluded_reason: str = ""
    framework_key: str = "contract"


@dataclass
class ClaimAnalysisResult:
    claims: list[ClaimDecision]
    summary: str = ""
    methodology_note: str = ""
    framework_key: str = "contract"
    domain: str = "contract"
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class ClaimAnalysisSkillV1(BaseSkill[ClaimAnalysisContext, ClaimAnalysisResult]):
    metadata = SkillMetadata(
        name="claim_analysis_skill_v1",
        category="litigation",
        version="v1",
        description="六类请求权逐项分析，不允许默认选择损害赔偿，失败即排除对应请求权。",
        methodology_source="Chinese legal practice claims taxonomy",
        prompt_version="v1",
        validator="structural",
        domain="litigation",
        input_schema="ClaimAnalysisContext",
        output_schema="ClaimAnalysisResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.strict_llm(),
    )

    def validate_input(self, context: ClaimAnalysisContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("claim_analysis requires a valid case_id")
        if not context.request_goal and not context.facts:
            raise SkillInputError("claim_analysis requires a request_goal or facts")

    def _build_prompt(self, context: ClaimAnalysisContext) -> list[dict]:
        framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.resolve(context.case_type)
        claims_block = "\n".join(
            f"- {key}: {definition.label} — {definition.description}"
            for key, definition in framework.definitions.items()
        )
        facts_text = "\n".join(f"- {fact}" for fact in context.facts) or "无已确认事实"
        issues_text = "\n".join(f"- {issue}" for issue in context.issues) or "无已确认争点"
        return [
            {
                "role": "system",
                "content": f"你是请求权分析助手。当前采用 {framework.key} 领域请求权框架。逐项分析框架内请求是否可主张；其他一律 false。不得切换到其他领域框架，不得默认选择损害赔偿。",
            },
            {
                "role": "user",
                "content": f"""案件类型：{context.case_type}
请求目标：{context.request_goal}

已确认事实：
{facts_text}

已确认争点：
{issues_text}

领域请求权框架（{framework.key}）：
{claims_block}

请对每一类请求权输出 {{"applicable": true/false, "reason": "", "supporting_facts": [..], "excluded_reason": ""}}。格式：
{{"claims":[{{"claim_type":"performance","applicable":false,"reason":"","supporting_facts":[],"excluded_reason":""}}],"summary":"整体请求权分析"}}
只返回JSON。""",
            },
        ]

    def run(self, context: ClaimAnalysisContext, *, provider=None) -> ClaimAnalysisResult:
        # Call the unified LLM Gateway via generate_structured. When a provider
        # is injected (tests/advanced), use it directly.
        if provider is not None:
            raw = provider  # injected provider must expose the same contract
            try:
                self.validate_input(context)
                result = self._from_llm_output(raw, context)
                self.validate_output(result)
                return result
            except Exception:
                result = _fallback_claims(context)
                self.validate_output(result)
                return result

        # Normal path: use the unified Gateway. It itself respects
        # ALLOW_LOCAL_AI_FALLBACK (returns fallback result when allowed, raises
        # when forbidden) and audits execution_mode=llm/fallback accordingly.
        # We must NOT re-wrap its exceptions with an unconditional fallback,
        # otherwise ALLOW_LOCAL_AI_FALLBACK=false is bypassed.
        from ...agents.llm_provider import generate_structured

        output_model = _claim_output_model()
        raw = generate_structured(
            task="claim_analysis",
            instructions="按案件类型选择的领域请求权框架逐项分析；不得跨领域套用，不允许默认损害赔偿。",
            context="\n".join(m["content"] for m in self._build_prompt(context)),
            schema=_claim_schema(),
            fallback=lambda: _fallback_claims_dict(context),
            output_model=output_model,
            prompt_version="claim-decision.v1",
        )
        result = self._from_llm_output(raw, context)
        result.execution_metadata = raw.get("_llm", {}) if isinstance(raw, dict) else {}
        self.validate_output(result)
        return result

    def validate_output(self, result: ClaimAnalysisResult) -> None:
        # Fail-closed: every claim must have a valid claim_type; claims not
        # explicitly applicable are false.
        framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.get(result.framework_key)
        seen = set()
        for claim in result.claims:
            if not claim.claim_type or claim.claim_type not in framework.definitions:
                raise Exception(f"claim_analysis returned invalid claim_type: {claim.claim_type}")
            if claim.claim_type in seen:
                raise Exception("claim_analysis returned duplicate claim_type")
            seen.add(claim.claim_type)
        # Ensure all six claim types are present (fail-closed: missing = inapplicable)
        for key, definition in framework.definitions.items():
            if key not in seen:
                result.claims.append(
                    ClaimDecision(
                        claim_type=key,
                        label=definition.label,
                        applicable=False,
                        excluded_reason="模型未返回该请求权，视为不适用",
                        framework_key=framework.key,
                    )
                )

    def _from_llm_output(self, raw: Any, context: ClaimAnalysisContext) -> ClaimAnalysisResult:
        framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.resolve(context.case_type)
        claims_data = getattr(raw, "claims", None) or (raw if isinstance(raw, dict) else {})
        if isinstance(claims_data, dict):
            claims_data = claims_data.get("claims", [])
        summary = (
            getattr(raw, "summary", "") if not isinstance(raw, dict) else raw.get("summary", "")
        )
        decisions = []
        for item in claims_data or []:
            ct = item.get("claim_type")
            if not ct or ct not in framework.definitions:
                continue
            decisions.append(
                ClaimDecision(
                    claim_type=ct,
                    label=framework.definitions[ct].label,
                    applicable=bool(item.get("applicable", False)),
                    reason=item.get("reason", ""),
                    supporting_facts=item.get("supporting_facts", []) or [],
                    excluded_reason=item.get("excluded_reason", ""),
                    framework_key=framework.key,
                )
            )
        return ClaimAnalysisResult(
            claims=decisions,
            summary=summary,
            methodology_note=f"{framework.key} 领域请求权逐项分析，非默认损害赔偿",
            framework_key=framework.key,
            domain=framework.domain,
        )


def _claim_output_model():
    # A lightweight pydantic model to keep parity with the Gateway contract.
    from pydantic import BaseModel, Field

    class _ClaimItem(BaseModel):
        claim_type: str
        applicable: bool = False
        reason: str = ""
        supporting_facts: list[str] = Field(default_factory=list)
        excluded_reason: str = ""

    class _ClaimOutput(BaseModel):
        claims: list[_ClaimItem] = Field(default_factory=list)
        summary: str = ""

    return _ClaimOutput


def _claim_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim_type": {"type": "string"},
                        "applicable": {"type": "boolean"},
                        "reason": {"type": "string"},
                        "supporting_facts": {"type": "array", "items": {"type": "string"}},
                        "excluded_reason": {"type": "string"},
                    },
                    "required": ["claim_type", "applicable"],
                },
            },
            "summary": {"type": "string"},
        },
        "required": ["claims"],
    }


def _fallback_claims_dict(context: ClaimAnalysisContext) -> dict:
    """Deterministic fallback as a plain dict matching the output schema.

    This is what the unified Gateway's ``fallback`` callable must return so it
    can validate through ``_claim_output_model``. Clearly heuristic, never a
    fabricated legal conclusion.
    """
    goal = (context.request_goal or "").lower()
    framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.resolve(context.case_type)
    all_trigger_matches: dict[str, list[tuple[str, int, int]]] = {}
    for key, definition in framework.definitions.items():
        matches = [
            (phrase, goal.find(phrase.lower()), goal.find(phrase.lower()) + len(phrase))
            for phrase in definition.trigger_phrases
            if phrase.lower() in goal
        ]
        all_trigger_matches[key] = matches

    trigger_matches: dict[str, tuple[str, int, int] | None] = {}
    for key, matches in all_trigger_matches.items():
        independent_matches = [
            match
            for match in matches
            if not any(
                other_key != key
                and other[1] <= match[1]
                and other[2] >= match[2]
                and (other[2] - other[1]) > (match[2] - match[1])
                for other_key, other_matches in all_trigger_matches.items()
                for other in other_matches
            )
        ]
        trigger_matches[key] = max(
            independent_matches,
            key=lambda item: len(item[0]),
            default=None,
        )

    # A generic phrase contained entirely inside a more specific request must
    # not create a second claim. Example: “恢复劳动关系” selects reinstatement,
    # not both reinstatement and the generic labor_relationship claim. A
    # separately stated “确认劳动关系” remains an independent match.
    claims = []
    for key in framework.definitions:
        matched = trigger_matches[key]
        applicable = matched is not None
        reason = f"请求目标包含“{matched[0]}”" if matched else ""
        excluded_reason = "未在请求目标中明确主张"
        claims.append(
            {
                "claim_type": key,
                "applicable": applicable,
                "reason": reason,
                "supporting_facts": [],
                "excluded_reason": "" if applicable else excluded_reason,
            }
        )
    return {
        "claims": claims,
        "summary": f"{framework.key} 领域本地启发式请求权分析（LLM 不可用时）",
    }


def _fallback_claims(context: ClaimAnalysisContext) -> ClaimAnalysisResult:
    """Build a ClaimAnalysisResult directly (for direct fallback paths)."""
    data = _fallback_claims_dict(context)
    framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.resolve(context.case_type)
    decisions = [
        ClaimDecision(
            claim_type=item["claim_type"],
            label=framework.definitions[item["claim_type"]].label,
            applicable=item["applicable"],
            reason=item["reason"],
            supporting_facts=item.get("supporting_facts", []),
            excluded_reason=item.get("excluded_reason", ""),
            framework_key=framework.key,
        )
        for item in data["claims"]
    ]
    return ClaimAnalysisResult(
        claims=decisions,
        summary=data["summary"],
        methodology_note=f"{framework.key} 领域请求权逐项分析，非默认损害赔偿",
        framework_key=framework.key,
        domain=framework.domain,
    )
