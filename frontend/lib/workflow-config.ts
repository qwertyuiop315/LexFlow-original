import type { CaseWorkspace } from "@/lib/api";

export type WorkflowStepCode =
  | "case_input"
  | "materials"
  | "fact_review"
  | "issue_review"
  | "legal_research"
  | "case_retrieval"
  | "legal_analysis"
  | "report";

export type ReservedWorkflowCode = "redaction" | "legal_research";

export type WorkflowIcon =
  | "input"
  | "materials"
  | "facts"
  | "issues"
  | "analysis"
  | "report"
  | "redaction"
  | "research"
  | "cases";

export type CompletionRule =
  | "has_case_input"
  | "has_materials"
  | "facts_confirmed"
  | "issues_confirmed"
  | "legal_research_published"
  | "case_retrieval_published"
  | "analysis_approved"
  | "report_generated";

const REVIEWED_ISSUE_STATUSES = new Set(["人工确认", "分析中", "已完成"]);

export function isReviewedIssueStatus(status: string) {
  return REVIEWED_ISSUE_STATUSES.has(status);
}

export type WorkflowStepConfig = {
  code: WorkflowStepCode;
  title: string;
  description: string;
  order: number;
  icon: WorkflowIcon;
  completionRule: CompletionRule;
  nextStep: WorkflowStepCode | null;
};

export type ReservedWorkflowConfig = {
  code: ReservedWorkflowCode;
  title: string;
  description: string;
  icon: WorkflowIcon;
  availability: "planned";
};

const workflowSteps: WorkflowStepConfig[] = [
  {
    code: "case_input",
    title: "案件信息",
    description: "核对案件基本信息与原始材料。",
    order: 1,
    icon: "input",
    completionRule: "has_case_input",
    nextStep: "materials",
  },
  {
    code: "materials",
    title: "材料处理",
    description: "管理原始材料，检查敏感信息并确认可用于分析的副本。",
    order: 2,
    icon: "materials",
    completionRule: "has_materials",
    nextStep: "fact_review",
  },
  {
    code: "fact_review",
    title: "事实整理",
    description: "复核材料中整理出的事实并形成正式事实版本。",
    order: 3,
    icon: "facts",
    completionRule: "facts_confirmed",
    nextStep: "issue_review",
  },
  {
    code: "issue_review",
    title: "争点梳理",
    description: "确认争议焦点及其关联事实。",
    order: 4,
    icon: "issues",
    completionRule: "issues_confirmed",
    nextStep: "legal_research",
  },
  {
    code: "legal_research",
    title: "法律依据",
    description: "围绕争点审查推荐依据并形成正式研究版本。",
    order: 5,
    icon: "research",
    completionRule: "legal_research_published",
    nextStep: "case_retrieval",
  },
  {
    code: "case_retrieval",
    title: "类案参考",
    description: "围绕争点审查候选类案的相似事实与关键差异。",
    order: 6,
    icon: "cases",
    completionRule: "case_retrieval_published",
    nextStep: "legal_analysis",
  },
  {
    code: "legal_analysis",
    title: "分析意见",
    description: "逐项形成法律分析草稿并完成人工复核。",
    order: 7,
    icon: "analysis",
    completionRule: "analysis_approved",
    nextStep: "report",
  },
  {
    code: "report",
    title: "意见书形成",
    description: "形成法律意见书并保留完整审核记录。",
    order: 8,
    icon: "report",
    completionRule: "report_generated",
    nextStep: null,
  },
];

export const WORKFLOW_STEPS = [...workflowSteps].sort((a, b) => a.order - b.order);

export const RESERVED_WORKFLOW_STEPS: ReservedWorkflowConfig[] = [
  { code: "redaction", title: "材料处理", description: "敏感信息检测与人工确认", icon: "redaction", availability: "planned" },
  { code: "legal_research", title: "法律依据", description: "围绕争点检索适用规范", icon: "research", availability: "planned" },
];

