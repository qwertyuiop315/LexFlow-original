from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class CaseCreate(BaseModel):
    title: str
    claimant: str
    employer: str
    workflow_mode: Literal["standard", "ai_case"] = "standard"
    summary: str = ""
    raw_facts: str = ""
    claims: str = ""
    defenses: str = ""
    procedural_posture: str = ""
    claim_amount: str = ""
    case_no: str = ""
    case_type: str = "劳动仲裁"
    stage: str = "材料收集"
    handler: str = ""
    next_follow_up_at: str = ""
    next_action: str = ""


class AICaseCreate(BaseModel):
    title: str
    claimant: str = "待识别"
    employer: str = "待识别"
    fact_text: str = ""
    case_type: str = "劳动争议"
    claims: str = ""
    defenses: str = ""
    procedural_posture: str = ""


class CaseManagementUpdate(BaseModel):
    case_no: Optional[str] = None
    case_type: Optional[str] = None
    stage: Optional[str] = None
    handler: Optional[str] = None
    next_follow_up_at: Optional[str] = None
    next_action: Optional[str] = None
    raw_facts: Optional[str] = None
    claims: Optional[str] = None
    defenses: Optional[str] = None
    procedural_posture: Optional[str] = None


class WorkRecordCreate(BaseModel):
    content: str
    record_type: str = "工作记录"


class TodoCreate(BaseModel):
    title: str
    due_date: str = ""
    priority: str = "普通"


class TodoUpdate(BaseModel):
    completed: bool


class FollowUpCreate(BaseModel):
    progress: str
    next_action: str = ""
    follow_up_at: str = ""
    stage: str = ""


class TraceCreate(BaseModel):
    ai_output_id: Optional[int] = None
    ai_suggestion: str
    human_revision: str
    revision_reason: str
    tags: list[str] = []


class FactReview(BaseModel):
    action: str
    human_fact: str = ""
    reason: str


class BatchReview(BaseModel):
    reason: str = "人工复核 AI 建议后批量确认，后续按需逐项修订。"


class FactPublishRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class FactPublishOut(BaseModel):
    case_id: int
    old_version: int
    new_version: int
    material_version: int
    fact_ids: list[int] = Field(default_factory=list)
    replayed: bool = False


class IssueCreate(BaseModel):
    title: str
    description: str = ""
    analysis_hint: str = ""
    importance: str = "中"
    issue_type: str = "一般法律争点"
    elements: list[str] = Field(default_factory=list, max_length=8)
    burden_of_proof: list[str] = Field(default_factory=list, max_length=8)
    related_facts: list[str] = []
    related_fact_ids: list[str] = []
    reason: str


class IssueUpdate(BaseModel):
    title: str
    description: str = ""
    analysis_hint: str = ""
    status: str = "人工确认"
    importance: str = "中"
    issue_type: str = "一般法律争点"
    elements: list[str] = Field(default_factory=list, max_length=8)
    burden_of_proof: list[str] = Field(default_factory=list, max_length=8)
    related_facts: list[str] = []
    related_fact_ids: list[str] = []
    reason: str


class IssueAction(BaseModel):
    action: str
    reason: str


class IssuePublishRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class IssuePublishOut(BaseModel):
    case_id: int
    old_version: int
    new_version: int
    fact_version: int
    issue_ids: list[int] = Field(default_factory=list)
    replayed: bool = False


class CasePermanentDeleteRequest(BaseModel):
    confirmation_title: str = Field(min_length=1)
    operation_id: str = Field(min_length=1)


class CaseLifecycleOut(BaseModel):
    case_id: int
    status: str
    deleted_at: Optional[datetime] = None
    replayed: bool = False


class AnalysisPublishRequest(BaseModel):
    analysis_ids: list[int] = Field(min_length=1)
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class AnalysisPublishOut(BaseModel):
    case_id: int
    old_version: int
    new_version: int
    analysis_digest: str
    analysis_ids: list[int] = Field(default_factory=list)
    replayed: bool = False


class AnalysisDeliveryRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ReportPublishRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ReportPublishOut(BaseModel):
    case_id: int
    report_id: int
    old_version: int
    new_version: int
    report_digest: str
    analysis_version: int
    analysis_digest: str
    analysis_ids: list[int] = Field(default_factory=list)
    replayed: bool = False


class LegalResearchGenerateRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(default="生成争点级法律检索条件。", min_length=1)
    effective_at: Optional[date] = None


class LegalResearchOperationRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class LegalSupportSlotInput(BaseModel):
    slot_key: str = Field(min_length=3, max_length=80, pattern=r"^[a-z][a-z0-9_]+$")
    type: Literal["claim_basis", "element", "exception_defense", "procedure", "burden_of_proof", "remedy", "calculation"]
    title: str = Field(min_length=1, max_length=255)
    required: bool
    question: str = Field(min_length=1, max_length=1000)
    suggested_terms: list[str] = Field(default_factory=list, max_length=8)
    rationale: str = Field(default="", max_length=1000)
    waived: bool = False
    waiver_reason: Optional[str] = Field(default=None, max_length=1000)


class LegalSupportPlanReviewRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    review_reason: str = Field(min_length=1, max_length=1000)
    reviewer: str = Field(default="承办律师", min_length=1, max_length=120)
    support_requirement: Optional[Literal["required", "contextual", "not_required"]] = None
    reason: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    slots: Optional[list[LegalSupportSlotInput]] = Field(default=None, max_length=8)


class LegalResearchQueryUpdate(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    jurisdiction: Optional[Literal["CN_MAINLAND"]] = None
    case_type: Optional[str] = Field(default=None, min_length=1, max_length=120)
    issue_title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    abstract_facts: Optional[list[str]] = Field(default=None, max_length=20)
    key_dates: Optional[list[str]] = Field(default=None, max_length=20)
    necessary_amounts: Optional[list[str]] = Field(default=None, max_length=10)
    legal_relationships: Optional[list[str]] = Field(default=None, max_length=10)
    confirmed_terms: Optional[list[str]] = Field(default=None, max_length=12)
    document_types: Optional[list[Literal["LAW", "ADMINISTRATIVE_REGULATION", "JUDICIAL_INTERPRETATION", "LOCAL_REGULATION"]]] = Field(default=None, max_length=4)
    effective_at: Optional[date] = None


class LegalResearchCitationDecision(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    selection_status: Literal["adopted", "rejected"]
    selected_excerpt: Optional[str] = Field(default=None, max_length=4000)
    acknowledge_warning: bool = False


class LegalResearchPublishRequest(BaseModel):
    run_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class LegalResearchRankRequest(BaseModel):
    query_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)


class LegalResearchPrepareDraftRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(default="自动生成检索条件、执行 MCP 检索并形成 AI 推荐草稿。", min_length=1)
    force: bool = False


class LegalResearchConfirmDraftRequest(BaseModel):
    run_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=1000)
    adopted_citation_ids: list[int] = Field(default_factory=list, max_length=200)
    acknowledge_warning_citation_ids: list[int] = Field(default_factory=list, max_length=200)


class LegalSourceOut(BaseModel):
    id: int
    case_id: int
    provider: str
    provider_record_id: str
    title: str
    document_type: str
    issuing_authority: Optional[str] = None
    jurisdiction: str
    article_number: Optional[str] = None
    article_text: Optional[str] = None
    provider_summary: Optional[str] = None
    promulgation_date: Optional[date] = None
    effective_date: Optional[date] = None
    expiry_date: Optional[date] = None
    status: str
    version_label: Optional[str] = None
    source_url: Optional[str] = None
    retrieved_at: datetime
    source_identity_hash: str
    content_hash: str
    raw_response_reference: Optional[str] = None
    validation_status: str
    validation_messages: list[str] = Field(default_factory=list)
    validated_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class IssueLegalCitationOut(BaseModel):
    id: int
    case_id: int
    query_id: int
    issue_id: Optional[int] = None
    source_record_id: int
    selection_status: str
    decision_reason: Optional[str] = None
    warning_acknowledged_at: Optional[datetime] = None
    citation_label: Optional[str] = None
    selected_excerpt: Optional[str] = None
    source_content_hash_snapshot: str
    validation_status_snapshot: str
    ai_rank: Optional[int] = None
    ai_relevance: Optional[str] = None
    ai_reasoning: Optional[str] = None
    ai_support_direction: Optional[str] = None
    ai_limitations: Optional[str] = None
    ai_related_fact_ids: list[int] = Field(default_factory=list)
    ai_recommendation_version: Optional[int] = None
    ai_recommendation_digest: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    source: LegalSourceOut


class LegalSupportSlotOut(BaseModel):
    id: int
    plan_id: int
    case_id: int
    issue_id: Optional[int] = None
    slot_key: str
    type: str
    title: str
    question: str
    required: bool
    suggested_terms: list[str] = Field(default_factory=list)
    rationale: Optional[str] = None
    waived: bool = False
    waiver_reason: Optional[str] = None
    sort_order: int
    coverage_status: str = "uncovered"
    adopted_citation_count: int = 0
    query_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class LegalSupportPlanOut(BaseModel):
    id: int
    run_id: int
    case_id: int
    issue_id: Optional[int] = None
    version: int
    support_requirement: str
    reason: str
    review_status: str
    review_reason: Optional[str] = None
    reviewed_by: Optional[str] = None
    skill_name: str
    skill_version: str
    prompt_version: str
    generation_mode: str
    input_digest: str
    output_digest: str
    confirmed_at: Optional[datetime] = None
    slots: list[LegalSupportSlotOut] = Field(default_factory=list)
    coverage_complete: bool = False
    coverage_summary: str = ""
    created_at: datetime
    updated_at: datetime


