// Vercel serves both services from one origin, while standalone local Next.js
// development talks to Uvicorn directly. Either deployment can still provide
// an explicit public override when needed.
const configuredApiBase = process.env.NEXT_PUBLIC_API_BASE?.trim();
const servicesApiBase = process.env.NEXT_PUBLIC_BACKEND_URL?.trim();
const API_BASE = configuredApiBase || servicesApiBase || (
  process.env.NODE_ENV === "production" ? "/api" : "http://localhost:8000"
);

export type CaseItem = {
  id: number;
  title: string;
  claimant: string;
  employer: string;
  status: string;
  summary: string;
  raw_facts: string;
  claims: string;
  defenses: string;
  procedural_posture: string;
  claim_amount: string;
  case_no: string;
  case_type: string;
  stage: string;
  handler: string;
  next_follow_up_at: string;
  next_action: string;
  workflow_mode: string;
  material_version: number;
  fact_version: number;
  issue_version: number;
  analysis_version: number;
  report_version: number;
  created_at: string;
  deleted_at: string | null;
};

export type CaseOverview = {
  case: CaseItem;
  legal_document_count: number;
  legal_documents?: { report_id: string; filename: string; uploaded_at: string | null }[];
  stage_code: string;
  stage_label: string;
  status: "ai_generated" | "pending_review" | "human_confirmed" | "rerun_required" | "failed";
  pending_count: number;
  blocker_count: number;
  latest_action: string;
  latest_action_at: string | null;
};

export type Evidence = {
  id: number;
  name: string;
  category: string;
  fact_to_prove: string;
  source_document: string;
  strength: string;
  notes: string;
};

export type AIOutput = {
  id: number;
  case_id: number;
  output_type: string;
  title: string;
  content: string;
  reviewed_content?: string;
  meta_json: unknown;
  work_unit_id: number | null;
  review_status: string;
  version: number;
  material_version: number;
  fact_version: number;
  issue_version: number;
  analysis_version: number;
  report_version: number;
  input_snapshot_json: Record<string, unknown>;
  execution_mode: "llm" | "fallback" | "unknown";
  created_at: string;
};

export type DocumentItem = {
  id: number;
  filename: string;
  file_type: string;
  raw_text: string;
  parsed_json: Record<string, unknown>;
  uploaded_at: string;
  original_filename: string;
  mime_type: string;
  file_size: number | null;
  checksum: string | null;
  storage_provider: string;
  storage_key: string | null;
  processing_status: string;
  extraction_error: string;
  updated_at: string;
};

export type RedactionItem = {
  id: number;
  redaction_id: number;
  entity_type: string;
  canonical_entity_id: string | null;
  risk_level: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  default_action: "consistent_alias" | "partial_mask" | "full_replace" | "keep";
  detection_method: "REGEX" | "LLM" | "USER";
  requires_confirmation: boolean;
  start_offset: number;
  end_offset: number;
  replacement: string;
  action: "consistent_alias" | "partial_mask" | "full_replace" | "keep";
  confidence: number;
  rule_code: string;
  review_status: string;
  original_fingerprint: string;
  created_at: string;
  updated_at: string;
};

export type RedactionRecord = {
  id: number;
  case_id: number;
  document_id: number;
  source_checksum: string;
  version: number;
  status: "detected" | "draft" | "confirmed" | "failed" | "stale" | "superseded" | "cancelled" | "original_confirmed";
  redacted_text: string;
  analysis_mode: "redacted" | "original";
  detection_mode: "REGEX_ONLY" | "REGEX_AND_LLM" | "LOCAL_FALLBACK";
  policy: string;
  error_code: string | null;
  error_message: string | null;
  source_material_version: number;
  confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  source_current: boolean;
  items: RedactionItem[];
};

export type LLMProviderOption = {
  code: "openai" | "claude" | "glm" | "deepseek" | "kimi" | "qwen" | "doubao" | "gemini";
  label: string;
  default_model: string;
  configured: boolean;
  key_source: "database" | "environment" | "none" | "unavailable";
  key_hint: string | null;
};

