import type {
  AIOutput,
  CaseWorkspace,
  IssueLegalCitation,
  LegalResearchRun,
  LegalSearchQuery,
} from "@/lib/api";

export type AnalysisLegalCitation = {
  citation_id: number;
  query_id: number;
  source_record_id: number;
  title: string;
  article_number: string | null;
  article_text: string;
  version_label: string | null;
  source_status: string;
  validation_status: string;
  validation_messages: string[];
  provider: string;
  content_hash: string;
};

export type LegalResearchProblem = {
  code: string | null;
  message: string;
  retryable: boolean;
};

const ERROR_MESSAGES: Record<string, string> = {
  LEGAL_RESEARCH_ISSUE_NOT_PUBLISHED: "请先采用事实版本和争点版本。",
  LEGAL_RESEARCH_QUERY_NOT_CONFIRMED: "检索条件尚未人工确认，确认后才能执行。",
  LEGAL_RESEARCH_QUERY_STALE: "该检索条件已经失效，请生成或保存新的 revision。",
  LEGAL_RESEARCH_RUN_STALE: "当前法律研究运行已经失效，请基于最新输入重新生成。",
  LEGAL_RESEARCH_MCP_AUTHENTICATION_FAILED: "法律数据服务身份验证失败。请联系管理员更新部署环境中的 MCP Token；系统不会以其他来源替代真实检索结果。",
  LEGAL_RESEARCH_MCP_RATE_LIMITED: "法律数据服务请求频率受限，请稍后由人工重试，本次未产生来源。",
  LEGAL_RESEARCH_MCP_TIMEOUT: "法律数据服务响应超时，本次检索未产生来源。",
  LEGAL_RESEARCH_MCP_INVALID_RESPONSE: "法律数据服务响应未通过结构校验，未保存或生成替代法条。",
  LEGAL_RESEARCH_MCP_NO_RESULTS: "本次查询未检索到符合条件且受支持的法规来源，请人工调整检索条件。",
  LEGAL_RESEARCH_MCP_UNAVAILABLE: "法律数据服务当前不可用，本次检索未产生来源。",
  LEGAL_RESEARCH_SOURCE_VERSION_UNKNOWN: "来源版本状态未知，需要人工核验。",
  LEGAL_RESEARCH_SOURCE_NOT_EFFECTIVE: "该来源在当前效力时点不可采用。",
  LEGAL_RESEARCH_SOURCE_VALIDATION_FAILED: "来源未通过采用或发布校验，请处理效力警告。",
  LEGAL_RESEARCH_NO_SELECTED_SOURCE: "每个正式争点至少需要采用一个有效来源。",
  LEGAL_RESEARCH_PRIVACY_BOUNDARY_VIOLATION: "检索请求未通过隐私边界校验，未发送到外部法律数据服务。",
  LEGAL_RESEARCH_IDEMPOTENCY_CONFLICT: "本次操作标识与已有写操作冲突，请重新发起。",
  LEGAL_RESEARCH_NOT_PUBLISHED: "尚未发布当前法律研究版本。",
  LEGAL_RESEARCH_CITATION_NOT_ADOPTED: "当前争点没有可供分析使用的 adopted citation。",
  LEGAL_RESEARCH_SUPPORT_PLAN_FAILED: "法律支撑计划生成失败，本次没有创建替代计划。",
  LEGAL_RESEARCH_SUPPORT_PLAN_NOT_CONFIRMED: "请先确认当前争点的法律支撑计划。",
  LEGAL_RESEARCH_SUPPORT_SLOT_COVERAGE_INCOMPLETE: "仍有必需法律问题缺少已采用的法规来源。",
  LEGAL_RESEARCH_SOURCE_RANKING_FAILED: "法规相关性排序未完成，数据库原始来源仍可人工审查。",
};

const PROVIDER_LABELS: Record<string, string> = {
  FAKE_MCP: "测试数据",
  VERIFIED_CATALOG: "官方法条资料",
  PKULAW_MCP: "北大法宝",
};