class LegalSearchQueryOut(BaseModel):
    id: int
    run_id: int
    case_id: int
    issue_id: Optional[int] = None
    issue_title_snapshot: str
    issue_version: int
    revision: int
    parent_query_id: Optional[int] = None
    support_slot_id: Optional[int] = None
    support_slot_key: Optional[str] = None
    support_slot_title: Optional[str] = None
    jurisdiction: str
    case_type: str
    issue_title: str
    abstract_facts: list[str] = Field(default_factory=list)
    key_dates: list[str] = Field(default_factory=list)
    necessary_amounts: list[str] = Field(default_factory=list)
    legal_relationships: list[str] = Field(default_factory=list)
    base_terms: list[str] = Field(default_factory=list)
    llm_suggested_terms: list[str] = Field(default_factory=list)
    confirmed_terms: list[str] = Field(default_factory=list)
    document_types: list[str] = Field(default_factory=list)
    effective_at: Optional[date] = None
    query_hash: str
    status: str
    phase: str
    ranking_status: str = "not_run"
    ranking_prompt_version: Optional[str] = None
    ranking_input_digest: Optional[str] = None
    ranking_output_digest: Optional[str] = None
    confirmed_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    citations: list[IssueLegalCitationOut] = Field(default_factory=list)


class LegalResearchRunOut(BaseModel):
    id: int
    case_id: int
    work_unit_id: Optional[int] = None
    generation_version: int
    published_version: Optional[int] = None
    status: str
    phase: str
    material_version: int
    fact_version: int
    issue_version: int
    effective_at: Optional[date] = None
    input_hash: str
    query_set_digest: Optional[str] = None
    stale_reason: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    published_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    support_plans: list[LegalSupportPlanOut] = Field(default_factory=list)
    queries: list[LegalSearchQueryOut] = Field(default_factory=list)


class LegalResearchWorkspaceOut(BaseModel):
    case_id: int
    active_run: Optional[LegalResearchRunOut] = None
    current_published_run: Optional[LegalResearchRunOut] = None
    runs: list[LegalResearchRunOut] = Field(default_factory=list)
    source_count: int = 0
    warning_count: int = 0
    stale: bool = False
    stale_reason: Optional[str] = None


class LegalResearchPublishOut(BaseModel):
    case_id: int
    run_id: int
    published_version: int
    research_digest: str
    replayed: bool = False


CaseRetrievalStatus = Literal[
    "draft",
    "awaiting_review",
    "running",
    "completed",
    "published",
    "failed",
    "stale",
    "cancelled",
]
CaseRetrievalPhase = Literal[
    "pending",
    "generating_query",
    "awaiting_review",
    "searching",
    "validating",
    "completed",
    "failed",
    "stale",
]
CaseQueryStatus = Literal["draft", "confirmed", "executed", "stale", "failed", "cancelled"]
CaseQueryResultStatus = Literal["pending", "results_available", "no_results", "failed"]
CaseSelectionStatus = Literal["pending", "adopted", "rejected"]
CaseLegalTreatment = Literal[
    "supporting",
    "adverse",
    "distinguished",
    "neutral",
    "mixed",
    "unknown",
]


class CaseRetrievalGenerateRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(default="生成争点级类案检索条件。", min_length=1)
    max_results: int = Field(default=10, ge=1, le=50)


class CaseRetrievalOperationRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CaseRetrievalRankRequest(BaseModel):
    query_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)


class CaseRetrievalPrepareDraftRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(default="自动生成类案检索条件、执行 MCP 检索并形成 AI 推荐草稿。", min_length=1)
    max_results: int = Field(default=10, ge=1, le=50)
    force: bool = False


class CaseRetrievalConfirmDraftRequest(BaseModel):
    run_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=1000)
    adopted_citation_ids: list[int] = Field(default_factory=list, max_length=200)
    legal_treatments: dict[int, CaseLegalTreatment] = Field(default_factory=dict)


class CaseRetrievalQueryUpdate(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    jurisdiction: Optional[str] = Field(default=None, max_length=80)
    case_type: Optional[str] = Field(default=None, max_length=120)
    cause_of_action: Optional[str] = Field(default=None, max_length=255)
    abstract_facts: Optional[list[str]] = Field(default=None, max_length=20)
    legal_relationships: Optional[list[str]] = Field(default=None, max_length=20)
    procedural_posture: Optional[str] = Field(default=None, max_length=255)
    court_levels: Optional[list[str]] = Field(default=None, max_length=10)
    date_range: Optional[dict[str, Any]] = None
    legal_anchor_citation_ids: Optional[list[int]] = Field(default=None, max_length=50)
    base_terms: Optional[list[str]] = Field(default=None, max_length=20)
    ai_suggested_terms: Optional[list[str]] = Field(default=None, max_length=20)
    confirmed_terms: Optional[list[str]] = Field(default=None, max_length=20)


class CaseCitationDecisionRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=500)
    selection_status: Literal["adopted", "rejected"]
    legal_treatment: CaseLegalTreatment
    selected_excerpt: Optional[str] = Field(default=None, max_length=4000)
    similarity_notes: Optional[str] = Field(default=None, max_length=4000)
    difference_notes: Optional[str] = Field(default=None, max_length=4000)
    applicability_limits: Optional[str] = Field(default=None, max_length=4000)