export type LLMSettings = {
  provider: LLMProviderOption["code"];
  model: string;
  source: "database" | "environment";
  providers: LLMProviderOption[];
};

export type LLMApiKeyStatus = {
  provider: LLMProviderOption["code"];
  configured: boolean;
  key_source: LLMProviderOption["key_source"];
  key_hint: string | null;
};

export type AIExecutionLog = {
  id: number;
  task_type: string;
  provider: string;
  model: string;
  latency_ms: number;
  success: boolean;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  prompt_version: string | null;
  error_code: string | null;
  skill_name: string | null;
  execution_mode: string;
  created_at: string;
};

export type IntegrationStatus = {
  code: "llm" | "legal_research" | "case_retrieval";
  label: string;
  category: string;
  provider: string;
  configured: boolean;
  mode: "live" | "local" | "demo" | "unconfigured";
  endpoint: string;
  documentation_url: string;
  required_fields: string[];
  missing_fields: string[];
  message: string;
};

export type IntegrationTestResult = {
  code: IntegrationStatus["code"];
  success: boolean;
  provider: string;
  latency_ms: number;
  message: string;
  error_code: string | null;
  advertised_tools: string[] | null;
};

export type Trace = {
  id: number;
  case_id: number;
  ai_output_id: number | null;
  ai_suggestion: string;
  human_revision: string;
  revision_reason: string;
  tags: string[];
  work_unit_id: number | null;
  action: string;
  object_type: string;
  object_id: number | null;
  created_at: string;
};

export type MemoryItem = {
  id: number;
  title: string;
  scenario: string;
  legal_issue: string;
  rule_summary: string;
  decision_pattern: string;
  tags: string[];
  source_trace_id: number | null;
  source_work_unit_id: number | null;
  category: string;
  status: string;
  review_reason: string;
  created_at: string;
};

export type WorkflowEvent = {
  id: number;
  event_type: string;
  message: string;
  payload_json: unknown;
  created_at: string;
};

export type WorkflowVersions = {
  material_version: number;
  fact_version: number;
  issue_version: number;
  analysis_version: number;
  report_version: number;
};

export type WorkflowBlocker = {
  code: string;
  step: string;
  severity: "blocking" | "warning" | "info";
  message: string;
  entity_type: string | null;
  entity_ids: number[];
  resolution: string | null;
  details: Record<string, unknown>;
};

export type StaleOutput = {
  entity_type: string;
  entity_id: number;
  title: string;
  review_status: string;
  is_stale: boolean;
  stale_reason: string;
  stale_at: string | null;
  input_versions: Record<string, number>;
  current_versions: Record<string, number>;
  required_action: string;
};

export type VersionHistoryEntry = {
  event_id: string;
  entry_type: "generation" | "publication";
  event_type: string;
  object_type: string;
  object_id: number | null;
  ai_output_id: number | null;
  work_unit_id: number | null;
  generation_version: number | null;
  published_version: number | null;
  before_versions: Record<string, number> | null;
  after_versions: Record<string, number> | null;
  input_versions: Record<string, number> | null;
  digest: string | null;
  reason: string | null;
  is_current: boolean;
  is_stale: boolean;
  stale_reason: string | null;
  created_at: string;
};

export type VersionHistoryPage = {
  current_versions: WorkflowVersions;
  page: number;
  page_size: number;
  total: number;
  items: VersionHistoryEntry[];
};

export type ReasoningTraceEntry = {
  event_id: string;
  event_source: "decision_trace" | "workflow_event";
  event_type: string;
  action: string | null;
  object_type: string | null;
  object_id: number | null;
  ai_output_id: number | null;
  work_unit_id: number | null;
  ai_suggestion: string | null;
  human_revision: string | null;
  revision_reason: string | null;
  tags: string[] | null;
  before_versions: Record<string, number> | null;
  after_versions: Record<string, number> | null;
  input_versions: Record<string, number> | null;
  created_at: string;
};

export type ReasoningTracePage = {
  page: number;
  page_size: number;
  total: number;
  items: ReasoningTraceEntry[];
};

