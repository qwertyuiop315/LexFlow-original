import { normalizeProductStatus, type ProductStatus } from "./ui-config";

/** 全站只有五种状态色：已确认、待确认、需处理、系统草稿、未开始。 */
export type Tone = "ok" | "near" | "miss" | "draft" | "none";

const TONES: Record<ProductStatus, Tone> = {
  human_confirmed: "ok",
  pending_review: "near",
  rerun_required: "miss",
  failed: "miss",
  ai_generated: "draft",
  expired: "none",
  unavailable: "none",
};

export function statusTone(status: string): Tone {
  if (status in TONES) return TONES[status as ProductStatus];
  const normalized = normalizeProductStatus(status);
  return normalized ? TONES[normalized] : "none";
}