class CaseRetrievalPublishRequest(BaseModel):
    run_id: int = Field(gt=0)
    operation_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CaseComparisonGenerateRequest(BaseModel):
    operation_id: str = Field(min_length=1)
    reason: str = Field(default="生成可审查类案比较。", min_length=1)
    issue_ids: Optional[list[int]] = Field(default=None, max_length=100)


class CaseRetrievalRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    work_unit_id: Optional[int] = None
    generation_version: int
    published_version: Optional[int] = None
    status: CaseRetrievalStatus
    phase: CaseRetrievalPhase
    material_version: int
    fact_version: int
    issue_version: int
    redaction_digest: Optional[str] = None
    redaction_references: Any = Field(default_factory=list)
    legal_research_run_id: Optional[int] = None
    legal_research_published_version: Optional[int] = None
    legal_research_digest: Optional[str] = None
    input_hash: str
    query_set_digest: Optional[str] = None
    retrieval_digest: Optional[str] = None
    stale_reason: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    published_at: Optional[datetime] = None

class CaseSearchQueryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    case_id: int
    issue_id: int
    revision: int
    parent_query_id: Optional[int] = None
    jurisdiction: Optional[str] = None
    case_type: Optional[str] = None
    cause_of_action: Optional[str] = None
    abstract_facts: Any = Field(default_factory=list)
    legal_relationships: Any = Field(default_factory=list)
    procedural_posture: Optional[str] = None
    court_levels: Any = Field(default_factory=list)
    date_range: Any = Field(default_factory=dict)
    legal_anchor_citation_ids: Any = Field(default_factory=list)
    base_terms: Any = Field(default_factory=list)
    ai_suggested_terms: Any = Field(default_factory=list)
    confirmed_terms: Any = Field(default_factory=list)
    query_hash: str
    status: CaseQueryStatus
    result_status: CaseQueryResultStatus
    result_count: int
    no_results_confirmed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

class JudicialCaseRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    provider: str
    provider_record_id: str
    case_name: Optional[str] = None
    case_number: Optional[str] = None
    court_name: Optional[str] = None
    court_level: Optional[str] = None
    jurisdiction: Optional[str] = None
    document_type: Optional[str] = None
    cause_of_action: Optional[str] = None
    procedure: Optional[str] = None
    judgment_date: Optional[date] = None
    outcome: Optional[str] = None
    provider_summary: Optional[str] = None
    source_excerpt: Optional[str] = None
    content_kind: Literal["FULL_TEXT", "EXCERPT", "SUMMARY_ONLY", "UNKNOWN"]
    source_url: Optional[str] = None
    validation_status: Literal["VALID", "VALID_WITH_WARNING", "INVALID", "UNKNOWN"]
    validation_messages: Any = Field(default_factory=list)
    source_identity_hash: str
    content_hash: str
    created_at: datetime
    updated_at: datetime
    retrieved_at: datetime

class IssueCaseCitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    query_id: int
    issue_id: int
    source_record_id: int
    provider_rank: Optional[int] = None
    ranking_model_version: Optional[str] = None
    ranking_features: Any = Field(default_factory=dict)
    ranking_digest: Optional[str] = None
    selection_status: CaseSelectionStatus
    legal_treatment: CaseLegalTreatment
    decision_reason: Optional[str] = None
    selected_excerpt: Optional[str] = None
    similarity_notes: Optional[str] = None
    difference_notes: Optional[str] = None
    applicability_limits: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    source: Optional[JudicialCaseRecordOut] = None

class CaseSearchQueryDetailOut(CaseSearchQueryOut):
    citations: list[IssueCaseCitationOut] = Field(default_factory=list)


class CaseRetrievalRunDetailOut(CaseRetrievalRunOut):
    queries: list[CaseSearchQueryDetailOut] = Field(default_factory=list)


class CaseRetrievalWorkspaceOut(BaseModel):
    case_id: int
    active_run: Optional[CaseRetrievalRunDetailOut] = None
    current_published_run: Optional[CaseRetrievalRunDetailOut] = None
    runs: list[CaseRetrievalRunDetailOut] = Field(default_factory=list)
    queries: list[CaseSearchQueryDetailOut] = Field(default_factory=list)
    candidates: list[JudicialCaseRecordOut] = Field(default_factory=list)
    citation_decisions: list[IssueCaseCitationOut] = Field(default_factory=list)
    published: bool = False
    stale: bool = False
    stale_reason: Optional[str] = None


class CaseRetrievalPublishOut(BaseModel):
    case_id: int
    run_id: int
    published_version: int
    retrieval_digest: str
    replayed: bool = False


class CaseComparisonOutputOut(BaseModel):
    id: int
    case_id: int
    version: int
    title: str
    content: dict[str, Any]
    input_snapshot: dict[str, Any]
    stale: bool
    stale_reason: Optional[str] = None
    created_at: datetime


