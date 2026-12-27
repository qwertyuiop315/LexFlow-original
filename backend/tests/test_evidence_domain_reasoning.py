from __future__ import annotations

from unittest.mock import patch

import pytest

from app.services.legal_intelligence_validation import LegalIntelligenceValidationRunner
from app.skills.legal_research.legal_support_planning_v1 import (
    LegalSupportPlanContext,
    LegalSupportPlanningSkillV1,
)
from app.skills.litigation.claim_analysis_v1 import (
    ClaimAnalysisContext,
    ClaimAnalysisSkillV1,
    _fallback_claims_dict,
)
from app.skills.litigation.claim_frameworks import DEFAULT_CLAIM_FRAMEWORK_REGISTRY
from app.skills.litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1, EvidenceContext


@pytest.mark.parametrize(
    ("case_type", "expected"),
    [
        ("建设工程施工合同纠纷", "construction"),
        ("工程价款纠纷", "construction"),
        ("劳动争议", "labor"),
        ("买卖合同纠纷", "contract"),
        ("财产损害赔偿纠纷", "general"),
    ],
)
def test_claim_framework_registry_selects_specific_domain(case_type: str, expected: str) -> None:
    assert DEFAULT_CLAIM_FRAMEWORK_REGISTRY.resolve(case_type).key == expected


def test_construction_claims_do_not_use_contract_default() -> None:
    context = ClaimAnalysisContext(
        case_id=1,
        case_type="建设工程施工合同纠纷",
        request_goal="请求支付已完工程价款",
        facts=["已经完成部分工程"],
        issues=["工程价款付款条件"],
    )
    result = ClaimAnalysisSkillV1().execute(context, provider=_fallback_claims_dict(context))
    assert result.success
    assert result.output.framework_key == "construction"
    assert {item.claim_type for item in result.output.claims if item.applicable} == {
        "construction_payment"
    }
    assert "breach_damages" not in {item.claim_type for item in result.output.claims}


def test_specific_labor_request_does_not_duplicate_generic_relationship_claim() -> None:
    context = ClaimAnalysisContext(
        case_id=1,
        case_type="劳动争议",
        request_goal="请求恢复劳动关系并继续履行劳动合同",
        facts=["用人单位已通知解除"],
        issues=["劳动合同能否继续履行"],
    )
    result = ClaimAnalysisSkillV1().execute(context, provider=_fallback_claims_dict(context))
    assert result.success
    assert {item.claim_type for item in result.output.claims if item.applicable} == {
        "reinstatement"
    }


@pytest.mark.parametrize(
    "request_goal",
    [
        "要求赔偿延期交付造成的损失",
        "赔偿差价并承担附随损失",
        "请求赔偿服务成果不合格造成的返工损失",
    ],
)
def test_explicit_contract_damage_wording_is_not_lost(request_goal: str) -> None:
    context = ClaimAnalysisContext(
        case_id=1,
        case_type="买卖合同纠纷",
        request_goal=request_goal,
        facts=["相对方未按约履行"],
        issues=["损失请求是否成立"],
    )
    result = ClaimAnalysisSkillV1().execute(context, provider=_fallback_claims_dict(context))
    assert result.success
    assert {item.claim_type for item in result.output.claims if item.applicable} == {
        "breach_damages"
    }


def test_construction_framework_cannot_enter_contract_controlled_generation() -> None:
    from app.services.legal_reasoning.claim_integration import ClaimFilterError, run_claim_filter
    from app.services.legal_reasoning.schemas import (
        CaseClassificationCandidate,
        ContractReasoningCandidate,
        ReasoningClaimCandidate,
        ReasoningElementCandidate,
        ReasoningIssueNodeCandidate,
    )

    element = ReasoningElementCandidate(
        element_key="payment",
        element_type="remedy",
        template_version="contract-elements-v1",
        name="付款",
        legal_question="是否付款",
        burden_party="claimant",
        fact_status="supported",
        assessment="satisfied",
        reasoning="",
        evidence_need="",
        research_question="",
        review_status="pending",
        sort_order=0,
    )
    claim = ReasoningClaimCandidate(
        claim_key="payment",
        claimant_role="claimant",
        respondent_role="respondent",
        claim_type="PAYMENT_OBLIGATION",
        requested_relief="工程价款",
        priority="high",
        review_status="pending",
        sort_order=0,
        elements=[element],
    )
    candidate = ContractReasoningCandidate(
        framework_code="contract.breach_liability.v1",
        methodology_version="contract-breach-v1",
        classification=CaseClassificationCandidate(
            classification_code="CONTRACT_BREACH_DISPUTE",
            confidence=0.8,
            rationale="错误合同候选",
        ),
        claims=[claim],
        fact_links=[],
        issue_nodes=[
            ReasoningIssueNodeCandidate(
                node_key="payment",
                parent_node_key=None,
                claim_key="payment",
                element_key="payment",
                node_type="claim",
                title="付款",
                description="",
                issue_type="payment",
                importance="高",
                review_status="pending",
                sort_order=0,
            )
        ],
    )
    with pytest.raises(ClaimFilterError, match="domain_framework_not_cg_compatible:construction"):
        run_claim_filter(
            case_id=1,
            case_type="建设工程施工合同纠纷",
            request_goal="请求支付工程价款",
            facts=["工程已完成"],
            issues=["工程款"],
            candidate=candidate,
        )


