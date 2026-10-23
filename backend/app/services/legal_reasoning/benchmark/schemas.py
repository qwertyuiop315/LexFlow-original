from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


BenchmarkCategory = Literal["sale", "construction", "technical_service", "termination"]
MeasurementStatus = Literal["measured", "not_measured", "infrastructure_failed"]
ProviderFailureCategory = Literal[
    "configuration",
    "dns_resolution",
    "connection",
    "tls",
    "timeout",
    "authentication",
    "authorization",
    "rate_limit",
    "provider_5xx",
    "provider_http",
    "response_size",
    "response_decode",
    "response_schema",
    "response_reference",
    "framework_validation",
    "unknown_infrastructure",
    "unknown_model_output",
]


class ExecutionEnvironmentFingerprint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fingerprint_version: Literal["contract-reasoning-environment.v1"] = "contract-reasoning-environment.v1"
    fingerprint_sha256: str = Field(min_length=64, max_length=64)
    python_implementation: str
    python_version: str
    operating_system: str
    operating_system_release: str
    machine: str
    pydantic_version: str
    provider: str
    model: Optional[str]
    prompt_version: Optional[str]
    case_count: int = Field(ge=0)
    case_set_sha256: str = Field(min_length=64, max_length=64)


class ExpectedFactLink(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_type: str
    element_key: str
    fact_index: int = Field(ge=0)


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    title: str
    category: BenchmarkCategory
    case_type: str
    claims: str
    defenses: str
    procedural_posture: str
    facts: tuple[str, ...] = Field(min_length=2)
    expected_classification: str = "CONTRACT_BREACH_DISPUTE"
    expected_claim_types: tuple[str, ...]
    expected_fact_links: tuple[ExpectedFactLink, ...]
    expected_issue_concepts: tuple[str, ...]


class BenchmarkScore(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_key: str
    category: BenchmarkCategory
    provider: str
    model: Optional[str]
    prompt_version: Optional[str]
    valid: bool
    error_code: Optional[str] = None
    failure_category: Optional[ProviderFailureCategory] = None
    error_details: dict[str, Any] = Field(default_factory=dict)
    expected_claim_types: tuple[str, ...] = ()
    predicted_claim_types: tuple[str, ...] = ()
    element_completeness_by_claim: dict[str, float] = Field(default_factory=dict)
    fact_match_f1_by_claim: dict[str, float] = Field(default_factory=dict)
    classification_accuracy: float = Field(ge=0, le=1)
    claim_precision: float = Field(ge=0, le=1)
    claim_recall: float = Field(ge=0, le=1)
    claim_f1: float = Field(ge=0, le=1)
    element_completeness: float = Field(ge=0, le=1)
    fact_match_precision: float = Field(ge=0, le=1)
    fact_match_recall: float = Field(ge=0, le=1)
    fact_match_f1: float = Field(ge=0, le=1)
    issue_quality: float = Field(ge=0, le=1)
    lawyer_modification_rate_proxy: float = Field(ge=0, le=1)
    latency_ms: int = Field(ge=0)


class BenchmarkAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_count: int
    valid_case_count: int
    classification_accuracy: float
    claim_f1: float
    element_completeness: float
    fact_match_f1: float
    issue_quality: float
    lawyer_modification_rate_proxy: float


class BenchmarkClaimAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expected_case_count: int
    predicted_case_count: int
    matched_case_count: int
    precision: float
    recall: float
    f1: float
    element_completeness: float
    fact_match_f1: float


class BenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    benchmark_version: Literal["contract-reasoning-benchmark.v1"] = "contract-reasoning-benchmark.v1"
    provider: str
    model: Optional[str]
    prompt_version: Optional[str]
    execution_mode: Literal["real_provider", "mock_transport", "reference_validation"]
    measurement_status: MeasurementStatus
    structural_validity_status: MeasurementStatus
    quality_metrics_status: MeasurementStatus
    environment_fingerprint: ExecutionEnvironmentFingerprint
    scores: tuple[BenchmarkScore, ...]
    overall: BenchmarkAggregate
    by_category: dict[str, BenchmarkAggregate]
    by_claim_type: dict[str, BenchmarkClaimAggregate]
    limitations: tuple[str, ...]