class CaseComparisonWorkspaceOut(BaseModel):
    case_id: int
    outputs: list[CaseComparisonOutputOut] = Field(default_factory=list)
    current_output: Optional[CaseComparisonOutputOut] = None
    stale: bool = False
    stale_reason: Optional[str] = None


class AIReview(BaseModel):
    action: str
    human_revision: str = ""
    reason: str
    supplementary_material: str = ""


class WorkUnitReview(BaseModel):
    action: str
    reason: str
    reviewer: str = "承办律师"


class MemoryDecision(BaseModel):
    action: str
    title: str = ""
    rule_summary: str = ""
    decision_pattern: str = ""
    category: str = "案件经验"
    reason: str


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    claimant: str
    employer: str
    status: str
    summary: str
    raw_facts: str = ""
    claims: str = ""
    defenses: str = ""
    procedural_posture: str = ""
    claim_amount: str
    case_no: str
    case_type: str
    stage: str
    handler: str
    next_follow_up_at: str
    next_action: str
    workflow_mode: str = "standard"
    material_version: int = 0
    fact_version: int = 1
    issue_version: int = 1
    analysis_version: int = 0
    report_version: int = 0
    created_at: datetime
    deleted_at: Optional[datetime] = None

class ArchivedDocumentRef(BaseModel):
    report_id: str
    filename: str
    uploaded_at: Optional[datetime] = None


class CaseOverviewOut(BaseModel):
    case: CaseOut
    stage_code: str
    stage_label: str
    status: Literal[
        "ai_generated",
        "pending_review",
        "human_confirmed",
        "rerun_required",
        "failed",
    ]
    pending_count: int = 0
    blocker_count: int = 0
    latest_action: str = ""
    latest_action_at: Optional[datetime] = None
    legal_document_count: int = 0
    legal_documents: list[ArchivedDocumentRef] = Field(default_factory=list)


class DocumentOut(BaseModel):
    id: int
    case_id: int
    filename: str
    file_type: str
    raw_text: str
    parsed_json: Any
    uploaded_at: datetime
    original_filename: str = ""
    mime_type: str = "application/octet-stream"
    file_size: Optional[int] = None
    checksum: Optional[str] = None
    storage_provider: str = "legacy_local"
    storage_key: Optional[str] = None
    processing_status: str = "uploaded"
    extraction_error: str = ""
    updated_at: datetime


class RedactionDetectRequest(BaseModel):
    document_id: int
    force: bool = False
    detection_mode: Literal["REGEX_ONLY", "REGEX_AND_LLM"] = "REGEX_ONLY"


RedactionSemanticType = Literal[
    "自然人姓名",
    "企业名称",
    "详细地址",
    "微信号",
    "合同编号",
    "项目名称",
    "案号",
]


class RedactionSemanticEntity(BaseModel):
    text: str = Field(min_length=1, max_length=120)
    type: RedactionSemanticType
    reason: Optional[str] = Field(default=None, max_length=300)
    confidence: float = Field(ge=0, le=1)


class RedactionSemanticOutput(BaseModel):
    entities: list[RedactionSemanticEntity] = Field(default_factory=list, max_length=100)


class RedactionItemCreate(BaseModel):
    start_offset: int
    end_offset: int
    entity_type: str
    replacement: str = ""
    action: str = "full_replace"
    confidence: float = 1.0
    rule_code: str = "manual"
    review_status: str = "人工新增"
    canonical_entity_id: Optional[str] = None


class RedactionItemUpdate(BaseModel):
    entity_type: Optional[str] = None
    replacement: Optional[str] = None
    action: Optional[str] = None
    review_status: Optional[str] = None
    canonical_entity_id: Optional[str] = None


class RedactionConfirm(BaseModel):
    use_original: bool = False
    original_material_confirmed: bool = False
    risk_acknowledged: bool = False


class RedactionBatchAccept(BaseModel):
    review_status: str = "已接受"


class LLMProviderOption(BaseModel):
    code: str
    label: str
    default_model: str
    configured: bool
    key_source: Literal["database", "environment", "none", "unavailable"] = "none"
    key_hint: Optional[str] = None


class LLMSettingsOut(BaseModel):
    provider: str
    model: str
    source: str
    providers: list[LLMProviderOption]


class LLMSettingsUpdate(BaseModel):
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"]
    model: Optional[str] = Field(default=None, min_length=1, max_length=160)


class LLMApiKeyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr = Field(min_length=8, max_length=4096)


class LLMApiKeyStatus(BaseModel):
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"]
    configured: bool
    key_source: Literal["database", "environment", "none", "unavailable"]
    key_hint: Optional[str] = None


class AIExecutionLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_type: str
    provider: str
    model: str
    latency_ms: int
    success: bool
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    prompt_version: Optional[str] = None
    error_code: Optional[str] = None
    skill_name: Optional[str] = None
    skill_version: Optional[str] = None
    execution_mode: str = "llm"
    input_digest: Optional[str] = None
    output_digest: Optional[str] = None
    review_status: str = "pending_review"
    created_at: datetime

