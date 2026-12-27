"""Tests for the LexFlow Skill Architecture.

Covers:
- Skill Registry (registration, listing, resolution, validation)
- Skill Router (case-type → skill selection)
- Claim Analysis Skill (six claims, no default damages, fail-closed)
- Evidence Analysis Skill (evidence matrix)
- Case Comparison Skill (factor comparison)
"""

from __future__ import annotations

import pytest

# ============ Skill Registry ============


def test_registry_lists_registered_skills() -> None:
    from app.skills.registry import get_default_registry

    registry = get_default_registry()
    skills = registry.list_skills()
    keys = {s["skill"] for s in skills}
    assert "claim_analysis_skill_v1" in keys
    assert "evidence_analysis_skill_v1" in keys
    assert "case_comparison_skill_v1" in keys
    assert "contract_breach_analysis_skill_v1" in keys
    assert "legal_support_planning_skill_v1" in keys


def test_registry_resolves_skill_by_key() -> None:
    from app.skills.registry import get_default_registry

    registry = get_default_registry()
    skill = registry.resolve("litigation/claim_analysis@v1")
    assert skill.metadata.name == "claim_analysis_skill_v1"
    assert skill.metadata.category == "litigation"


def test_registry_rejects_unknown_key() -> None:
    from app.skills.registry import get_default_registry

    registry = get_default_registry()
    with pytest.raises(KeyError):
        registry.resolve("litigation/nonexistent@v1")


def test_registry_rejects_category_mismatch() -> None:
    from app.skills.base import BaseSkill, SkillMetadata
    from app.skills.registry import SkillRegistry

    class _FakeSkill(BaseSkill[int, int]):
        metadata = SkillMetadata(
            name="fake",
            category="litigation",
            version="v1",
            description="test",
        )

        def validate_input(self, context: int) -> None:  # type: ignore[override]
            pass

        def run(self, context: int, *, provider=None) -> int:  # type: ignore[override]
            return context

    # Key category "contract" mismatches implementation category "litigation"
    with pytest.raises(ValueError):
        SkillRegistry({"contract/fake@v1": _FakeSkill()})


# ============ Skill Router ============


def test_router_selects_skills_for_contract() -> None:
    from app.skills.router import CaseContext, SkillRouter

    router = SkillRouter()
    context = CaseContext(case_id=1, case_type="合同纠纷")
    skills = router.select(context)
    names = {s.metadata.name for s in skills}
    assert "claim_analysis_skill_v1" in names
    assert "contract_breach_analysis_skill_v1" in names


def test_router_selects_skills_for_labor() -> None:
    from app.skills.router import CaseContext, SkillRouter

    router = SkillRouter()
    context = CaseContext(case_id=1, case_type="劳动争议")
    skills = router.select(context)
    # Labor-specific skills may not be implemented yet; claim analysis should still apply
    names = [s.metadata.name for s in skills]
    assert "claim_analysis_skill_v1" in names


def test_router_filters_by_category() -> None:
    from app.skills.router import CaseContext, SkillRouter

    router = SkillRouter()
    context = CaseContext(case_id=1, case_type="合同纠纷")
    skills = router.select(context, category="contract")
    names = {s.metadata.name for s in skills}
    assert names == {"contract_breach_analysis_skill_v1"}


# ============ Claim Analysis Skill ============


def test_claim_skill_analyzes_six_claims_no_default_damages() -> None:
    from app.skills.litigation.claim_analysis_v1 import (
        ClaimAnalysisContext,
        ClaimAnalysisSkillV1,
    )

    skill = ClaimAnalysisSkillV1()
    context = ClaimAnalysisContext(
        case_id=1,
        case_type="合同纠纷",
        request_goal="请求解除合同、退还已付款项并支付违约金",
        facts=["合同于2022年5月10日签订", "总价180万元"],
        issues=["合同解除权是否成立", "违约金及价款返还"],
    )
    execution = skill.execute(context)
    assert execution.success
    result = execution.output
    invocation = execution.invocation

    assert invocation.status == "success"
    assert len(result.claims) == 6

    # All six claim types present
    types = {c.claim_type for c in result.claims}
    assert types == {
        "performance",
        "termination",
        "breach_damages",
        "restitution",
        "confirm_legal_relationship",
        "fees_labor",
    }

    # Termination + restitution + breach damages should be applicable
    applicable = {c.claim_type for c in result.claims if c.applicable}
    assert "termination" in applicable
    assert "restitution" in applicable
    assert "breach_damages" in applicable
    # Performance not applicable for a termination request
    assert "performance" not in applicable


def test_claim_skill_does_not_default_to_damages() -> None:
    """When only performance/restitution requested, damages must NOT be true."""
    from app.skills.litigation.claim_analysis_v1 import (
        ClaimAnalysisContext,
        ClaimAnalysisSkillV1,
    )

    skill = ClaimAnalysisSkillV1()
    context = ClaimAnalysisContext(
        case_id=2,
        case_type="劳动争议",
        request_goal="请求确认劳动关系并支付二倍工资差额",
        facts=["王某入职未签合同"],
        issues=["二倍工资差额"],
    )
    execution = skill.execute(context)
    assert execution.success
    result = execution.output

    assert result.framework_key == "labor"
    assert {item.claim_type for item in result.claims} == {
        "labor_relationship",
        "wage_payment",
        "economic_compensation",
        "unlawful_termination_compensation",
        "reinstatement",
        "social_insurance",
    }
    assert "unlawful_termination_compensation" not in {
        item.claim_type for item in result.claims if item.applicable
    }