export function legalSourceProviderLabel(provider: string) {
  return PROVIDER_LABELS[provider] || "未知法规数据源";
}

export const LEGAL_SOURCE_DISCLAIMER = "数据库来源仅表示法规数据的检索出处，不等于该来源对本案适用，也不替代律师对效力、版本和案件时点的人工判断。";

export function parseLegalResearchError(error: unknown): LegalResearchProblem {
  if (!(error instanceof Error)) return { code: null, message: "操作未完成，请重试。", retryable: false };
  try {
    const payload = JSON.parse(error.message) as {
      detail?: string | { code?: string; message?: string; retryable?: boolean };
    };
    if (typeof payload.detail === "string") {
      return { code: null, message: payload.detail, retryable: false };
    }
    const code = payload.detail?.code || null;
    return {
      code,
      message: (code && ERROR_MESSAGES[code]) || payload.detail?.message || error.message,
      retryable: Boolean(payload.detail?.retryable),
    };
  } catch {
    return { code: null, message: error.message || "操作未完成，请重试。", retryable: false };
  }
}

/** 这一轮里有检索没成功的原因（多条失败时是最近一条的）。 */
export function researchFailureMessage(run: LegalResearchRun) {
  return (run.error_code && ERROR_MESSAGES[run.error_code]) || run.error_message || "原因未记录。";
}

export function latestQueriesByIssue(run: LegalResearchRun | null | undefined) {
  const result = new Map<number, LegalSearchQuery>();
  for (const query of run?.queries || []) {
    if (query.issue_id === null) continue;
    const current = result.get(query.issue_id);
    if (!current || query.revision > current.revision || (query.revision === current.revision && query.id > current.id)) {
      result.set(query.issue_id, query);
    }
  }
  return result;
}

export function latestQueriesBySlot(run: LegalResearchRun | null | undefined) {
  const result = new Map<string, LegalSearchQuery>();
  for (const query of run?.queries || []) {
    const key = query.support_slot_id ? `slot:${query.support_slot_id}` : `issue:${query.issue_id ?? "none"}`;
    const current = result.get(key);
    if (!current || query.revision > current.revision || (query.revision === current.revision && query.id > current.id)) {
      if (query.status !== "stale" || !current) result.set(key, query);
    }
  }
  return result;
}

export function currentQueriesByIssue(run: LegalResearchRun | null | undefined) {
  const result = new Map<number, LegalSearchQuery[]>();
  latestQueriesBySlot(run).forEach((query) => {
    if (query.issue_id === null) return;
    const current = result.get(query.issue_id) || [];
    current.push(query);
    result.set(query.issue_id, current);
  });
  result.forEach((queries) => {
    queries.sort((left, right) => (left.support_slot_title || left.issue_title).localeCompare(right.support_slot_title || right.issue_title, "zh-CN"));
  });
  return result;
}

export function citationCounts(query: LegalSearchQuery | undefined) {
  const citations = query?.citations || [];
  return {
    total: citations.length,
    adopted: citations.filter((item) => item.selection_status === "adopted").length,
    warnings: citations.filter((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status)).length,
  };
}

export function canAdoptCitation(citation: IssueLegalCitation) {
  if (citation.source.validation_status === "INVALID") return false;
  if (["VALID_WITH_WARNING", "UNKNOWN"].includes(citation.source.validation_status)) {
    return Boolean(citation.warning_acknowledged_at);
  }
  return true;
}

export type PublishCheck = { code: string; label: string; passed: boolean };