class IntegrationStatusOut(BaseModel):
    code: Literal["llm", "legal_research", "case_retrieval"]
    label: str
    category: str
    provider: str
    configured: bool
    mode: Literal["live", "local", "demo", "unconfigured"]
    endpoint: str
    documentation_url: str
    required_fields: list[str]
    missing_fields: list[str]
    message: str


class IntegrationTestOut(BaseModel):
    code: Literal["llm", "legal_research", "case_retrieval"]
    success: bool
    provider: str
    latency_ms: int
    message: str
    error_code: Optional[str] = None
    advertised_tools: Optional[list[str]] = None


class RedactionItemOut(BaseModel):
    id: int
    redaction_id: int
    entity_type: str
    canonical_entity_id: Optional[str] = None
    risk_level: str
    default_action: str
    detection_method: str
    requires_confirmation: bool
    start_offset: int
    end_offset: int
    replacement: str
    action: str
    confidence: float
    rule_code: str
    review_status: str
    original_fingerprint: str
    created_at: datetime
    updated_at: datetime


class RedactionRecordOut(BaseModel):
    id: int
    case_id: int
    document_id: int
    source_checksum: str
    version: int
    status: str
    redacted_text: str
    analysis_mode: str
    detection_mode: str
    policy: str
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    source_material_version: int
    confirmed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    source_current: bool = True
    items: list[RedactionItemOut] = Field(default_factory=list)


WorkflowStepCode = Literal[
    "case_input",
    "materials",
    "fact_review",
    "issue_review",
    "legal_analysis",
    "report",
]


class BlockerSchema(BaseModel):
    code: str
    step: WorkflowStepCode
    severity: Literal["blocking", "warning", "info"]
    message: str
    entity_type: Optional[str] = None
    entity_ids: list[int] = Field(default_factory=list)
    resolution: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)


class StaleOutputSchema(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    review_status: str
    is_stale: bool
    stale_reason: str
    stale_at: Optional[datetime] = None
    input_versions: dict[str, int] = Field(default_factory=dict)
    current_versions: dict[str, int] = Field(default_factory=dict)
    required_action: str


class CaseInputCoverageSchema(BaseModel):
    complete: bool


class MaterialsCoverageSchema(BaseModel):
    total: int
    ready: int
    has_inline_input: bool


class FactsCoverageSchema(BaseModel):
    total: int
    reviewed: int
    confirmed: int
    stale: int


class IssuesCoverageSchema(BaseModel):
    total: int
    reviewed: int
    stale: int


class AnalysisCoverageSchema(BaseModel):
    expected: int
    generated: int
    approved: int
    stale: int


class ReportCoverageSchema(BaseModel):
    generated: bool
    current: bool


class CoverageSchema(BaseModel):
    case_input: CaseInputCoverageSchema
    materials: MaterialsCoverageSchema
    facts: FactsCoverageSchema
    issues: IssuesCoverageSchema
    analysis: AnalysisCoverageSchema
    report: ReportCoverageSchema


class NextActionSchema(BaseModel):
    code: str
    label: str
    entity_type: Optional[str] = None
    entity_ids: list[int] = Field(default_factory=list)


class WorkflowVersionsSchema(BaseModel):
    material_version: int
    fact_version: int
    issue_version: int
    analysis_version: int
    report_version: int


ReportLifecycleStatus = Literal[
    "REPORT_PENDING_REVIEW",
    "REPORT_READY_TO_PUBLISH",
    "REPORT_PUBLISHED",
]


class WorkflowStateSchema(BaseModel):
    current_step: WorkflowStepCode
    completed_steps: list[WorkflowStepCode] = Field(default_factory=list)
    available_steps: list[WorkflowStepCode] = Field(default_factory=list)
    blockers: list[BlockerSchema] = Field(default_factory=list)
    stale_outputs: list[StaleOutputSchema] = Field(default_factory=list)
    coverage: CoverageSchema
    next_action: Optional[NextActionSchema] = None
    versions: WorkflowVersionsSchema
    report_status: Optional[ReportLifecycleStatus] = None

    facts_confirmed: bool = False
    issues_confirmed: bool = False
    approved_analysis_count: int = 0
    analysis_count: int = 0
    report_ready: bool = False
    report_current: bool = False


class WorkspaceAuditSchema(BaseModel):
    """Read-only audit projection for advanced users; no workflow mutation lives here."""

    versions: WorkflowVersionsSchema
    digests: dict[str, Optional[str]] = Field(default_factory=dict)
    operation_ids: list[str] = Field(default_factory=list)
    stale_reasons: list[str] = Field(default_factory=list)


class FactSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fact_id: int
    document_id: int
    source_text: str
    page_number: Optional[int] = None
    paragraph_index: Optional[int] = None
    start_offset: Optional[int] = None
    end_offset: Optional[int] = None
    relation_type: str = "support"
    created_at: datetime
    updated_at: datetime

class EvidenceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, min_length=1, max_length=80)
    fact_to_prove: Optional[str] = Field(default=None, min_length=1)
    source_document: Optional[str] = Field(default=None, max_length=255)
    strength: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = Field(default=None)


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str
    fact_to_prove: str
    source_document: str
    strength: str
    notes: str