export type LegalSource = {
  id: number;
  case_id: number;
  provider: string;
  provider_record_id: string;
  title: string;
  document_type: string;
  issuing_authority: string | null;
  jurisdiction: string;
  article_number: string | null;
  article_text: string | null;
  provider_summary: string | null;
  promulgation_date: string | null;
  effective_date: string | null;
  expiry_date: string | null;
  status: string;
  version_label: string | null;
  source_url: string | null;
  retrieved_at: string;
  source_identity_hash: string;
  content_hash: string;
  raw_response_reference: string | null;
  validation_status: "VALID" | "VALID_WITH_WARNING" | "INVALID" | "UNKNOWN";
  validation_messages: string[];
  validated_at: string | null;
  created_at: string;
  updated_at: string;
};

export type IssueLegalCitation = {
  id: number;
  case_id: number;
  query_id: number;
  issue_id: number | null;
  source_record_id: number;
  selection_status: "pending" | "adopted" | "rejected";
  decision_reason: string | null;
  warning_acknowledged_at: string | null;
  citation_label: string | null;
  selected_excerpt: string | null;
  source_content_hash_snapshot: string;
  validation_status_snapshot: string;
  ai_rank: number | null;
  ai_relevance: string | null;
  ai_reasoning: string | null;
  ai_support_direction: string | null;
  ai_limitations: string | null;
  ai_related_fact_ids: number[];
  ai_recommendation_version: number | null;
  ai_recommendation_digest: string | null;
  created_at: string;
  updated_at: string;
  source: LegalSource;
};

export type LegalSupportSlot = {
  id: number;
  plan_id: number;
  case_id: number;
  issue_id: number | null;
  slot_key: string;
  type: "claim_basis" | "element" | "exception_defense" | "procedure" | "burden_of_proof" | "remedy" | "calculation";
  title: string;
  question: string;
  required: boolean;
  suggested_terms: string[];
  rationale: string | null;
  waived: boolean;
  waiver_reason: string | null;
  sort_order: number;
  coverage_status: "covered" | "waived" | "missing_query" | "query_failed" | "query_pending" | "uncovered";
  adopted_citation_count: number;
  query_ids: number[];
  created_at: string;
  updated_at: string;
};

export type LegalSupportPlan = {
  id: number;
  run_id: number;
  case_id: number;
  issue_id: number | null;
  version: number;
  support_requirement: "required" | "contextual" | "not_required";
  reason: string;
  review_status: "pending" | "confirmed" | "modified" | "stale";
  review_reason: string | null;
  reviewed_by: string | null;
  skill_name: string;
  skill_version: string;
  prompt_version: string;
  generation_mode: "llm" | "deterministic";
  input_digest: string;
  output_digest: string;
  confirmed_at: string | null;
  slots: LegalSupportSlot[];
  coverage_complete: boolean;
  coverage_summary: string;
  created_at: string;
  updated_at: string;
};

export type LegalSearchQuery = {
  id: number;
  run_id: number;
  case_id: number;
  issue_id: number | null;
  issue_title_snapshot: string;
  issue_version: number;
  revision: number;
  parent_query_id: number | null;
  support_slot_id: number | null;
  support_slot_key: string | null;
  support_slot_title: string | null;
  jurisdiction: "CN_MAINLAND";
  case_type: string;
  issue_title: string;
  abstract_facts: string[];
  key_dates: string[];
  necessary_amounts: string[];
  legal_relationships: string[];
  base_terms: string[];
  llm_suggested_terms: string[];
  confirmed_terms: string[];
  document_types: string[];
  effective_at: string | null;
  query_hash: string;
  status: string;
  phase: string;
  ranking_status: "not_run" | "completed" | "deterministic" | "failed";
  ranking_prompt_version: string | null;
  ranking_input_digest: string | null;
  ranking_output_digest: string | null;
  confirmed_at: string | null;
  executed_at: string | null;
  created_at: string;
  updated_at: string;
  citations: IssueLegalCitation[];
};

