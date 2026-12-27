"""Focused coverage for Skill runtime safety and legal methodology checks."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.skills.base import BaseSkill, SkillMetadata
from app.skills.runtime import SkillExecutionPolicy, SkillRuntime, SkillUnavailableError


@dataclass
class _Output:
    value: str
    execution_metadata: dict


class _DeterministicSkill(BaseSkill[dict, _Output]):
    metadata = SkillMetadata(
        name="test_deterministic_skill_v1",
        category="test",
        version="v1",
        description="test",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: dict) -> None:
        if not context:
            raise ValueError("empty")

    def run(self, context: dict, *, provider=None) -> _Output:
        return _Output(
            "draft", {"execution_mode": "deterministic", "review_status": "pending_review"}
        )


class _StrictSkill(_DeterministicSkill):
    metadata = SkillMetadata(
        name="test_strict_skill_v1",
        category="test",
        version="v1",
        description="test",
        execution_policy=SkillExecutionPolicy.strict_llm(),
    )


def test_policy_review_only_is_explicit() -> None:
    policy = SkillExecutionPolicy.review_only()
    assert policy.allow_fallback is True
    assert policy.fallback_mode == "deterministic_review_only"
    assert policy.failure_behavior == "return_pending_review"


def test_policy_strict_llm_is_fail_closed() -> None:
    policy = SkillExecutionPolicy.strict_llm()
    assert policy.require_llm is True
    assert policy.allow_fallback is False
    assert policy.failure_behavior == "fail_closed"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"allow_fallback": True, "fallback_mode": "none"},
        {"require_llm": True, "allow_fallback": True, "fallback_mode": "deterministic_review_only"},
    ],
)
def test_policy_rejects_unsafe_combinations(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        SkillExecutionPolicy(**kwargs)


def test_base_skill_records_digest_and_review_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    result = _DeterministicSkill().execute({"fact": "x"})
    assert result.success
    assert result.invocation.execution_mode == "deterministic"
    assert result.invocation.review_status == "pending_review"
    assert len(result.invocation.input_digest) == 64
    assert len(result.invocation.output_digest) == 64


def test_base_skill_input_failure_is_structured() -> None:
    result = _DeterministicSkill().execute({})
    assert result.success is False
    assert result.output is None
    assert result.invocation.review_status == "blocked"
    assert result.invocation.input_digest


def test_runtime_allows_review_only_deterministic_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    result = SkillRuntime().execute(_DeterministicSkill(), {"fact": "x"})
    assert result.success is True
    assert result.invocation.review_status == "pending_review"


def test_runtime_reads_execution_mode_from_uniform_invocation_when_policy_is_enforced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "false")
    result = SkillRuntime().execute(_DeterministicSkill(), {"fact": "x"})

    assert result.success is True
    assert result.invocation.execution_mode == "deterministic"
    assert result.invocation.review_status == "pending_review"


def test_runtime_blocks_strict_skill_without_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "false")
    result = SkillRuntime().execute(_StrictSkill(), {"fact": "x"})
    assert result.success is False
    assert result.invocation.error_code == "llm_required"


def test_runtime_resolves_missing_skill_explicitly() -> None:
    from app.skills.registry import SkillRegistry

    with pytest.raises(SkillUnavailableError) as error:
        SkillRuntime().resolve_and_execute(SkillRegistry({}), "test/missing@v1", {})
    assert error.value.reason == "not_registered"


@pytest.mark.parametrize("mode", ["none", "deterministic_review_only"])
def test_policy_fallback_mode_is_valid(mode: str) -> None:
    policy = SkillExecutionPolicy() if mode == "none" else SkillExecutionPolicy.review_only()
    assert policy.fallback_mode == mode


@pytest.mark.parametrize("fact", ["工资支付", "管理安排", "工作岗位", "社保", "考勤"])
def test_employment_relationship_factor_mapping(fact: str) -> None:
    from app.skills.labor.employment_relationship_v1 import (
        EmploymentRelationshipContext,
        EmploymentRelationshipSkillV1,
    )

    result = EmploymentRelationshipSkillV1().execute(EmploymentRelationshipContext(1, [fact], []))
    assert result.success
    assert any(item.status == "supporting" for item in result.output.factors)


def test_employment_relationship_covers_all_factors() -> None:
    from app.skills.labor.employment_relationship_v1 import (
        EMPLOYMENT_FACTORS,
        EmploymentRelationshipContext,
        EmploymentRelationshipSkillV1,
    )

    result = EmploymentRelationshipSkillV1().execute(
        EmploymentRelationshipContext(1, ["公司安排工作并支付工资，有考勤和社保"], [])
    )
    assert {item.name for item in result.output.factors} == {item[0] for item in EMPLOYMENT_FACTORS}


def test_employment_relationship_does_not_conclude() -> None:
    from app.skills.labor.employment_relationship_v1 import (
        EmploymentRelationshipContext,
        EmploymentRelationshipSkillV1,
    )

    result = EmploymentRelationshipSkillV1().execute(
        EmploymentRelationshipContext(1, ["支付工资"], [])
    )
    assert "不据此直接认定" in result.output.assessment
    assert result.output.missing


@pytest.mark.parametrize("fact", ["解除通知", "规章制度", "违纪事实", "工会意见", "赔偿请求"])
def test_termination_review_never_returns_final_legality(fact: str) -> None:
    from app.skills.labor.termination_analysis_v1 import (
        LaborTerminationContext,
        LaborTerminationSkillV1,
    )

    result = LaborTerminationSkillV1().execute(LaborTerminationContext(1, [fact], []))
    assert result.success
    assert "不直接判断" in result.output.assessment


def test_termination_review_covers_six_checks() -> None:
    from app.skills.labor.termination_analysis_v1 import (
        TERMINATION_CHECKS,
        LaborTerminationContext,
        LaborTerminationSkillV1,
    )

    result = LaborTerminationSkillV1().execute(LaborTerminationContext(1, ["解除"], []))
    assert len(result.output.checks) == len(TERMINATION_CHECKS)
    assert result.output.pending_questions


@pytest.mark.parametrize(
    "source",
    [
        {"citation_id": 1, "validation_status": "VALID"},
        {"source_id": "law-2", "validation_status": "VALID_WITH_WARNING", "status": "有效"},
    ],
)
def test_norm_validation_preserves_only_supplied_source(source: dict) -> None:
    from app.skills.legal_research.norm_validation_v1 import (
        NormValidationContext,
        NormValidationSkillV1,
    )

    result = NormValidationSkillV1().execute(
        NormValidationContext(case_id=1, sources=[source], case_date="2024-01-01")
    )
    assert result.success
    assert len(result.output.source_reviews) == 1
    assert result.output.validity != "confirmed"
    assert "最终适用" in result.output.assessment


def test_norm_validation_requires_source_id() -> None:
    from app.skills.legal_research.norm_validation_v1 import (
        NormValidationContext,
        NormValidationSkillV1,
    )

    result = NormValidationSkillV1().execute(
        NormValidationContext(case_id=1, sources=[{"title": "无ID来源"}])
    )
    assert result.success is False


@pytest.mark.parametrize("field", ["case_date", "territory", "subject", "procedure_stage"])
def test_norm_validation_marks_scope_review_required(field: str) -> None:
    from app.skills.legal_research.norm_validation_v1 import (
        NormValidationContext,
        NormValidationSkillV1,
    )

    kwargs = {field: "provided"}
    result = NormValidationSkillV1().execute(
        NormValidationContext(
            case_id=1, sources=[{"citation_id": 1, "validation_status": "VALID"}], **kwargs
        )
    )
    assert result.success
    assert (
        getattr(
            result.output.application_scope,
            {
                "case_date": "temporal",
                "territory": "territorial",
                "subject": "subject",
                "procedure_stage": "procedure",
            }[field],
        )
        == "review_required"
    )


def test_norm_validation_detects_repeal_and_special_law_risks() -> None:
    from app.skills.legal_research.norm_validation_v1 import (
        NormValidationContext,
        NormValidationSkillV1,
    )

    result = NormValidationSkillV1().execute(
        NormValidationContext(
            case_id=1,
            sources=[
                {
                    "citation_id": 1,
                    "validation_status": "VALID",
                    "repealed": True,
                    "special_law_conflict": True,
                }
            ],
        )
    )
    assert result.success
    assert len(result.output.risks) == 2


@pytest.mark.parametrize("evidence", ["合同", "付款凭证", "解除通知", "微信聊天"])
def test_evidence_chain_references_input_only(evidence: str) -> None:
    from app.skills.litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1, EvidenceContext

    result = EvidenceAnalysisSkillV1().execute(
        EvidenceContext(
            1, ["合同履行事实"], ["解除"], [evidence], claims=["解除请求"], elements=["解除条件"]
        )
    )
    assert result.success
    assert all(item in {evidence} for row in result.output.rows for item in row.supporting_evidence)
    assert all(
        link.evidence_ref in {evidence} for row in result.output.rows for link in row.evidence_links
    )


def test_evidence_chain_exposes_gap_and_action() -> None:
    from app.skills.litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1, EvidenceContext

    result = EvidenceAnalysisSkillV1().execute(EvidenceContext(1, ["解除程序已履行"], ["解除"], []))
    assert result.success
    assert result.output.rows[0].gap
    assert result.output.rows[0].action
    assert "初步" in result.output.rows[0].assessment


def test_evidence_chain_has_three_property_risk_fields() -> None:
    from app.skills.litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1, EvidenceContext

    result = EvidenceAnalysisSkillV1().execute(EvidenceContext(1, ["支付工资"], [], ["工资流水"]))
    link = result.output.rows[0].evidence_links[0]
    assert link.authenticity_risk and link.legality_risk and link.relevance_risk


def test_evidence_chain_records_pending_review_mode() -> None:
    from app.skills.litigation.evidence_analysis_v1 import EvidenceAnalysisSkillV1, EvidenceContext

    result = EvidenceAnalysisSkillV1().execute(EvidenceContext(1, ["支付工资"], [], ["工资流水"]))
    assert result.invocation.review_status == "pending_review"


def test_quality_review_requires_draft() -> None:
    from app.skills.litigation.quality_review_v1 import (
        LegalAnalysisQualityContext,
        LegalAnalysisQualityReviewSkillV1,
    )

    result = LegalAnalysisQualityReviewSkillV1().execute(LegalAnalysisQualityContext(1, ""))
    assert result.success is False


def test_quality_review_reports_counterargument_and_actions() -> None:
    from app.skills.litigation.quality_review_v1 import (
        LegalAnalysisQualityContext,
        LegalAnalysisQualityReviewSkillV1,
    )

    result = LegalAnalysisQualityReviewSkillV1().execute(
        LegalAnalysisQualityContext(
            1,
            "草稿",
            facts=["事实"],
            issues=["争点"],
            sources=["source"],
            evidence_gaps=["缺解除通知"],
        )
    )
    assert result.success
    assert result.output.strongest_counterarguments
    assert result.output.weak_points == ["缺解除通知"]
    assert result.output.next_actions


def test_quality_review_does_not_mark_complete_without_evidence_gap_review() -> None:
    from app.skills.litigation.quality_review_v1 import (
        LegalAnalysisQualityContext,
        LegalAnalysisQualityReviewSkillV1,
    )

    result = LegalAnalysisQualityReviewSkillV1().execute(
        LegalAnalysisQualityContext(1, "草稿", facts=["事实"], issues=["争点"], sources=["source"])
    )
    assert result.output.publish_ready is False


def test_quality_review_is_registered() -> None:
    from app.skills.registry import get_default_registry

    assert (
        get_default_registry().resolve("litigation/legal_analysis_quality_review@v1").metadata.name
        == "legal_analysis_quality_review_skill_v1"
    )


def test_norm_validation_is_registered() -> None:
    from app.skills.registry import get_default_registry

    assert (
        get_default_registry().resolve("legal_research/norm_validation@v1").metadata.name
        == "legal_norm_validation_skill_v1"
    )


def test_labor_skills_are_no_longer_placeholders() -> None:
    from app.skills.registry import get_default_registry

    for key in ["labor/employment_relationship@v1", "labor/termination_analysis@v1"]:
        skill = get_default_registry().resolve(key)
        assert "not_implemented" not in skill.metadata.description