export type WorkflowRailItem =
  | (WorkflowStepConfig & { implemented: true })
  | (ReservedWorkflowConfig & { order: number; implemented: false });

// The rail is the single source of truth for the visible reasoning sequence.
export const WORKFLOW_RAIL_STEPS: WorkflowRailItem[] = [
  { ...workflowSteps[0], implemented: true },
  { ...workflowSteps[1], implemented: true },
  { ...workflowSteps[2], implemented: true },
  { ...workflowSteps[3], implemented: true },
  { ...workflowSteps[4], implemented: true },
  { ...workflowSteps[5], implemented: true },
  { ...workflowSteps[6], implemented: true },
  { ...workflowSteps[7], implemented: true },
];

export type BusinessStageCode = "prepare" | "issues" | "research" | "deliver";

export type BusinessStageConfig = {
  code: BusinessStageCode;
  title: string;
  description: string;
  icon: WorkflowIcon;
  steps: WorkflowStepCode[];
};

export const BUSINESS_STAGES: BusinessStageConfig[] = [
  {
    code: "prepare",
    title: "案件准备",
    description: "材料、脱敏和事实形成可用底稿。",
    icon: "materials",
    steps: ["case_input", "materials", "fact_review"],
  },
  {
    code: "issues",
    title: "争点梳理",
    description: "把事实收敛为可裁判的法律争点。",
    icon: "issues",
    steps: ["issue_review"],
  },
  {
    code: "research",
    title: "依据研究",
    description: "审查法律依据与类案参考中的异常、冲突和适用限制。",
    icon: "research",
    steps: ["legal_research", "case_retrieval"],
  },
  {
    code: "deliver",
    title: "意见形成",
    description: "完成逐争点分析并形成法律意见书。",
    icon: "analysis",
    steps: ["legal_analysis", "report"],
  },
];

export function getBusinessStage(code: BusinessStageCode) {
  return BUSINESS_STAGES.find((stage) => stage.code === code) || BUSINESS_STAGES[0];
}

export function businessStageForStep(step: WorkflowStepCode): BusinessStageConfig {
  return BUSINESS_STAGES.find((stage) => stage.steps.includes(step)) || BUSINESS_STAGES[0];
}

function stageStateRank(state: WorkflowVisualState) {
  return {
    failed: 7,
    rerun_required: 6,
    expired: 5,
    pending_review: 4,
    ai_generated: 3,
    ready: 2,
    human_confirmed: 1,
    waiting: 0,
    unavailable: -1,
  }[state];
}

export function getBusinessStageState(workspace: CaseWorkspace, stage: BusinessStageConfig): WorkflowVisualState {
  const states = stage.steps.map((step) => getWorkflowStepState(workspace, step));
  return states.reduce((current, next) => stageStateRank(next) > stageStateRank(current) ? next : current, "waiting" as WorkflowVisualState);
}

export function getBusinessStageDefaultStep(workspace: CaseWorkspace, stage: BusinessStageConfig): WorkflowStepCode {
  const actionable = stage.steps.find((step) => {
    const state = getWorkflowStepState(workspace, step);
    return !["human_confirmed", "unavailable"].includes(state);
  });
  return actionable || stage.steps[stage.steps.length - 1];
}