class AIOutputOut(BaseModel):
    id: int
    case_id: int
    output_type: str
    title: str
    content: str
    reviewed_content: str = ""
    meta_json: Any
    work_unit_id: Optional[int] = None
    review_status: str = "待复核"
    version: int = 1
    material_version: int = 0
    fact_version: int = 1
    issue_version: int = 1
    analysis_version: int = 0
    report_version: int = 0
    input_snapshot_json: Any = {}
    execution_mode: str = "llm"
    created_at: datetime


class TraceOut(BaseModel):
    id: int
    case_id: int
    ai_output_id: Optional[int]
    ai_suggestion: str
    human_revision: str
    revision_reason: str
    tags: list[str]
    work_unit_id: Optional[int] = None
    action: str = "人工修改"
    object_type: str = "AI输出"
    object_id: Optional[int] = None
    created_at: datetime


class MemoryOut(BaseModel):
    id: int
    title: str
    scenario: str
    legal_issue: str
    rule_summary: str
    decision_pattern: str
    tags: list[str]
    source_trace_id: Optional[int]
    source_work_unit_id: Optional[int] = None
    category: str = "案件经验"
    status: str = "已沉淀"
    review_reason: str = ""
    created_at: datetime


class WorkflowEventOut(BaseModel):
    id: int
    event_type: str
    message: str
    payload_json: Any
    created_at: datetime


class VersionHistoryEntry(BaseModel):
    event_id: str
    entry_type: Literal["generation", "publication"]
    event_type: str
    object_type: str
    object_id: Optional[int] = None
    ai_output_id: Optional[int] = None
    work_unit_id: Optional[int] = None
    generation_version: Optional[int] = None
    published_version: Optional[int] = None
    before_versions: Optional[dict[str, int]] = None
    after_versions: Optional[dict[str, int]] = None
    input_versions: Optional[dict[str, int]] = None
    digest: Optional[str] = None
    reason: Optional[str] = None
    is_current: bool
    is_stale: bool
    stale_reason: Optional[str] = None
    created_at: datetime


class VersionHistoryPage(BaseModel):
    current_versions: WorkflowVersionsSchema
    page: int
    page_size: int
    total: int
    items: list[VersionHistoryEntry] = Field(default_factory=list)


class ReasoningTraceEntry(BaseModel):
    event_id: str
    event_source: Literal["decision_trace", "workflow_event"]
    event_type: str
    action: Optional[str] = None
    object_type: Optional[str] = None
    object_id: Optional[int] = None
    ai_output_id: Optional[int] = None
    work_unit_id: Optional[int] = None
    ai_suggestion: Optional[str] = None
    human_revision: Optional[str] = None
    revision_reason: Optional[str] = None
    tags: Optional[list[str]] = None
    before_versions: Optional[dict[str, int]] = None
    after_versions: Optional[dict[str, int]] = None
    input_versions: Optional[dict[str, int]] = None
    created_at: datetime


class ReasoningTracePage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[ReasoningTraceEntry] = Field(default_factory=list)


class WorkRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    content: str
    record_type: str
    created_at: datetime

class TodoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    title: str
    due_date: str
    priority: str
    completed: bool
    created_at: datetime

class FollowUpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    progress: str
    next_action: str
    follow_up_at: str
    stage: str
    created_at: datetime

class WorkUnitOut(BaseModel):
    id: int
    case_id: int
    code: str
    title: str
    sequence: int
    status: str
    description: str
    input_json: Any
    output_json: Any
    ai_output_id: Optional[int]
    parent_issue_id: Optional[int] = None
    version: int = 1
    reviewer: str
    reviewed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class FactOut(BaseModel):
    id: int
    case_id: int
    work_unit_id: Optional[int]
    category: str
    ai_fact: str
    human_fact: str
    source_document: str
    status: str
    confidence: str
    material_version: int = 0
    fact_version: int = 1
    created_at: datetime
    updated_at: datetime


class IssueOut(BaseModel):
    id: int
    case_id: int
    work_unit_id: Optional[int]
    title: str
    description: str
    analysis_hint: str
    source: str
    status: str
    importance: str = "中"
    issue_type: str = "一般法律争点"
    elements: list[str] = Field(default_factory=list)
    burden_of_proof: list[str] = Field(default_factory=list)
    related_facts: list[str] = []
    related_fact_ids: list[str] = []
    fact_version: int = 0
    issue_version: int = 1
    created_at: datetime
    updated_at: datetime


class WorkspaceSchema(BaseModel):
    case: CaseOut
    documents: list[DocumentOut] = Field(default_factory=list)
    evidences: list[EvidenceOut] = Field(default_factory=list)
    work_units: list[WorkUnitOut] = Field(default_factory=list)
    facts: list[FactOut] = Field(default_factory=list)
    issues: list[IssueOut] = Field(default_factory=list)
    ai_outputs: list[AIOutputOut] = Field(default_factory=list)
    traces: list[TraceOut] = Field(default_factory=list)
    memory_candidates: list[MemoryOut] = Field(default_factory=list)
    legal_research: Optional[LegalResearchWorkspaceOut] = None
    facts_adopted: bool = False
    issues_adopted: bool = False
    workflow_state: WorkflowStateSchema
    audit: WorkspaceAuditSchema