export type LegalResearchRun = {
  id: number;
  case_id: number;
  work_unit_id: number | null;
  generation_version: number;
  published_version: number | null;
  status: string;
  phase: string;
  material_version: number;
  fact_version: number;
  issue_version: number;
  effective_at: string | null;
  input_hash: string;
  query_set_digest: string | null;
  stale_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  published_at: string | null;
  created_at: string;
  updated_at: string;
  support_plans: LegalSupportPlan[];
  queries: LegalSearchQuery[];
};

export type LegalResearchWorkspace = {
  case_id: number;
  active_run: LegalResearchRun | null;
  current_published_run: LegalResearchRun | null;
  runs: LegalResearchRun[];
  source_count: number;
  warning_count: number;
  stale: boolean;
  stale_reason: string | null;
};

export type CaseRetrievalSource = {
  id: number;
  case_id: number;
  provider: string;
  provider_record_id: string;
  case_name: string | null;
  case_number: string | null;
  court_name: string | null;
  court_level: string | null;
  jurisdiction: string | null;
  document_type: string | null;
  cause_of_action: string | null;
  procedure: string | null;
  judgment_date: string | null;
  outcome: string | null;
  provider_summary: string | null;
  source_excerpt: string | null;
  content_kind: string;
  source_url: string | null;
  validation_status: "VALID" | "VALID_WITH_WARNING" | "INVALID" | "UNKNOWN";
  validation_messages: string[];
  source_identity_hash: string;
  content_hash: string;
  created_at: string;
  updated_at: string;
  retrieved_at: string;
};

export type CaseCitationDecision = {
  id: number;
  case_id: number;
  query_id: number;
  issue_id: number;
  source_record_id: number;
  provider_rank: number | null;
  ranking_model_version: string | null;
  ranking_features: Record<string, unknown>;
  ranking_digest: string | null;
  selection_status: "pending" | "adopted" | "rejected";
  legal_treatment: "supporting" | "adverse" | "distinguished" | "neutral" | "mixed" | "unknown";
  decision_reason: string | null;
  selected_excerpt: string | null;
  similarity_notes: string | null;
  difference_notes: string | null;
  applicability_limits: string | null;
  created_at: string;
  updated_at: string;
  source: CaseRetrievalSource;
};

export type CaseSearchQuery = {
  id: number;
  run_id: number;
  case_id: number;
  issue_id: number;
  revision: number;
  parent_query_id: number | null;
  jurisdiction: string | null;
  case_type: string | null;
  cause_of_action: string | null;
  abstract_facts: string[];
  legal_relationships: string[];
  procedural_posture: string | null;
  court_levels: string[];
  date_range: Record<string, unknown>;
  legal_anchor_citation_ids: number[];
  base_terms: string[];
  ai_suggested_terms: string[];
  confirmed_terms: string[];
  query_hash: string;
  status: "draft" | "confirmed" | "executed" | "stale" | "failed" | "cancelled";
  result_status: "pending" | "results_available" | "no_results" | "failed";
  result_count: number;
  no_results_confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  citations: CaseCitationDecision[];
};

export type CaseRetrievalRun = {
  id: number;
  case_id: number;
  work_unit_id: number | null;
  generation_version: number;
  published_version: number | null;
  status: "draft" | "awaiting_review" | "running" | "completed" | "published" | "failed" | "stale" | "cancelled";
  phase: string;
  material_version: number;
  fact_version: number;
  issue_version: number;
  redaction_digest: string | null;
  redaction_references: unknown[];
  legal_research_run_id: number | null;
  legal_research_published_version: number | null;
  legal_research_digest: string | null;
  input_hash: string;
  query_set_digest: string | null;
  retrieval_digest: string | null;
  stale_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  published_at: string | null;
  queries: CaseSearchQuery[];
};

export type CaseRetrievalWorkspace = {
  case_id: number;
  active_run: CaseRetrievalRun | null;
  current_published_run: CaseRetrievalRun | null;
  runs: CaseRetrievalRun[];
  queries: CaseSearchQuery[];
  candidates: CaseRetrievalSource[];
  citation_decisions: CaseCitationDecision[];
  published: boolean;
  stale: boolean;
  stale_reason: string | null;
};