export function getDefaultWorkflowStep(workspace: CaseWorkspace): WorkflowStepCode {
  const requested = workspace.workflow_state?.next_action?.code;
  const blockerStepMap: Record<string, WorkflowStepCode> = {
    CASE_INPUT_MISSING: "case_input",
    MATERIALS_MISSING: "materials",
    REDACTION_REQUIRED: "materials",
    FACTS_MISSING: "fact_review",
    FACTS_PENDING_REVIEW: "fact_review",
    FACTS_STALE: "fact_review",
    ISSUES_MISSING: "issue_review",
    ISSUES_PENDING_REVIEW: "issue_review",
    ISSUES_STALE: "issue_review",
    LEGAL_RESEARCH_REQUIRED: "legal_research",
    LEGAL_RESEARCH_STALE: "legal_research",
    ANALYSIS_MISSING: "legal_analysis",
    ANALYSIS_INCOMPLETE: "legal_analysis",
    ANALYSIS_READY_TO_PUBLISH: "legal_analysis",
    ANALYSIS_STALE: "legal_analysis",
    REPORT_MISSING: "report",
    REPORT_PENDING_REVIEW: "report",
    REPORT_READY_TO_PUBLISH: "report",
    REPORT_STALE: "report",
  };
  if (requested && blockerStepMap[requested]) return blockerStepMap[requested];
  const current = workspace.workflow_state?.current_step as WorkflowStepCode | undefined;
  if (current && WORKFLOW_STEPS.some((step) => step.code === current)) return current;
  for (const stage of BUSINESS_STAGES) {
    const step = getBusinessStageDefaultStep(workspace, stage);
    if (getWorkflowStepState(workspace, step) !== "human_confirmed") return step;
  }
  return "report";
}

export function getWorkflowStepConfig(code: WorkflowStepCode) {
  const step = WORKFLOW_STEPS.find((item) => item.code === code);
  if (!step) throw new Error(`Unknown workflow step: ${code}`);
  return step;
}

export type WorkflowVisualState =
  | "waiting"
  | "ai_generated"
  | "pending_review"
  | "human_confirmed"
  | "rerun_required"
  | "failed"
  | "ready"
  | "expired"
  | "unavailable";

function currentAnalysisOutputs(workspace: CaseWorkspace) {
  return workspace.ai_outputs.filter(
    (output) =>
      output.output_type === "legal_analysis" &&
      output.fact_version === workspace.case.fact_version &&
      output.issue_version === workspace.case.issue_version
  );
}