# ---------------------------------------------------------------------------
# Prompt 09 — unified Evidence Artifact model (cross-module closure foundation)
# ---------------------------------------------------------------------------

EvidenceArtifactType = Literal[
    "document",
    "media",
    "detection",
    "comparison",
    "keyframe",
    "ocr",
    "report",
]
EvidenceSourceType = Literal["upload", "benchmark", "external", "case_material"]
EvidenceStoragePolicy = Literal["browser_only", "local_case_store", "external_reference"]
EvidenceStatus = Literal["draft", "pending_review", "confirmed", "superseded", "invalid"]
EvidenceReviewDecision = Literal["confirmed", "rejected", "needs_more"]
EvidenceLinkTargetType = Literal[
    "fact",
    "issue",
    "legal_source",
    "case_citation",
    "document_section",
]

EVIDENCE_SCHEMA_VERSION = "evidence.v1"


class EvidenceArtifactCreate(BaseModel):
    artifact_type: EvidenceArtifactType
    title: str = Field(default="", max_length=255)
    source_type: EvidenceSourceType = "upload"
    original_filename: Optional[str] = Field(default=None, max_length=255)
    mime_type: Optional[str] = Field(default=None, max_length=150)
    size: Optional[int] = Field(default=None, ge=0)
    duration: Optional[float] = Field(default=None, ge=0)
    dimensions: Optional[str] = Field(default=None, max_length=40)
    source_sha256: Optional[str] = Field(default=None, max_length=64)
    derived_sha256: Optional[str] = Field(default=None, max_length=64)
    storage_policy: EvidenceStoragePolicy = "browser_only"
    confidentiality_level: str = Field(default="standard", max_length=40)
    status: EvidenceStatus = "pending_review"
    model_hash: Optional[str] = Field(default=None, max_length=64)
    engine: Optional[str] = Field(default=None, max_length=120)
    # JSON-serializable engine response / metrics (provider, mode, range, ...). NOT raw media.
    payload: Optional[Any] = None
    created_by: str = Field(default="system", max_length=120)
    # Optional idempotency handle: when provided and an artifact with the same
    # (case_id, source_sha256, payload.operation_id) already exists, it is returned.
    operation_id: Optional[str] = Field(default=None, max_length=120)


class EvidenceArtifactOut(BaseModel):
    schema_version: str = EVIDENCE_SCHEMA_VERSION
    id: int
    case_id: Optional[int] = None
    artifact_type: str
    title: str
    source_type: str
    original_filename: Optional[str] = None
    mime_type: Optional[str] = None
    size: Optional[int] = None
    duration: Optional[float] = None
    dimensions: Optional[str] = None
    source_sha256: Optional[str] = None
    derived_sha256: Optional[str] = None
    storage_policy: str
    confidentiality_level: str
    status: str
    model_hash: Optional[str] = None
    engine: Optional[str] = None
    payload: Optional[Any] = None
    created_by: str
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None


class EvidenceReviewCreate(BaseModel):
    explanation_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    explanation_tip: Literal["limits", "source", "locate"] = "locate"
    reviewer: str = Field(default="承办律师", min_length=1, max_length=120)
    decision: EvidenceReviewDecision
    note: str = Field(default="", max_length=4000)


class EvidenceReviewOut(BaseModel):
    schema_version: str = EVIDENCE_SCHEMA_VERSION
    id: int
    artifact_id: int
    reviewer: str
    decision: str
    note: str
    reviewed_at: datetime


class EvidenceLinkCreate(BaseModel):
    target_type: EvidenceLinkTargetType
    target_id: str = Field(min_length=1, max_length=120)
    relation: str = Field(default="supports", min_length=1, max_length=80)


class EvidenceLinkOut(BaseModel):
    schema_version: str = EVIDENCE_SCHEMA_VERSION
    id: int
    artifact_id: int
    target_type: str
    target_id: str
    relation: str
    created_at: datetime


class EvidenceDerivationOut(BaseModel):
    id: int
    parent_artifact_id: int
    child_artifact_id: int
    operation: str
    tool_name: Optional[str] = None
    tool_version: Optional[str] = None
    model_hash: Optional[str] = None
    parameters: Optional[Any] = None
    started_at: datetime
    completed_at: Optional[datetime] = None


class EvidenceLineageOut(BaseModel):
    schema_version: str = EVIDENCE_SCHEMA_VERSION
    artifact: EvidenceArtifactOut
    derivations: list[EvidenceDerivationOut] = Field(default_factory=list)
    reviews: list[EvidenceReviewOut] = Field(default_factory=list)
    links: list[EvidenceLinkOut] = Field(default_factory=list)