export type CaseRetrievalPublishResult = {
  case_id: number;
  run_id: number;
  published_version: number;
  retrieval_digest: string;
  replayed: boolean;
};

export type CaseComparisonOutput = {
  id: number;
  case_id: number;
  version: number;
  title: string;
  content: { items?: CaseComparisonItem[]; disclaimer?: string; [key: string]: unknown };
  input_snapshot: Record<string, unknown>;
  stale: boolean;
  stale_reason: string | null;
  created_at: string;
};

export type CaseComparisonItem = {
  citation_id: number;
  source_record_id: number;
  issue_id: number;
  case_name: string | null;
  case_number: string | null;
  court: string | null;
  judgment_date: string | null;
  similarity: Record<string, unknown>;
  difference: Record<string, unknown>;
  legal_value: string;
  risk: Record<string, unknown>;
};

export type CaseComparisonWorkspace = {
  case_id: number;
  outputs: CaseComparisonOutput[];
  current_output: CaseComparisonOutput | null;
  stale: boolean;
  stale_reason: string | null;
};

export type WorkspaceAudit = {
  versions: WorkflowVersions;
  digests: Record<string, string>;
  operation_ids: string[];
  stale_reasons: string[];
};

export type WorkRecord = {
  id: number;
  case_id: number;
  content: string;
  record_type: string;
  created_at: string;
};

export type TodoItem = {
  id: number;
  case_id: number;
  title: string;
  due_date: string;
  priority: string;
  completed: boolean;
  created_at: string;
};

export type FollowUp = {
  id: number;
  case_id: number;
  progress: string;
  next_action: string;
  follow_up_at: string;
  stage: string;
  created_at: string;
};

