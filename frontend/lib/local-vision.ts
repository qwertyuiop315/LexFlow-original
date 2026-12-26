import { API_BASE, apiAccessHeaders } from "@/lib/api";
import { OPEN_SOURCE_FORENSIC_SAMPLES } from "@/lib/open-source-forensic-samples";
import { TYPICAL_VIDEO_SAMPLES } from "@/lib/video-samples";
import previews from "@/lib/vision-previews.json";

export type VisionMode = "combined" | "faces" | "objects";
export type Detection = {
  track_id: string;
  label: string;
  label_zh: string;
  box: [number, number, number, number];
  score: number;
  predicted: boolean;
  model: string;
};
export type FrameResult = {
  session_id: string;
  timestamp: number;
  sequence: number;
  width: number;
  height: number;
  frame_sha256: string;
  detections: Detection[];
  timing: { decode_ms: number; inference_ms: number; tracking_ms: number; total_ms: number };
};
export type VisionStatus = {
  ready: boolean;
  enabled: boolean;
  runtime: string;
  tracker: string;
  threads: number;
  active_sessions: number;
  load_ms: number;
  models: { name: string; file: string; bytes: number; license: string; dataset: string; sha256?: string }[];
  accuracy: { status: string; target: number };
};
export type VisionSource = {
  id: string; title: string; path: string; repository: string; license: string; sha256: string;
  previewPath?: string; previewSha256?: string;
};
export const VISION_SAMPLES: VisionSource[] = [
  ...OPEN_SOURCE_FORENSIC_SAMPLES.filter((s) => s.id === "idforge-face-rvc-1" || s.id === "idforge-lip-tts-1")
    .map((s) => ({ ...s, title: s.id === "idforge-face-rvc-1" ? "人物访谈 · 复合伪造基准" : "人物特写 · 唇形基准" })),
  ...TYPICAL_VIDEO_SAMPLES.filter((s) => ["chug-short-source", "chug-chain-source", "stall-real-source"].includes(s.id))
    .map((s) => ({ ...s, title: s.title })),
].map((source) => {
  const preview = previews[source.id as keyof typeof previews];
  return { ...source, previewPath: preview?.path, previewSha256: preview?.sha256 };
});

export async function visionRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const abort = new AbortController();
  const cancel = () => abort.abort();
  init.signal?.addEventListener("abort", cancel, { once: true });
  if (init.signal?.aborted) cancel();
  const requestTimeout = process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET === "vercel"
    ? 115_000
    : path.includes("/frames?") ? 5000 : path.includes("/sample-video?") ? 60_000 : 30_000;
  const timeout = window.setTimeout(() => abort.abort(), requestTimeout);
  try {
    const response = await fetch(`${API_BASE}/vision${path}`, {
      ...init, signal: abort.signal, headers: { ...apiAccessHeaders(), ...init.headers },
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const error = new Error(typeof data.detail === "string" ? data.detail : `检测服务返回 ${response.status}`) as Error & { status: number };
      error.status = response.status;
      throw error;
    }
    return response.status === 204 ? undefined as T : await response.json();
  } catch (error) {
    if (abort.signal.aborted && !init.signal?.aborted) throw new Error("检测请求超时，请稍后重试。");
    throw error;
  } finally {
    window.clearTimeout(timeout);
    init.signal?.removeEventListener("abort", cancel);
  }
}

export function createVisionSession() {
  let clientId: string;
  try {
    clientId = sessionStorage.getItem("lexflow:vision-client") || crypto.randomUUID();
    sessionStorage.setItem("lexflow:vision-client", clientId);
  } catch {
    clientId = crypto.randomUUID();
  }
  return visionRequest<VisionStatus & { session_id: string }>(
    `/sessions?client_id=${encodeURIComponent(clientId)}`, { method: "POST" },
  );
}

export function percentile(values: number[], p = 0.95) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.max(0, Math.ceil(sorted.length * p) - 1)];
}

export function timestamp(value: number) {
  const time = Number.isFinite(value) ? Math.max(0, value) : 0;
  return `${String(Math.floor(time / 60)).padStart(2, "0")}:${(time % 60).toFixed(1).padStart(4, "0")}`;
}

/** 导出标记图的框线与标签底色，和页面上的叠加框一致：人脸蓝、人物黄、物体白。 */
export function trackColor(label: string) {
  return label === "face" ? "#2140ff" : label === "person" ? "#ffce3a" : "#ffffff";
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 3000);
}

export function canvasBlob(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error("视频帧编码失败。")), "image/jpeg", 0.82);
  });
}

export function drawDetections(context: CanvasRenderingContext2D, result: FrameResult) {
  const { width, height } = context.canvas;
  const font = Math.max(12, Math.round(width / 60));
  context.font = `600 ${font}px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif`;
  for (const detection of result.detections) {
    const [x1, y1, x2, y2] = detection.box;
    const x = x1 * width, y = y1 * height;
    context.strokeStyle = trackColor(detection.label);
    context.fillStyle = trackColor(detection.label);
    context.lineWidth = 2;
    context.setLineDash(detection.predicted ? [6, 4] : []);
    context.strokeRect(x, y, (x2 - x1) * width, (y2 - y1) * height);
    const label = `${detection.label_zh} #${detection.track_id} ${detection.predicted ? "预测" : `${Math.round(detection.score * 100)}%`}`;
    const textWidth = context.measureText(label).width + 10;
    const left = Math.max(0, Math.min(x, width - textWidth));
    const top = Math.max(font + 7, y);
    context.fillRect(left, top - font - 7, textWidth, font + 7);
    context.fillStyle = detection.label === "face" ? "#ffffff" : "#0f1014";
    context.fillText(label, left + 5, top - 5);
  }
  context.setLineDash([]);
}
