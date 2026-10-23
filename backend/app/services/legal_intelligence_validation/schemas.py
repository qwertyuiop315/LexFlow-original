from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


MeasurementStatus = Literal["measured", "not_measured", "failed"]
ExecutionBasis = Literal[
    "reference_validation",
    "deterministic_review_only",
    "real_llm",
]


@dataclass(frozen=True)
class ValidationCase:
    key: str
    title: str
    domain: str
    case_type: str
    request_goal: str
    facts: tuple[str, ...]
    issues: tuple[str, ...]
    evidences: tuple[str, ...]
    expected_applicable_claims: tuple[str, ...]
    expected_evidence_gap_terms: tuple[str, ...]
    expected_support_slot_types: tuple[str, ...]
    sources: tuple[dict[str, Any], ...]
    case_date: str = ""
    territory: str = ""
    subject: str = ""
    procedure_stage: str = ""
    expected_norm_risk_terms: tuple[str, ...] = ()
    expected_labor_factor_names: tuple[str, ...] = ()
    expected_termination_check_names: tuple[str, ...] = ()
    analysis_draft: str = ""
    analysis_sources: tuple[str, ...] = ()
    analysis_evidence_gaps: tuple[str, ...] = ()
    dataset_type: Literal["synthetic_deidentified"] = "synthetic_deidentified"
    not_real_case: Literal[True] = True


@dataclass(frozen=True)
class MetricResult:
    name: str
    status: MeasurementStatus
    value: float | None
    numerator: int = 0
    denominator: int = 0
    execution_basis: ExecutionBasis | None = None
    note: str = ""


@dataclass(frozen=True)
class SkillValidationResult:
    skill_name: str
    status: MeasurementStatus
    execution_basis: ExecutionBasis
    metrics: tuple[MetricResult, ...]
    traceability_complete: bool
    review_required: bool
    findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class EfficiencyMeasurement:
    comparison_basis: Literal["workflow_simulation"]
    baseline_manual_operations: int
    assisted_review_decisions: int
    automatically_organized_items: int
    manual_intervention_ratio: float
    workflow_blocker_count: int
    return_step_count: int
    note: str


@dataclass(frozen=True)
class CaseValidationResult:
    case_key: str
    skills: tuple[SkillValidationResult, ...]
    efficiency: EfficiencyMeasurement


@dataclass(frozen=True)
class LegalIntelligenceValidationReport:
    validation_version: Literal["legal-intelligence-validation.v1"]
    dataset_type: Literal["synthetic_deidentified"]
    case_count: int
    cases: tuple[CaseValidationResult, ...]
    aggregate_metrics: tuple[MetricResult, ...]
    real_llm_status: Literal["not_measured", "measured"]
    real_mcp_status: Literal["not_measured", "measured"]
    limitations: tuple[str, ...] = field(default_factory=tuple)