export type WorkUnit = {
  id: number;
  case_id: number;
  code: string;
  title: string;
  sequence: number;
  status: string;
  description: string;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown>;
  ai_output_id: number | null;
  parent_issue_id: number | null;
  version: number;
  reviewer: string;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type CaseFact = {
  id: number;
  case_id: number;
  work_unit_id: number | null;
  category: string;
  ai_fact: string;
  human_fact: string;
  source_document: string;
  status: string;
  confidence: string;
  material_version: number;
  fact_version: number;
  created_at: string;
  updated_at: string;
};

export type CaseIssue = {
  id: number;
  case_id: number;
  work_unit_id: number | null;
  title: string;
  description: string;
  analysis_hint: string;
  source: string;
  status: string;
  importance: string;
  issue_type: string;
  elements: string[];
  burden_of_proof: string[];
  related_facts: string[];
  related_fact_ids: string[];
  fact_version: number;
  issue_version: number;
  created_at: string;
  updated_at: string;
};

export type CaseWorkspace = {
  case: CaseItem;
  documents: DocumentItem[];
  evidences: Evidence[];
  work_units: WorkUnit[];
  facts: CaseFact[];
  issues: CaseIssue[];
  ai_outputs: AIOutput[];
  traces: Trace[];
  memory_candidates: MemoryItem[];
  legal_research?: LegalResearchWorkspace | null;
  case_retrieval?: CaseRetrievalWorkspace | null;
  case_comparison?: CaseComparisonWorkspace | null;
  facts_adopted: boolean;
  issues_adopted: boolean;
  workflow_state?: {
    current_step: string;
    completed_steps: string[];
    available_steps: string[];
    blockers: WorkflowBlocker[];
    stale_outputs: StaleOutput[];
    versions: WorkflowVersions;
    report_status: "REPORT_PENDING_REVIEW" | "REPORT_READY_TO_PUBLISH" | "REPORT_PUBLISHED" | null;
    coverage: Record<string, unknown>;
    next_action: { code: string; label: string; entity_type: string | null; entity_ids: number[] } | null;
    facts_confirmed: boolean;
    issues_confirmed: boolean;
    approved_analysis_count: number;
    analysis_count: number;
    report_ready: boolean;
    report_current?: boolean;
  };
  audit: WorkspaceAudit;
};

export type AICaseMapCase = {
  id: string;
  case_number?: string;
  legal_reference_id?: string;
  evidence?: string[];
  short_title: string;
  title: string;
  jurisdiction: string;
  region: string;
  court: string;
  admin_code: string;
  admin_name: string;
  city: string;
  coordinates: [number, number];
  filed_year: number;
  status: string;
  status_code: "decided" | "ongoing" | "regulatory";
  topic: string;
  topic_label: string;
  technology: string;
  x: number;
  y: number;
  relation_x: number;
  relation_y: number;
  holding: string;
  question: string;
  analysis: string;
  facts: string[];
  source_count: number;
  updated_at: string;
  source_url: string;
};

export type AICaseMapRelation = {
  source: string;
  target: string;
  type: "contrast" | "same_issue" | "same_technology" | "regulatory" | "jurisdiction";
  label: string;
};

export type AICaseMapUpdate = {
  id: string;
  case_id: string;
  date: string;
  kind: "regulatory" | "procedure" | "analysis" | "holding" | "evidence";
  title: string;
  detail: string;
  verified: boolean;
  source?: string;
  source_url?: string;
};

export type AICaseMapLiveUpdates = {
  server_time: string;
  checked_at: string;
  cursor: string;
  poll_after_seconds: number;
  region: "ALL" | "CN" | "US" | "EUROPE";
  items: AICaseMapUpdate[];
  sources: Array<{
    code: string;
    url: string;
    status: "online" | "degraded" | "unconfigured";
    item_count: number;
    latency_ms: number;
    message: string;
  }>;
  external_feed_count: number;
};

export type AICaseMapCatalog = {
  summary: {
    title: string;
    description: string;
    case_count: number;
    jurisdiction_count: number;
    topic_count: number;
    source_count: number;
    last_reviewed_at: string;
    methodology: string;
  };
  regions: Array<{ code: string; label: string; count: number }>;
  topics: Array<{ code: string; label: string; count: number; color: string }>;
  cases: AICaseMapCase[];
  relations: AICaseMapRelation[];
  updates: AICaseMapUpdate[];
};

/** 服务器拒绝了请求。message 是响应原文；要按情况分别处理时看 status。 */
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function apiErrorMessage(error: unknown, fallback: string) {
  if (!(error instanceof Error)) return fallback;
  try {
    const payload = JSON.parse(error.message) as {
      detail?: string | { code?: string; message?: string } | Array<{ msg?: string; type?: string }>;
    };
    if (typeof payload.detail === "string") return payload.detail;
    if (Array.isArray(payload.detail)) {
      if (payload.detail.some((item) => item.type === "missing" || item.msg === "Field required")) {
        return "提交内容不完整，请检查必填项后重试。";
      }
      return "提交内容未通过校验，请检查填写内容后重试。";
    }
    if (payload.detail && typeof payload.detail.message === "string") return payload.detail.message;
  } catch {
    // The API may return a plain-text error response.
  }
  if (!error.message || error.message.startsWith("{") || error.message.startsWith("[")) return fallback;
  return plainError(error.message);
}

/** 浏览器自己的断网提示是英文，换成能照着做的中文。 */
export function plainError(message: string) {
  return /^(failed to fetch|load failed|network request failed|networkerror\b.*)$/i.test(message.trim()) ? "连接不上后端服务，请确认服务已启动后重试。" : message;
}

export function isNetworkError(error: unknown) {
  if (!(error instanceof Error)) return false;
  const message = error.message.toLowerCase();
  return error.name === "TypeError"
    || message === "failed to fetch"
    || message.includes("networkerror")
    || message.includes("network request failed")
    || message.includes("load failed");
}

export async function recoverNetworkMutation(
  error: unknown,
  reload: () => Promise<boolean>,
) {
  if (!isNetworkError(error)) return false;
  return reload();
}

function retryDelay(attempt: number) {
  return new Promise((resolve) => setTimeout(resolve, attempt === 0 ? 500 : 1200));
}

const ACCESS_TOKEN_KEY = "lexflow:access-token";

/** 请求头只能放单字节字符：口令里有中文时按 UTF-8 字节发送，后端按字节比对。 */
export function headerToken(token: string) {
  return Array.from(new TextEncoder().encode(token), (byte) => String.fromCharCode(byte)).join("");
}

export function apiAccessHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const token = window.sessionStorage.getItem(ACCESS_TOKEN_KEY)?.trim();
  const headers:Record<string,string> = {};
  if (token) headers["X-LexFlow-Access"] = headerToken(token);
  const session = window.sessionStorage.getItem("lexflow.firm.session");
  if (session) headers["X-Firm-Session"] = session;
  return headers;
}

