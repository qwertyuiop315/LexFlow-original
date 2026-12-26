import type { CaseOverview } from "./api";
import { hasPendingReview } from "./case-overviews";
import { statusTone, type Tone } from "./tone";

/** 案件办理的八个阶段，顺序就是流程顺序。 */
export const CASE_STAGES = [
  { code: "case_input", label: "案件信息" },
  { code: "materials", label: "材料处理" },
  { code: "fact_review", label: "事实整理" },
  { code: "issue_review", label: "争点梳理" },
  { code: "legal_research", label: "法律依据" },
  { code: "case_retrieval", label: "类案参考" },
  { code: "legal_analysis", label: "分析意见" },
  { code: "report", label: "意见书形成" },
] as const;

export function stageIndex(code: string) {
  const index = CASE_STAGES.findIndex((stage) => stage.code === code);
  return index < 0 ? CASE_STAGES.length : index;
}

export function hasDocuments(row: CaseOverview) {
  return row.case.report_version > 0 || row.legal_document_count > 0;
}

export function needsAttention(row: CaseOverview) {
  return row.status === "failed" || row.status === "rerun_required";
}

/** 案件的状态色：先看要不要处理，再看要不要确认。 */
export function caseTone(row: CaseOverview): Tone {
  if (needsAttention(row)) return "miss";
  if (hasPendingReview(row)) return "near";
  return statusTone(row.status);
}

export function toneMix(rows: CaseOverview[]) {
  const mix: Record<Tone, number> = { ok: 0, draft: 0, near: 0, miss: 0, none: 0 };
  for (const row of rows) mix[caseTone(row)] += 1;
  return mix;
}

/** 名称太长时拆成两行：前半是当事人，后半是案由。 */
export function splitTitle(title: string): [string, string] {
  const at = title.search(/(?<=诉.{1,14})(?:AI|生成|网络|侵害|著作|肖像|声音|劳动|合同|技术|数据|人格|违法|买卖|服务)/);
  return at > 3 ? [title.slice(0, at), title.slice(at)] : ["", title];
}