export function legalResearchPublishChecks(run: LegalResearchRun | null | undefined, issueIds: number[]): PublishCheck[] {
  if (run?.support_plans?.length) {
    const currentPlans = new Map<number, (typeof run.support_plans)[number]>();
    for (const plan of run.support_plans) {
      if (plan.issue_id === null || plan.review_status === "stale") continue;
      const current = currentPlans.get(plan.issue_id);
      if (!current || plan.version > current.version) currentPlans.set(plan.issue_id, plan);
    }
    const requiredSlots = Array.from(currentPlans.values()).flatMap((plan) => plan.slots.filter((slot) => slot.required && !slot.waived));
    const adopted = (run.queries || []).flatMap((query) => query.citations).filter((item) => item.selection_status === "adopted");
    return [
      { code: "run-current", label: "研究运行未失效", passed: run.status !== "stale" },
      { code: "plans", label: "每个争点均有支撑计划", passed: issueIds.length > 0 && issueIds.every((id) => currentPlans.has(id)) },
      { code: "plan-review", label: "法律支撑计划已由律师确认", passed: issueIds.every((id) => ["confirmed", "modified"].includes(currentPlans.get(id)?.review_status || "")) },
      { code: "coverage", label: "全部必需支撑槽位已覆盖", passed: requiredSlots.every((slot) => slot.coverage_status === "covered") },
      { code: "eligible", label: "正式版本仅包含可采用来源", passed: !adopted.some((item) => item.source.validation_status === "INVALID") },
      { code: "warnings", label: "已采用的效力警告已确认", passed: !adopted.some((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status) && !item.warning_acknowledged_at) },
    ];
  }
  const latest = latestQueriesByIssue(run);
  const queries = issueIds.map((id) => latest.get(id));
  const citations = queries.flatMap((query) => query?.citations || []);
  const adopted = citations.filter((item) => item.selection_status === "adopted");
  return [
    { code: "run-current", label: "研究运行未失效", passed: Boolean(run) && run?.status !== "stale" },
    { code: "queries", label: "每个正式争点均有当前查询", passed: issueIds.length > 0 && queries.every(Boolean) },
    { code: "executed", label: "每个查询均已确认并执行", passed: queries.length > 0 && queries.every((query) => query?.status === "executed") },
    { code: "adopted", label: "每个争点至少采用一个来源", passed: queries.length > 0 && queries.every((query) => query?.citations.some((item) => item.selection_status === "adopted")) },
    { code: "eligible", label: "正式版本仅包含可采用来源", passed: !adopted.some((item) => item.source.validation_status === "INVALID") },
    { code: "warnings", label: "已采用的 WARNING / UNKNOWN 已确认", passed: !adopted.some((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status) && !item.warning_acknowledged_at) },
  ];
}

export function listText(values: string[]) {
  return values.join("\n");
}

export function parseListText(value: string, limit: number) {
  return Array.from(new Set(value.split(/[\n,，]/).map((item) => item.trim()).filter(Boolean))).slice(0, limit);
}

export function analysisLegalCitations(output: AIOutput, workspace: CaseWorkspace): AnalysisLegalCitation[] {
  const metadata = output.meta_json as { legal_citations?: AnalysisLegalCitation[] } | null;
  if (Array.isArray(metadata?.legal_citations)) return metadata.legal_citations;
  const ids = new Set(
    Array.isArray(output.input_snapshot_json?.citation_ids)
      ? output.input_snapshot_json.citation_ids.map(Number).filter(Number.isFinite)
      : [],
  );
  if (!ids.size) return [];
  const runs = [workspace.legal_research?.active_run, workspace.legal_research?.current_published_run].filter(Boolean);
  const citations = runs.flatMap((run) => run?.queries.flatMap((query) => query.citations) || []);
  return citations.filter((item) => ids.has(item.id)).map((item) => ({
    citation_id: item.id,
    query_id: item.query_id,
    source_record_id: item.source_record_id,
    title: item.source.title,
    article_number: item.source.article_number,
    article_text: item.selected_excerpt || item.source.article_text || "",
    version_label: item.source.version_label,
    source_status: item.source.status,
    validation_status: item.source.validation_status,
    validation_messages: item.source.validation_messages,
    provider: item.source.provider,
    content_hash: item.source.content_hash,
  }));
}
