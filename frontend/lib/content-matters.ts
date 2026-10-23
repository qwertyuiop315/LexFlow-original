import { API_BASE, apiAccessHeaders, type CaseOverview } from "./api";
import { downloadBlob } from "./local-vision";

export type ContentScenario = { id: string; title: string; case_type: string; tool: string; action: string; reference: string; materials: string[]; output: string };
export type ContentMatter = { case_id: number; title: string; facts: string; scenario: ContentScenario; state: string;
  milestones: { id: string; title: string; done: boolean; href: string }[]; next_step: { title: string; href: string } | null;
  metrics: { originals: number; analyses: number; confirmed: number; documents: number }; tool_href: string; legal_href: string;
  records: { id: number; run_id: string; title: string; status: string; engine: string; conclusion: string }[];
  unavailable_artifact_ids: number[]; documents: { id: number; title: string }[] };

export function preferredMatterId(rows: CaseOverview[], fallback: number | null = null): number | null {
  const raw = typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("matter");
  if (raw === null) return fallback;
  if (!/^[1-9]\d{0,8}$/.test(raw) || !rows.some(row => row.case.id === Number(raw) && !row.case.deleted_at)) {
    throw new Error("目标案件不可用，请返回核验任务重新选择。");
  }
  return Number(raw);
}

export async function downloadMatterBrief(id: number, format: "md" | "json" = "md") {
  const r = await fetch(`${API_BASE}/content-matters/${id}/brief?format=${format}`, { headers: apiAccessHeaders() });
  if (!r.ok) throw new Error("任务简报导出失败");
  downloadBlob(await r.blob(), `LexFlow-Matter-${id}.${format}`);
}
