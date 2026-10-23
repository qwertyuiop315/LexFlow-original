import { exportableResult, type Result } from "@/lib/aigc-analysis";

export type ReviewStatus = "pending" | "reviewed" | "needs_source";
export type ReviewRecord = { id: string; result: Result; status: ReviewStatus; note: string; updated: string };
const KEY = "lexflow:aigc-review:v1";
export const REVIEW_LABELS: Record<ReviewStatus, string> = { pending: "待复核", reviewed: "已复核", needs_source: "待补来源" };

function validResult(value: unknown): value is Result {
  if (!value || typeof value !== "object") return false;
  const r = value as Result;
  return typeof r.id === "string" && typeof r.created === "string" && typeof r.complete === "boolean"
    && ["general", "face"].includes(r.engine) && typeof r.sha256 === "string" && /^[0-9a-f]{64}$/.test(r.sha256)
    && typeof r.source?.id === "string" && typeof r.source?.title === "string"
    && typeof r.source?.repository === "string" && typeof r.source?.kind === "string"
    && typeof r.model?.name === "string" && typeof r.model?.sha256 === "string"
    && Boolean(r.sampling) && Number.isInteger(r.sampling.requested) && r.sampling.requested >= 1 && r.sampling.requested <= 24
    && typeof r.sampling.preview_sha256 === "string" && typeof r.sampling.preview_is_derived === "boolean"
    && Array.isArray(r.frames) && r.frames.length > 0 && r.frames.length <= 24
    && r.frames.every((f) => Number.isFinite(f.synthetic_score) && f.synthetic_score >= 0 && f.synthetic_score <= 1
      && Number.isFinite(f.time) && f.time >= 0 && Number.isFinite(f.processing_ms) && typeof f.frame_sha256 === "string");
}
export function readRecords(): ReviewRecord[] {
  const raw = localStorage.getItem(KEY);
  if (!raw) return [];
  if (raw.length > 2_000_000) throw new Error("复核记录数据过大，未加载。");
  const data: unknown = JSON.parse(raw);
  if (!Array.isArray(data)) throw new Error("复核记录格式无效。");
  if (data.length > 30 || !data.every((item) => Boolean(item && typeof item.id === "string"
    && Object.hasOwn(REVIEW_LABELS, item.status) && typeof item.note === "string"
    && item.note.length <= 2000 && typeof item.updated === "string" && validResult(item.result)))) {
    throw new Error("复核记录校验失败，原数据未被覆盖。");
  }
  return data as ReviewRecord[];
}
export function writeRecords(records: ReviewRecord[]) {
  if (records.length > 30) throw new Error("复核记录上限 30 条，请先导出并删除旧记录。");
  localStorage.setItem(KEY, JSON.stringify(records.map((item) => ({
    ...item, result: exportableResult(item.result),
  }))));
}
export function newRecord(result: Result): ReviewRecord {
  return { id: result.id, result, status: "pending", note: "", updated: new Date().toISOString() };
}