export function setApiAccessToken(token: string) {
  if (typeof window === "undefined") return;
  if (token.trim()) window.sessionStorage.setItem(ACCESS_TOKEN_KEY, token.trim());
  else window.sessionStorage.removeItem(ACCESS_TOKEN_KEY);
}

export function getApiAccessToken() {
  if (typeof window === "undefined") return "";
  return window.sessionStorage.getItem(ACCESS_TOKEN_KEY) || "";
}

function triggerBrowserDownload(url: string, filename?: string) {
  const link = document.createElement("a");
  link.href = url;
  if (filename) link.download = filename;
  link.rel = "noreferrer";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

export async function downloadApiFile(url: string, filename?: string) {
  if (typeof window === "undefined") return;
  const target = new URL(url, window.location.origin);
  const apiOrigin = new URL(API_BASE, window.location.origin).origin;

  if (target.origin !== apiOrigin) {
    triggerBrowserDownload(target.toString(), filename);
    return;
  }

  const response = await fetch(target.toString(), {
    headers: apiAccessHeaders(),
    cache: "no-store",
  });
  if (!response.ok) {
    const message = await response.text();
    if (response.status === 401) {
      setApiAccessToken("");
      window.dispatchEvent(new CustomEvent("lexflow:access-denied"));
    }
    throw new Error(message || "文件下载失败");
  }
  const objectUrl = URL.createObjectURL(await response.blob());
  triggerBrowserDownload(objectUrl, filename);
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const method = (options?.method || "GET").toUpperCase();
  const attempts = method === "GET" || method === "HEAD" ? 3 : 1;
  let lastError: unknown;

  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      const headers = new Headers(options?.headers);
      for (const [name, value] of Object.entries(apiAccessHeaders())) {
        if (!headers.has(name)) headers.set(name, value);
      }
      if (!(options?.body instanceof FormData)) headers.set("Content-Type", "application/json");
      const response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers,
        cache: "no-store"
      });
      if (!response.ok) {
        const responseText = await response.text();
        if (response.status === 401 && typeof window !== "undefined" && responseText.includes("WORKSPACE_ACCESS_REQUIRED")) {
          setApiAccessToken("");
          window.dispatchEvent(new CustomEvent("lexflow:access-denied"));
        }
        const error = new ApiError(responseText, response.status);
        if (attempt < attempts - 1 && [502, 503, 504].includes(response.status)) {
          lastError = error;
          await retryDelay(attempt);
          continue;
        }
        throw error;
      }
      if (response.status === 204) return undefined as T;
      return response.json();
    } catch (error) {
      lastError = error;
      if (attempt >= attempts - 1 || !isNetworkError(error)) throw error;
      await retryDelay(attempt);
    }
  }
  throw lastError;
}

/**
 * Submit a versioned workflow mutation with a stable operation id.
 *
 * A network interruption can happen after the server commits but before the
 * browser receives the response. Retrying once with the same idempotency key
 * lets the backend replay the committed result without duplicating versions,
 * review traces, or audit events.
 */
export async function idempotentMutation<T>(
  path: string,
  operationIdValue: string,
  payload: Record<string, unknown>,
): Promise<T> {
  const options: RequestInit = {
    method: "POST",
    headers: { "Idempotency-Key": operationIdValue },
    body: JSON.stringify({ ...payload, operation_id: operationIdValue }),
  };
  try {
    return await api<T>(path, options);
  } catch (error) {
    if (!isNetworkError(error)) throw error;
    await retryDelay(0);
    return api<T>(path, options);
  }
}

export function operationId(scope: string) {
  const suffix = typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${scope}-${suffix}`;
}

export { API_BASE };