export function getWorkflowStepState(
  workspace: CaseWorkspace,
  code: WorkflowStepCode
): WorkflowVisualState {
  const currentOutputs = currentAnalysisOutputs(workspace);
  const approved = currentOutputs.filter((output) => ["已接受", "已修改"].includes(output.review_status));

  if (code === "case_input") {
    return workspace.case.raw_facts || workspace.case.summary ? "human_confirmed" : "waiting";
  }
  if (code === "materials") {
    if (!workspace.documents.length) return workspace.case.raw_facts ? "ready" : "waiting";
    if (workspace.documents.some((document) => ["parse_failed", "analysis_failed"].includes(document.processing_status))) return "failed";
    if (workspace.documents.some((document) => ["uploaded", "parsing", "analyzing"].includes(document.processing_status))) return "ai_generated";
    if (workspace.workflow_state?.blockers.some((blocker) => blocker.code === "REDACTION_REQUIRED")) return "pending_review";
    return "human_confirmed";
  }
  if (code === "fact_review") {
    const factUnit = workspace.work_units.find((unit) => unit.code === "fact_extraction");
    const redactionReady = !workspace.workflow_state?.blockers.some((blocker) => blocker.code === "REDACTION_REQUIRED");
    if (workspace.facts_adopted) return "human_confirmed";
    if (workspace.facts.length) return "pending_review";
    if (workspace.workflow_state?.blockers.some((blocker) => blocker.code === "REDACTION_REQUIRED")) return "waiting";
    if (
      factUnit?.status === "失败" &&
      !(redactionReady && isRedactionPrerequisiteWorkUnit(factUnit)) &&
      isWorkUnitCurrentForMaterial(factUnit, workspace.case.material_version)
    ) return "failed";
    if (["需修改", "需重新生成"].includes(factUnit?.status || "")) return "rerun_required";
    if (workspace.ai_outputs.some((output) => output.output_type === "fact_extraction")) return "ai_generated";
    return "waiting";
  }
  if (code === "issue_review") {
    const issueUnit = workspace.work_units.find((unit) => unit.code === "issue_identification");
    if (workspace.issues_adopted) return "human_confirmed";
    if (workspace.issues.length) return "pending_review";
    if (issueUnit?.status === "失败") return "failed";
    if (["需修改", "需重新生成"].includes(issueUnit?.status || "")) return "rerun_required";
    if (workspace.ai_outputs.some((output) => output.output_type === "issue_identification")) return "ai_generated";
    if (workspace.facts_adopted) return "ready";
    return "waiting";
  }
  if (code === "legal_research") {
    if (workspace.case.workflow_mode !== "ai_case") return "unavailable";
    const research = workspace.legal_research;
    const active = research?.active_run;
    if (research?.stale || active?.status === "stale") return "expired";
    if (active?.status === "failed") return "failed";
    if (research?.current_published_run?.status === "published") return "human_confirmed";
    if (active?.status === "running") return "ai_generated";
    if (active) return "pending_review";
    if (workspace.issues_adopted) return "ready";
    return "waiting";
  }
  if (code === "case_retrieval") {
    if (workspace.case.workflow_mode !== "ai_case") return "unavailable";
    const retrieval = workspace.case_retrieval;
    const active = retrieval?.active_run;
    if (retrieval?.stale || active?.status === "stale") return "expired";
    if (active?.status === "failed") return "failed";
    if (retrieval?.current_published_run?.status === "published") return "human_confirmed";
    if (active?.status === "completed") return "pending_review";
    if (active) return "pending_review";
    if (workspace.legal_research?.current_published_run) return "ready";
    return "waiting";
  }
  if (code === "legal_analysis") {
    if (workspace.case.workflow_mode === "ai_case" && (!workspace.legal_research?.current_published_run || !workspace.case_retrieval?.current_published_run)) {
      return workspace.legal_research?.stale ? "expired" : "waiting";
    }
    const analysisUnits = workspace.work_units.filter((unit) => unit.code.startsWith("legal_analysis:"));
    if (analysisUnits.some((unit) => unit.status === "失败")) return "failed";
    if (analysisUnits.some((unit) => ["需修改", "需重新生成"].includes(unit.status))) return "rerun_required";
    if (currentOutputs.length && approved.length === currentOutputs.length) return "human_confirmed";
    if (currentOutputs.length) return "pending_review";
    if (workspace.issues_adopted) return "ready";
    return "waiting";
  }
  const report = workspace.ai_outputs.find(
    (output) =>
      output.output_type === "legal_report" &&
      output.fact_version === workspace.case.fact_version &&
      output.issue_version === workspace.case.issue_version
  );
  if (workspace.workflow_state?.report_status === "REPORT_PUBLISHED" || (report?.report_version ?? 0) > 0) return "human_confirmed";
  if (report) return "pending_review";
  if (approved.length) return "ready";
  return "waiting";
}

export function isWorkUnitCurrentForMaterial(
  unit: CaseWorkspace["work_units"][number],
  materialVersion: number
) {
  const snapshot = unit.output_json?.input_snapshot;
  if (!snapshot || typeof snapshot !== "object") return true;
  const inputVersion = Number((snapshot as Record<string, unknown>).material_version);
  return !Number.isFinite(inputVersion) || inputVersion === materialVersion;
}

export function isRedactionPrerequisiteWorkUnit(
  unit?: CaseWorkspace["work_units"][number]
) {
  if (!unit) return false;
  const payload = unit.output_json as Record<string, unknown> | undefined;
  const detail = (payload?.blocked || payload?.error) as Record<string, unknown> | undefined;
  return [
    "NO_CONFIRMED_REDACTION",
    "REDACTION_NOT_REVIEWED",
    "REDACTION_SOURCE_VERSION_MISMATCH",
    "REDACTION_STALE",
  ].includes(String(detail?.code || ""));
}

export function getNextWorkflowStep(code: WorkflowStepCode, workflowMode = "ai_case") {
  if (workflowMode !== "ai_case" && code === "issue_review") return "legal_analysis";
  if (workflowMode !== "ai_case" && code === "legal_research") return "legal_analysis";
  return getWorkflowStepConfig(code).nextStep;
}