def test_claim_skill_fail_closed_on_missing_type() -> None:
    """If a claim_type is absent in LLM output, validate_output appends as inapplicable."""
    from app.skills.litigation.claim_analysis_v1 import (
        CLAIM_DEFINITIONS,
        ClaimAnalysisResult,
        ClaimAnalysisSkillV1,
        ClaimDecision,
    )

    skill = ClaimAnalysisSkillV1()
    result = ClaimAnalysisResult(
        claims=[
            ClaimDecision(claim_type="termination", label="解除", applicable=True),
        ]
    )
    skill.validate_output(result)
    types = {c.claim_type for c in result.claims}
    assert set(types) == set(CLAIM_DEFINITIONS)
    # terminated claim is applicable; appended ones are not
    appended = {c.claim_type: c.applicable for c in result.claims if c.claim_type != "termination"}
    assert all(v is False for v in appended.values())


# ============ Evidence Analysis Skill ============


def test_evidence_skill_generates_matrix() -> None:
    from app.skills.litigation.evidence_analysis_v1 import (
        EvidenceAnalysisSkillV1,
        EvidenceContext,
    )

    skill = EvidenceAnalysisSkillV1()
    context = EvidenceContext(
        case_id=1,
        facts=["签订软件开发合同", "甲公司支付首付款144万元"],
        issues=["解除权", "违约金"],
        evidences=["软件开发合同", "付款凭证（144万元）"],
    )
    execution = skill.execute(context)
    assert execution.success
    result = execution.output
    invocation = execution.invocation

    assert invocation.status == "success"
    assert len(result.rows) == 2
    # Contract fact should map to contract evidence
    contract_row = next(r for r in result.rows if "合同" in r.fact_text)
    assert any("合同" in ev for ev in contract_row.supporting_evidence)


def test_evidence_skill_marks_gap_when_no_evidence() -> None:
    from app.skills.litigation.evidence_analysis_v1 import (
        EvidenceAnalysisSkillV1,
        EvidenceContext,
    )

    skill = EvidenceAnalysisSkillV1()
    context = EvidenceContext(
        case_id=1,
        facts=["双方未续签合同"],
        issues=["续签争议"],
        evidences=["工资流水"],
    )
    execution = skill.execute(context)
    assert execution.success
    result = execution.output
    row = result.rows[0]
    assert row.gap  # should have a gap note since no matching evidence


# ============ Legal Support Planning Skill ============


def test_legal_support_planning_skill_builds_multiple_reviewable_slots() -> None:
    from app.skills.legal_research import LegalSupportPlanContext, LegalSupportPlanningSkillV1

    skill = LegalSupportPlanningSkillV1()
    execution = skill.execute(
        LegalSupportPlanContext(
            case_id=8,
            case_type="劳动争议",
            issue_id=18,
            issue_title="用人单位解除劳动合同是否合法",
            issue_description="审查解除事由、通知程序和赔偿责任。",
            issue_type="解除合法性争点",
            elements=["解除事由", "通知程序"],
            burden_of_proof=["用人单位证明解除事由"],
            confirmed_facts=["公司向劳动者发出解除通知"],
            claim_types=["确认劳动关系", "违法解除赔偿"],
        )
    )

    assert execution.success is True
    result = execution.output
    assert result is not None
    assert result.support_requirement == "required"
    assert len(result.support_slots) >= 3
    assert {item.type for item in result.support_slots} >= {"claim_basis", "element", "procedure"}
    assert result.execution_metadata["execution_mode"] == "deterministic"


def test_legal_support_planning_skill_rejects_required_plan_without_required_slot() -> None:
    from app.skills.base import SkillOutputError
    from app.skills.legal_research import LegalSupportPlanningSkillV1, LegalSupportPlanResult

    skill = LegalSupportPlanningSkillV1()
    with pytest.raises(SkillOutputError):
        skill.validate_output(
            LegalSupportPlanResult(
                issue_id=1,
                support_requirement="required",
                support_slots=[],
                reason="需要规范依据",
            )
        )


# ============ Case Comparison Skill ============


def test_case_comparison_skill_produces_factor_analysis() -> None:
    from app.skills.litigation.case_comparison_v1 import (
        CaseComparisonContext,
        CaseComparisonSkillV1,
    )

    skill = CaseComparisonSkillV1()
    context = CaseComparisonContext(
        case_id=1,
        current_facts=["逾期交付"],
        current_issues=["解除权"],
        candidates=["案例A：逾期交付导致解除"],
    )
    execution = skill.execute(context)
    assert execution.success
    result = execution.output
    invocation = execution.invocation

    assert invocation.status == "success"
    assert len(result.items) == 1
    item = result.items[0]
    # Even in fallback, structure is present (similar/diff/deciding lists)
    assert isinstance(item.similarity_factors, list)
    assert isinstance(item.difference_factors, list)
    assert item.applicability in ("高", "中", "低")
