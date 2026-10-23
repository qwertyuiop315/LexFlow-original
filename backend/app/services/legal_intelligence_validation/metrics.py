from __future__ import annotations

from collections.abc import Iterable

from .schemas import EfficiencyMeasurement, MetricResult


def coverage_metric(
    name: str,
    expected: Iterable[str],
    actual: Iterable[str],
    *,
    execution_basis: str,
    note: str = "",
) -> MetricResult:
    expected_set = {str(item) for item in expected}
    actual_set = {str(item) for item in actual}
    hits = len(expected_set & actual_set)
    denominator = len(expected_set)
    value = hits / denominator if denominator else 1.0
    return MetricResult(
        name=name,
        status="measured",
        value=value,
        numerator=hits,
        denominator=denominator,
        execution_basis=execution_basis,
        note=note,
    )


def precision_metric(
    name: str,
    expected: Iterable[str],
    actual: Iterable[str],
    *,
    execution_basis: str,
    note: str = "",
) -> MetricResult:
    expected_set = {str(item) for item in expected}
    actual_set = {str(item) for item in actual}
    hits = len(expected_set & actual_set)
    denominator = len(actual_set)
    value = hits / denominator if denominator else (1.0 if not expected_set else 0.0)
    return MetricResult(
        name=name,
        status="measured",
        value=value,
        numerator=hits,
        denominator=denominator,
        execution_basis=execution_basis,
        note=note,
    )


def term_recall_metric(
    name: str,
    expected_terms: Iterable[str],
    texts: Iterable[str],
    *,
    execution_basis: str,
) -> MetricResult:
    combined = " ".join(str(item) for item in texts)
    expected = tuple(expected_terms)
    hits = sum(term in combined for term in expected)
    return MetricResult(
        name=name,
        status="measured",
        value=hits / len(expected) if expected else 1.0,
        numerator=hits,
        denominator=len(expected),
        execution_basis=execution_basis,
    )


def traceability_complete(invocation) -> bool:
    base_fields = (
        invocation.skill_name,
        invocation.skill_version,
        invocation.prompt_version,
        invocation.execution_mode,
        invocation.input_digest,
        invocation.output_digest,
        invocation.review_status,
    )
    if not all(base_fields):
        return False
    if invocation.execution_mode == "llm":
        return bool(invocation.provider and invocation.model)
    return invocation.review_status in {"pending_review", "blocked", "unavailable"}


def simulate_workflow_efficiency(
    *,
    fact_count: int,
    issue_count: int,
    evidence_count: int,
    support_slot_count: int,
    source_count: int,
    labor_factor_count: int,
    termination_check_count: int,
    skill_output_count: int,
    automatically_organized_items: int,
    blocker_count: int,
) -> EfficiencyMeasurement:
    # Baseline operations model manual construction/checking of each legal
    # methodology item. Assisted operations model one review decision per
    # grouped Skill result plus explicit blockers. This is a workflow
    # simulation, not observed lawyer time or a productivity claim.
    baseline = (
        6  # six claim categories
        + fact_count * max(1, evidence_count)
        + issue_count * max(1, support_slot_count)
        + source_count * 4  # temporal/territorial/subject/procedure
        + labor_factor_count
        + termination_check_count
        + 5  # quality review dimensions
    )
    assisted = skill_output_count + blocker_count
    return EfficiencyMeasurement(
        comparison_basis="workflow_simulation",
        baseline_manual_operations=baseline,
        assisted_review_decisions=assisted,
        automatically_organized_items=automatically_organized_items,
        manual_intervention_ratio=assisted / baseline if baseline else 0.0,
        workflow_blocker_count=blocker_count,
        return_step_count=0,
        note=(
            "由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。"
        ),
    )
