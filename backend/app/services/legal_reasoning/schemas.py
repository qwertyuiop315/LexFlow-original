from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


ClaimType = Literal[
    "PAYMENT_OBLIGATION",
    "SPECIFIC_PERFORMANCE",
    "BREACH_DAMAGES",
    "LIQUIDATED_DAMAGES",
    "TERMINATION_FOR_BREACH",
    "RESTITUTION_AFTER_TERMINATION",
]
ElementType = Literal[
    "right_creation",
    "right_obstruction",
    "right_extinction",
    "defense",
    "remedy",
    "procedure",
]
FactStatus = Literal["supported", "contradicted", "disputed", "missing", "unknown"]
ElementAssessment = Literal["satisfied", "not_satisfied", "uncertain", "not_applicable"]
FactRelationType = Literal["supports", "contradicts", "context"]
IssueNodeType = Literal["claim", "threshold", "element", "defense", "remedy", "procedure"]
ReviewStatus = Literal["pending", "adopted", "rejected", "modified"]
REASONING_DTO_VERSION = "legal-reasoning.dto.v1"


class ReasoningInputFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int = Field(gt=0)
    content: str = Field(min_length=1, max_length=12000)
    fact_version: int = Field(gt=0)
    content_hash: str = Field(min_length=64, max_length=64)


class ReasoningInputContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: int = Field(gt=0)
    case_type: str = Field(min_length=1, max_length=80)
    claims: str = Field(default="", max_length=12000)
    defenses: str = Field(default="", max_length=12000)
    procedural_posture: str = Field(default="", max_length=255)
    facts: list[ReasoningInputFact] = Field(min_length=1, max_length=500)
    fact_version: int = Field(gt=0)
    redaction_digest: Optional[str] = Field(default=None, min_length=64, max_length=64)


class CaseClassificationCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    classification_code: str = Field(min_length=1, max_length=120)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    rationale: str = Field(min_length=1, max_length=2000)


class ReasoningFactReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: int = Field(gt=0)
    fact_version: int = Field(gt=0)
    fact_content_hash: str = Field(min_length=64, max_length=64)


class ReasoningFactLinkCandidate(ReasoningFactReference):
    claim_key: str = Field(min_length=1, max_length=120)
    element_key: str = Field(min_length=1, max_length=120)
    relation_type: FactRelationType
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    rationale: Optional[str] = Field(default=None, max_length=2000)


class ReasoningElementCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    element_key: str = Field(min_length=1, max_length=120)
    element_type: ElementType
    template_version: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=255)
    legal_question: str = Field(min_length=1, max_length=2000)
    burden_party: Optional[str] = Field(default=None, max_length=120)
    fact_status: FactStatus = "unknown"
    assessment: ElementAssessment = "uncertain"
    reasoning: Optional[str] = Field(default=None, max_length=4000)
    evidence_need: Optional[str] = Field(default=None, max_length=2000)
    research_question: Optional[str] = Field(default=None, max_length=2000)
    review_status: ReviewStatus = "pending"
    sort_order: int = Field(default=0, ge=0)


class ReasoningClaimCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_key: str = Field(min_length=1, max_length=120)
    claimant_role: Optional[str] = Field(default=None, max_length=120)
    respondent_role: Optional[str] = Field(default=None, max_length=120)
    claim_type: ClaimType
    relief_type: Optional[str] = Field(default=None, max_length=80)
    requested_relief: Optional[str] = Field(default=None, max_length=2000)
    amount_text: Optional[str] = Field(default=None, max_length=120)
    currency: Optional[str] = Field(default=None, max_length=12)
    contract_relationship: Optional[str] = Field(default=None, max_length=255)
    legal_basis_hypothesis: Optional[str] = Field(default=None, max_length=2000)
    source_intake_field: Optional[str] = Field(default=None, max_length=80)
    priority: Literal["high", "medium", "low"] = "medium"
    review_status: ReviewStatus = "pending"
    sort_order: int = Field(default=0, ge=0)
    elements: list[ReasoningElementCandidate] = Field(min_length=1, max_length=24)


class ReasoningIssueNodeCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_key: str = Field(min_length=1, max_length=120)
    parent_node_key: Optional[str] = Field(default=None, max_length=120)
    claim_key: str = Field(min_length=1, max_length=120)
    element_key: Optional[str] = Field(default=None, max_length=120)
    node_type: IssueNodeType
    title: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=4000)
    issue_type: str = Field(min_length=1, max_length=80)
    importance: Literal["高", "中", "低"] = "中"
    review_status: ReviewStatus = "pending"
    sort_order: int = Field(default=0, ge=0)


class ContractReasoningCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    framework_code: str = Field(min_length=1, max_length=120)
    methodology_version: str = Field(min_length=1, max_length=80)
    classification: CaseClassificationCandidate
    claims: list[ReasoningClaimCandidate] = Field(min_length=1, max_length=12)
    fact_links: list[ReasoningFactLinkCandidate] = Field(default_factory=list, max_length=240)
    issue_nodes: list[ReasoningIssueNodeCandidate] = Field(min_length=1, max_length=120)


class ReasoningValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    path: str
    message: str


class ReasoningValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    errors: list[ReasoningValidationIssue] = Field(default_factory=list)


class _ReasoningReviewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one review field must be supplied.")
        return self


class ReasoningClaimReviewPatch(_ReasoningReviewPatch):
    claimant_role: Optional[str] = Field(default=None, max_length=120)
    respondent_role: Optional[str] = Field(default=None, max_length=120)
    relief_type: Optional[str] = Field(default=None, max_length=80)
    requested_relief: Optional[str] = Field(default=None, max_length=2000)
    amount_text: Optional[str] = Field(default=None, max_length=120)
    currency: Optional[str] = Field(default=None, max_length=12)
    contract_relationship: Optional[str] = Field(default=None, max_length=255)
    legal_basis_hypothesis: Optional[str] = Field(default=None, max_length=2000)
    priority: Optional[Literal["high", "medium", "low"]] = None
    review_status: Optional[Literal["adopted", "rejected", "modified"]] = None


class ReasoningElementReviewPatch(_ReasoningReviewPatch):
    burden_party: Optional[str] = Field(default=None, max_length=120)
    fact_status: Optional[FactStatus] = None
    assessment: Optional[ElementAssessment] = None
    reasoning: Optional[str] = Field(default=None, max_length=4000)
    evidence_need: Optional[str] = Field(default=None, max_length=2000)
    research_question: Optional[str] = Field(default=None, max_length=2000)
    review_status: Optional[Literal["adopted", "rejected", "modified"]] = None


class ReasoningIssueNodeReviewPatch(_ReasoningReviewPatch):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=4000)
    issue_type: Optional[str] = Field(default=None, min_length=1, max_length=80)
    importance: Optional[Literal["critical", "major", "minor"]] = None
    review_status: Optional[Literal["adopted", "rejected", "modified"]] = None


class AnalysisClaimContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: int = Field(gt=0)
    claim_key: str
    claim_type: ClaimType
    claimant_role: Optional[str] = None
    respondent_role: Optional[str] = None
    relief_type: Optional[str] = None
    requested_relief: Optional[str] = None
    amount_text: Optional[str] = None
    currency: Optional[str] = None
    contract_relationship: Optional[str] = None
    legal_basis_hypothesis: Optional[str] = None
    priority: Literal["high", "medium", "low"]
    review_status: Literal["adopted"]
    human_revision: Optional[dict[str, Any]] = None


class AnalysisElementContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    element_id: int = Field(gt=0)
    element_key: str
    element_type: ElementType
    name: str
    legal_question: str
    burden_party: Optional[str] = None
    fact_status: FactStatus
    assessment: ElementAssessment
    reasoning: Optional[str] = None
    evidence_need: Optional[str] = None
    research_question: Optional[str] = None
    review_status: Literal["adopted"]
    human_revision: Optional[dict[str, Any]] = None


class AnalysisFactLinkContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_id: int = Field(gt=0)
    fact_id: int = Field(gt=0)
    fact_version: int = Field(gt=0)
    fact_content_hash: str = Field(min_length=64, max_length=64)
    element_key: str
    relation_type: FactRelationType
    rationale: Optional[str] = None


class AnalysisIssueNodeContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: int = Field(gt=0)
    projected_case_issue_id: int = Field(gt=0)
    node_key: str
    node_type: IssueNodeType
    title: str
    description: Optional[str] = None
    issue_type: str
    importance: Literal["critical", "major"]
    review_status: Literal["adopted"]
    human_revision: Optional[dict[str, Any]] = None


class AnalysisContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: int = Field(gt=0)
    snapshot_id: int = Field(gt=0)
    adopted_version: int = Field(gt=0)
    framework_code: str
    methodology_version: str
    input_hash: str = Field(min_length=64, max_length=64)
    output_digest: str = Field(min_length=64, max_length=64)
    projection_digest: str = Field(min_length=64, max_length=64)
    claim: AnalysisClaimContext
    elements: list[AnalysisElementContext]
    fact_links: list[AnalysisFactLinkContext]
    defenses: str
    adopted_issue_nodes: list[AnalysisIssueNodeContext]
    context_digest: str = Field(min_length=64, max_length=64)


class ReasoningSnapshotDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    case_id: int
    generation_version: int
    adopted_version: Optional[int] = None
    status: Literal["draft", "awaiting_review", "adopted", "stale", "superseded", "failed", "cancelled"]
    phase: Literal["classifying", "claims", "elements", "issues", "awaiting_review", "adopted", "failed", "stale"]
    framework_code: str
    methodology_version: str
    material_version: int
    fact_version: int
    input_hash: str
    output_digest: Optional[str] = None
    projection_digest: Optional[str] = None
    stale: bool
    stale_reason: Optional[str] = None
    created_at: datetime
    adopted_at: Optional[datetime] = None
    claim_count: Optional[int] = None
    element_count: Optional[int] = None
    issue_node_count: Optional[int] = None


class ReasoningClaimViewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_key: str
    claimant_role: Optional[str] = None
    respondent_role: Optional[str] = None
    claim_type: ClaimType
    relief_type: Optional[str] = None
    requested_relief: Optional[str] = None
    amount_text: Optional[str] = None
    currency: Optional[str] = None
    contract_relationship: Optional[str] = None
    legal_basis_hypothesis: Optional[str] = None
    priority: Literal["high", "medium", "low"]
    review_status: ReviewStatus


class ReasoningElementViewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    element_key: str
    element_type: ElementType
    template_version: str
    name: str
    legal_question: str
    burden_party: Optional[str] = None
    fact_status: FactStatus
    assessment: ElementAssessment
    reasoning: Optional[str] = None
    evidence_need: Optional[str] = None
    research_question: Optional[str] = None
    review_status: ReviewStatus


class ReasoningIssueNodeViewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_key: str
    node_type: IssueNodeType
    title: str
    description: Optional[str] = None
    issue_type: str
    importance: Literal["critical", "major", "minor"]
    review_status: ReviewStatus


class ReasoningClaimWorkspaceDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    snapshot_id: int
    ai_original: ReasoningClaimViewValue
    human_revision: Optional[dict[str, Any]] = None
    effective: ReasoningClaimViewValue


class ReasoningElementWorkspaceDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    snapshot_id: int
    claim_id: int
    ai_original: ReasoningElementViewValue
    human_revision: Optional[dict[str, Any]] = None
    effective: ReasoningElementViewValue


class ReasoningIssueNodeWorkspaceDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    snapshot_id: int
    claim_id: int
    element_id: Optional[int] = None
    parent_node_id: Optional[int] = None
    projected_case_issue_id: Optional[int] = None
    ai_original: ReasoningIssueNodeViewValue
    human_revision: Optional[dict[str, Any]] = None
    effective: ReasoningIssueNodeViewValue


class ReasoningWorkspaceDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["legal-reasoning.dto.v1"] = REASONING_DTO_VERSION
    case_id: int
    active_snapshot: Optional[ReasoningSnapshotDTO] = None
    snapshots: list[ReasoningSnapshotDTO]
    claims: list[ReasoningClaimWorkspaceDTO]
    elements: list[ReasoningElementWorkspaceDTO]
    issue_nodes: list[ReasoningIssueNodeWorkspaceDTO]


class ReasoningAdoptionResultDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["legal-reasoning.dto.v1"] = REASONING_DTO_VERSION
    snapshot_id: int
    generation_version: int
    adopted_version: int
    old_issue_version: int
    new_issue_version: int
    case_issue_ids: list[int]
    projection_digest: str = Field(min_length=64, max_length=64)
    reviewer: Optional[str] = None
    status: Literal["adopted"]
    phase: Literal["adopted"]
