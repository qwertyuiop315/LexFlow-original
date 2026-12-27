import { API_BASE, apiAccessHeaders } from "@/lib/api";

const cloudDeployment = process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET === "vercel";

export type AudioSegment = { start: number; end: number; score: number | null; band: string; speech_fraction: number; rms_dbfs: number; clipping_fraction: number; excluded_reason: string; repeated_padding: boolean; pcm_sha256: string };
export type RunReview = { id: string; reviewer: string; decision: string; note: string; created: string };
export type DetectionProgress = { stage: string; label: string; completed: number; total: number; unit?: string; elapsed_ms?: number };
export type ForensicRun = {
  id: string; kind: "audio" | "image" | "video"; filename: string; created: string; state: string; error?: string;
  source_sha256: string; result_sha256: string; duration: number; processing_ms: number;
  model: { name: string; sha256: string; revision: string; license: string; source: string };
  summary?: { title: string; band: string; median: number | null; high: number; low: number; uncertain: number; excluded?: number; coverage?: number; mixed?: boolean };
  segments?: AudioSegment[]; limitations?: string[]; reviews: RunReview[];
  progress?: DetectionProgress;
};

export async function forensicRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}/vision/forensics${path}`, { ...init, headers: { ...apiAccessHeaders(), ...init.headers }, cache: "no-store" });
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `检测服务返回 ${response.status}`);
  return body;
}

function pauseForProgress(signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); signal?.removeEventListener("abort", abort); reject(new DOMException("已停止等待", "AbortError")); };
    const timer = setTimeout(() => { signal?.removeEventListener("abort", abort); resolve(); }, cloudDeployment ? 1500 : 350);
    if (signal?.aborted) abort(); else signal?.addEventListener("abort", abort, { once: true });
  });
}

export async function submitDetection<T extends { id: string; state: string; error?: string; progress?: DetectionProgress }>(
  form: FormData, { signal, onProgress, onSaved }: { signal?: AbortSignal; onProgress?: (progress: DetectionProgress) => void; onSaved?: (run: string) => void } = {},
): Promise<T> {
  form.set("background", "true");
  onProgress?.({ stage: "upload", label: "上传原件并保留完整文件", completed: 0, total: 0 });
  let result = await forensicRequest<T>("/runs", { method: "POST", body: form, signal });
  onSaved?.(result.id);
  const started = Date.now();
  while (result.state === "running") {
    if (result.progress) onProgress?.(result.progress);
    if (Date.now() - started > (cloudDeployment ? 1_100_000 : 180_000)) throw new Error("等待时间较长；原件和任务已保存，请稍后查看检测记录。");
    await pauseForProgress(signal);
    result = await forensicRequest<T>(`/runs/${result.id}`, { signal });
  }
  if (result.state !== "complete") throw new Error(result.error || "本次检测失败，未生成结论。");
  if (result.progress) onProgress?.(result.progress);
  return result;
}

/** 连原件一起删。已经归档到案件的由服务器留着，早就没有的也算删好了。 */
export async function deleteRun(run: string) {
  const response = await fetch(`${API_BASE}/vision/forensics/runs/${run}`, { method: "DELETE", headers: apiAccessHeaders() });
  if (!response.ok && response.status !== 404 && response.status !== 409) throw new Error("复核用的原文件没有删掉，请再试一次。");
}

export async function forensicFile(runId: string, format: "pdf" | "zip" | "html" | "txt" | "json" | "original") {
  const path = format === "original" ? `/runs/${runId}/original` : `/runs/${runId}/report?format=${format}`;
  const response = await fetch(`${API_BASE}/vision/forensics${path}`, { headers: apiAccessHeaders(), cache: "no-store" });
  if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail || "导出失败"); }
  return response.blob();
}

export async function downloadForensicFile(run: Pick<ForensicRun, "id" | "filename">, format: "pdf" | "zip" | "html" | "txt" | "json" | "original") {
  const blob = await forensicFile(run.id, format);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = format === "original" ? run.filename : `LexFlow-${run.id}.${format}`;
  document.body.appendChild(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