def test_support_slot_contains_proof_requirement_contract() -> None:
    result = LegalSupportPlanningSkillV1().execute(
        LegalSupportPlanContext(
            case_id=1,
            case_type="劳动争议",
            issue_id=1,
            issue_title="公司解除程序是否合法？",
            confirmed_facts=["公司口头通知解除，未见工会材料"],
            claim_types=["unlawful_termination_compensation"],
            analysis_goal="审查违法解除赔偿请求",
        )
    )
    assert result.success
    procedure = next(slot for slot in result.output.support_slots if slot.type == "procedure")
    assert procedure.evidence_requirement
    assert procedure.burden_party
    assert procedure.proof_standard
    assert "书面解除通知" in procedure.expected_evidence_terms
    assert "工会程序材料" in procedure.expected_evidence_terms


def test_evidence_skill_consumes_support_slots_and_names_specific_gaps() -> None:
    plan = LegalSupportPlanningSkillV1().execute(
        LegalSupportPlanContext(
            case_id=1,
            case_type="建设工程施工合同纠纷",
            issue_id=1,
            issue_title="第三期工程量是否达到付款条件？",
            confirmed_facts=["承包方只有自行制作的工程量表，没有监理签章"],
            claim_types=["construction_payment"],
            burden_of_proof=["承包方证明已完工程量"],
            analysis_goal="请求支付工程价款",
        )
    )
    assert plan.success
    with patch("app.agents.llm_provider.generate_structured", side_effect=RuntimeError("offline")):
        result = EvidenceAnalysisSkillV1().execute(
            EvidenceContext(
                case_id=1,
                facts=["承包方只有自行制作的工程量表，没有监理签章"],
                issues=["工程量付款条件"],
                evidences=["承包方工程量汇总表复印件"],
                claims=["construction_payment"],
                support_slots=plan.output.support_slots,
            )
        )
    assert result.success
    combined = " ".join(
        [row.missing_reason for row in result.output.rows]
        + [row.strengthening_action for row in result.output.rows]
    )
    assert "监理签章工程量确认单" in combined
    assert all(
        row.evidence_requirement and row.burden_party and row.proof_standard
        for row in result.output.rows
    )
    assert all(
        evidence in {"承包方工程量汇总表复印件"}
        for row in result.output.rows
        for evidence in row.supporting_evidence
    )


def test_stage_specific_evidence_does_not_match_another_stage() -> None:
    with patch("app.agents.llm_provider.generate_structured", side_effect=RuntimeError("offline")):
        result = EvidenceAnalysisSkillV1().execute(
            EvidenceContext(
                case_id=1,
                facts=["第二阶段尚未交付"],
                issues=["第二阶段交付义务是否履行"],
                evidences=["第一阶段验收单"],
                evidence_requirements=[],
                support_slots=[
                    {
                        "slot_key": "delivery_element",
                        "title": "第二阶段交付",
                        "evidence_requirement": "证明第二阶段已经交付",
                        "burden_party": "主张履行的一方",
                        "proof_standard": "高度盖然性",
                        "expected_evidence_terms": ["第二阶段交付记录"],
                    }
                ],
            )
        )
    assert result.success
    assert "第二阶段交付记录" in result.output.rows[0].missing_reason
    assert result.output.rows[0].supporting_evidence == []


def test_copy_evidence_creates_original_verification_action() -> None:
    with patch("app.agents.llm_provider.generate_structured", side_effect=RuntimeError("offline")):
        result = EvidenceAnalysisSkillV1().execute(
            EvidenceContext(
                case_id=1,
                facts=["供应方逾期到货"],
                issues=["逾期期间如何认定"],
                evidences=["到货签收单复印件"],
                support_slots=[
                    {
                        "slot_key": "delivery_date",
                        "title": "到货日期",
                        "evidence_requirement": "证明实际到货日期",
                        "burden_party": "主张逾期的一方",
                        "proof_standard": "高度盖然性",
                        "expected_evidence_terms": ["到货签收记录"],
                    }
                ],
            )
        )
    assert result.success
    row = result.output.rows[0]
    assert row.supporting_evidence == ["到货签收单复印件"]
    assert "到货签收记录" in row.missing_reason
    assert "原件或原始载体" in row.missing_reason
    assert row.evidence_links[0].state == "copy"


def test_repair_cost_issue_creates_calculation_support_slot() -> None:
    result = LegalSupportPlanningSkillV1().execute(
        LegalSupportPlanContext(
            case_id=1,
            case_type="建设工程施工合同纠纷",
            issue_id=1,
            issue_title="返修范围和费用如何确定？",
            confirmed_facts=["地下室出现渗漏"],
            claim_types=["quality_repair"],
            analysis_goal="请求返修并承担质量责任",
        )
    )
    assert result.success
    assert "calculation" in {slot.type for slot in result.output.support_slots}


def test_validation_core_metrics_meet_sprint_thresholds() -> None:
    report = LegalIntelligenceValidationRunner().run()
    metrics = {item.name: item for item in report.aggregate_metrics}
    assert metrics["aggregate:claim_recall"].value > 0.8
    assert metrics["aggregate:specific_evidence_gap_recall"].value > 0.7
    assert metrics["aggregate:legal_support_slot_type_recall"].value > 0.8


def test_construction_payment_case_claim_recall_exceeds_eighty_percent() -> None:
    report = LegalIntelligenceValidationRunner().run()
    case = next(
        item for item in report.cases if item.case_key == "construction-payment-evidence-gap"
    )
    claims = next(item for item in case.skills if item.skill_name == "claim_analysis_skill_v1")
    recall = next(item for item in claims.metrics if item.name == "claim_recall")
    assert recall.value > 0.8
