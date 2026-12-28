from __future__ import annotations

import dataclasses

import pytest

from app.services.legal_intelligence_validation import (
    LEGAL_INTELLIGENCE_VALIDATION_CASES,
    LegalIntelligenceValidationRunner,
    render_markdown,
)
from app.services.legal_intelligence_validation.metrics import (
    coverage_metric,
    precision_metric,
    simulate_workflow_efficiency,
    term_recall_metric,
    traceability_complete,
)
from app.skills.base import SkillInvocation


def test_validation_dataset_contains_ten_cases_across_four_domains() -> None:
    assert len(LEGAL_INTELLIGENCE_VALIDATION_CASES) == 10
    assert {case.domain for case in LEGAL_INTELLIGENCE_VALIDATION_CASES} == {
        "labor",
        "contract",
        "construction",
        "other",
    }
    counts = {
        domain: sum(case.domain == domain for case in LEGAL_INTELLIGENCE_VALIDATION_CASES)
        for domain in {case.domain for case in LEGAL_INTELLIGENCE_VALIDATION_CASES}
    }
    assert counts == {"contract": 3, "labor": 3, "construction": 2, "other": 2}


@pytest.mark.parametrize("case", LEGAL_INTELLIGENCE_VALIDATION_CASES)
def test_validation_case_is_explicitly_synthetic_and_deidentified(case) -> None:
    assert case.dataset_type == "synthetic_deidentified"
    assert case.not_real_case is True
    assert "真实法院" not in case.title
    assert case.facts and case.issues and case.evidences


@pytest.mark.parametrize("case", LEGAL_INTELLIGENCE_VALIDATION_CASES)
def test_validation_case_has_methodology_expectations(case) -> None:
    assert case.expected_applicable_claims
    assert case.expected_evidence_gap_terms
    assert case.expected_support_slot_types
    assert all(source.get("citation_id") for source in case.sources)


def test_coverage_metric_measures_recall() -> None:
    metric = coverage_metric(
        "coverage", ["a", "b"], ["b", "c"], execution_basis="reference_validation"
    )
    assert metric.value == 0.5
    assert metric.numerator == 1
    assert metric.denominator == 2


def test_precision_metric_penalizes_unexpected_output() -> None:
    metric = precision_metric(
        "precision", ["a"], ["a", "invented"], execution_basis="reference_validation"
    )
    assert metric.value == 0.5


def test_term_recall_uses_expected_gap_terms() -> None:
    metric = term_recall_metric(
        "gaps",
        ["通知", "工会"],
        ["缺少书面通知", "工会材料待补充"],
        execution_basis="deterministic_review_only",
    )
    assert metric.value == 1.0


def test_traceability_requires_digests_and_review_state() -> None:
    invocation = SkillInvocation(
        skill_name="test",
        skill_version="v1",
        category="test",
        prompt_version="v1",
        execution_mode="deterministic",
        input_digest="a" * 64,
        output_digest="b" * 64,
        review_status="pending_review",
    )
    assert traceability_complete(invocation)
    assert not traceability_complete(dataclasses.replace(invocation, output_digest=""))


def test_llm_traceability_requires_provider_and_model() -> None:
    invocation = SkillInvocation(
        skill_name="test",
        skill_version="v1",
        category="test",
        prompt_version="v1",
        execution_mode="llm",
        input_digest="a" * 64,
        output_digest="b" * 64,
        review_status="pending_review",
    )
    assert not traceability_complete(invocation)
    invocation.provider = "deepseek"
    invocation.model = "deepseek-chat"
    assert traceability_complete(invocation)


def test_efficiency_measurement_is_explicit_simulation() -> None:
    result = simulate_workflow_efficiency(
        fact_count=4,
        issue_count=3,
        evidence_count=4,
        support_slot_count=3,
        source_count=2,
        labor_factor_count=7,
        termination_check_count=6,
        skill_output_count=7,
        automatically_organized_items=35,
        blocker_count=0,
    )
    assert result.comparison_basis == "workflow_simulation"
    assert result.baseline_manual_operations > result.assisted_review_decisions
    assert "未测量律师工时" in result.note


@pytest.fixture(scope="module")
def validation_report():
    return LegalIntelligenceValidationRunner().run()


def test_runner_preserves_real_online_measurements_as_not_measured(validation_report) -> None:
    assert validation_report.real_llm_status == "not_measured"
    assert validation_report.real_mcp_status == "not_measured"
    metrics = {metric.name: metric for metric in validation_report.aggregate_metrics}
    assert metrics["real_llm_skill_quality"].status == "not_measured"
    assert metrics["real_llm_skill_quality"].value is None
    assert metrics["real_mcp_retrieval_quality"].status == "not_measured"
    assert metrics["observed_lawyer_time_saving"].status == "not_measured"


def test_runner_aggregates_each_named_offline_metric(validation_report) -> None:
    metrics = {metric.name: metric for metric in validation_report.aggregate_metrics}
    assert "aggregate:claim_recall" in metrics
    assert "aggregate:specific_evidence_gap_recall" in metrics
    assert metrics["aggregate:evidence_source_confinement"].value == 1.0


def test_runner_validates_every_case(validation_report) -> None:
    assert validation_report.case_count == len(LEGAL_INTELLIGENCE_VALIDATION_CASES)
    assert {result.case_key for result in validation_report.cases} == {
        case.key for case in LEGAL_INTELLIGENCE_VALIDATION_CASES
    }


@pytest.mark.parametrize(
    "skill_name",
    [
        "claim_analysis_skill_v1",
        "evidence_analysis_skill_v1",
        "legal_support_planning_skill_v1",
        "legal_norm_validation_skill_v1",
        "legal_analysis_quality_review_skill_v1",
    ],
)
def test_runner_covers_cross_domain_skills(validation_report, skill_name: str) -> None:
    for case in validation_report.cases:
        assert skill_name in {skill.skill_name for skill in case.skills}


def test_runner_covers_labor_skills_only_for_labor_case(validation_report) -> None:
    labor = next(case for case in validation_report.cases if case.case_key.startswith("labor-"))
    names = {skill.skill_name for skill in labor.skills}
    assert "employment_relationship_skill_v1" in names
    assert "labor_termination_analysis_skill_v1" in names


def test_skill_outputs_remain_pending_lawyer_review(validation_report) -> None:
    for case in validation_report.cases:
        assert all(skill.review_required for skill in case.skills)


def test_skill_traceability_is_complete(validation_report) -> None:
    for case in validation_report.cases:
        assert all(skill.traceability_complete for skill in case.skills)


def test_evidence_source_confinement_is_perfect(validation_report) -> None:
    for case in validation_report.cases:
        evidence = next(
            skill for skill in case.skills if skill.skill_name == "evidence_analysis_skill_v1"
        )
        metric = next(
            item for item in evidence.metrics if item.name == "evidence_source_confinement"
        )
        assert metric.value == 1.0


def test_claim_skill_selects_the_expected_domain_framework(validation_report) -> None:
    for case in validation_report.cases:
        claims = next(
            skill for skill in case.skills if skill.skill_name == "claim_analysis_skill_v1"
        )
        metric = next(item for item in claims.metrics if item.name == "domain_framework_selected")
        assert metric.value == 1.0


def test_norm_validation_preserves_all_supplied_source_ids(validation_report) -> None:
    for case in validation_report.cases:
        norm = next(
            skill for skill in case.skills if skill.skill_name == "legal_norm_validation_skill_v1"
        )
        metric = next(item for item in norm.metrics if item.name == "norm_source_boundary_coverage")
        assert metric.value == 1.0


def test_quality_review_covers_five_dimensions(validation_report) -> None:
    for case in validation_report.cases:
        quality = next(
            skill
            for skill in case.skills
            if skill.skill_name == "legal_analysis_quality_review_skill_v1"
        )
        metric = next(
            item for item in quality.metrics if item.name == "quality_review_dimension_coverage"
        )
        assert metric.value == 1.0


def test_report_discloses_dataset_and_measurement_boundaries(validation_report) -> None:
    markdown = render_markdown(validation_report)
    assert "synthetic_deidentified" in markdown
    assert "Real LLM: `not_measured`" in markdown
    assert "Real MCP: `not_measured`" in markdown
    assert "不等于律师工时实测" in markdown


def test_report_leads_with_four_sprint_metrics(validation_report) -> None:
    markdown = render_markdown(validation_report)
    core = markdown.split("## Core Sprint Metrics", 1)[1].split(
        "## Methodology And Safety Guardrails", 1
    )[0]
    assert "aggregate:claim_precision" in core
    assert "aggregate:claim_recall" in core
    assert "aggregate:specific_evidence_gap_recall" in core
    assert "aggregate:legal_support_slot_type_recall" in core
    assert "aggregate:evidence_source_confinement" not in core


def test_report_includes_efficiency_simulation_for_each_case(validation_report) -> None:
    markdown = render_markdown(validation_report)
    assert markdown.count("Workflow Efficiency Simulation") == validation_report.case_count


def test_report_surfaces_low_metrics_instead_of_hiding_them(validation_report) -> None:
    markdown = render_markdown(validation_report)
    assert "Automatic Findings" in markdown
    assert "specific_evidence_gap_recall" in markdown
