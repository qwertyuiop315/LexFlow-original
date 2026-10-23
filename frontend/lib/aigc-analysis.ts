import { visionRequest } from "@/lib/local-vision";
import { submitDetection, type DetectionProgress } from "@/lib/forensics";

export type ExternalProvider = "illuminarty";
export type ExternalResult = {
  provider: ExternalProvider;
  mode: "live" | "demo";
  ai_probability: number;
  generator_prediction: string;
  model_confidence: number;
  processing_ms: number;
  image_sha256?: string;
  source_url?: string;
  detail?: { ai_score: number; human_score: number; generator_scores: Record<string, number> };
  disclaimer?: string;
};
export type ExternalStatus = {
  provider: ExternalProvider;
  configured: boolean;
  mode: "live" | "demo" | "unavailable";
  endpoint: string;
  message: string;
};

export async function fetchExternalStatus(provider: ExternalProvider = "illuminarty"): Promise<ExternalStatus> {
  return visionRequest<ExternalStatus>(`/aigc/external/status?provider=${provider}`);
}

export async function runExternalAnalysis(data: Blob, provider: ExternalProvider = "illuminarty"): Promise<ExternalResult> {
  return visionRequest<ExternalResult>(`/aigc/external?provider=${provider}`, {
    method: "POST",
    body: data,
    headers: { "Content-Type": "image/jpeg" },
  });
}

export async function runExternalAnalysisByUrl(url: string, provider: ExternalProvider = "illuminarty"): Promise<ExternalResult> {
  return visionRequest<ExternalResult>(`/aigc/external?provider=${provider}`, {
    method: "POST",
    body: JSON.stringify({ url }),
    headers: { "Content-Type": "application/json" },
  });
}

export type Engine = "general" | "face" | "community" | "verify";
export type Source = {
  id: string; title: string; kind: string; path: string; original: string; label: string;
  category: string; engine: string; repository: string; license: string; sha256: string;
  source: string; revision: string; preview_sha256: string; family?: string;
  collection?: string; archive_entry?: string; source_repository?: string;
  commercial_clearance?: string;
  h264_path?: string; h264_sha256?: string;
};
export type Frame = {
  synthetic_score: number; processing_ms: number; frame_sha256: string; model_sha256: string;
  interpretation: string; band: string; engine: string; time: number; thumbnail: string;
  width?: number; height?: number;
  model_scores?: { general: number; community: number };
};
export type Validation = {
  scope: string; count: number; correct: number; real_count: number;
  false_positives: number; holdout_count: number; holdout_correct: number; split_sha256?: string;
};
export type Model = {
  id: string; name: string; license: string; scope: string; bytes?: number; sha256: string; revision: string; source: string;
  validation?: Validation;
  components?: Model[];
};
export type QualityMetrics = {
  confusion: { tp: number; fp: number; tn: number; fn: number };
  count: number; correct: number; fakes: number; realCount: number;
  accuracy: number | null; realVideoFPR: number | null; generatedRecall: number | null;
  precision: number | null; recall: number | null; f1: number | null;
  holdoutAccuracy: number | null; holdoutCount: number; holdoutCorrect: number; smallSample: boolean;
};
// Pure, side-effect-free derivation of a confusion matrix + quality metrics from the
// real /vision/aigc/status validation object. Fabricates nothing: every value is computed
// from the supplied counts, and any metric whose denominator is missing/zero returns null.
export function deriveQualityMetrics(validation?: Validation | null): QualityMetrics | null {
  if (!validation) return null;
  const { count, correct, real_count, false_positives, holdout_count, holdout_correct } = validation;
  const finite = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n) && n >= 0;
  if (![count, correct, real_count, false_positives].every(finite)) return null;
  const fakes = count - real_count;
  const tn = real_count - false_positives;
  const tp = correct - tn;
  const fn = fakes - tp;
  const fp = false_positives;
  const ratio = (num: number, den: number) => (den > 0 ? num / den : null);
  const accuracy = ratio(correct, count);
  const realVideoFPR = ratio(false_positives, real_count);
  const generatedRecall = ratio(tp, fakes);
  const precision = ratio(tp, tp + fp);
  const recall = generatedRecall;
  const f1 = precision !== null && recall !== null && precision + recall > 0
    ? (2 * precision * recall) / (precision + recall) : null;
  const holdoutAccuracy = finite(holdout_correct) && finite(holdout_count) ? ratio(holdout_correct, holdout_count) : null;
  const smallSample = !(finite(holdout_count) && holdout_count >= 30);
  return {
    confusion: { tp, fp, tn, fn }, count, correct, fakes, realCount: real_count,
    accuracy, realVideoFPR, generatedRecall, precision, recall, f1,
    holdoutAccuracy, holdoutCount: holdout_count, holdoutCorrect: holdout_correct, smallSample,
  };
}
export type Result = {
  id: string; frames: Frame[]; engine: Engine; source: Source; sha256: string; duration: number;
  created: string; model: Model; complete: boolean; server_run?: boolean; result_sha256?: string; limitations?: string[];
  excluded_samples?: { time: number; reason: string }[];
  cross_check?: { band: string; rule: string; samples: number; agreement_samples: number; opposed_samples: number;
    models: Record<"general" | "community", { median: number | null; high: number; low: number }> };
  sampling: { requested: number; strategy: string; preview_sha256: string; preview_is_derived: boolean; decoder?: string };
};
export const boundary = "图像分类器逐帧视觉初筛。分数未校准，不是 AI 内容百分比或真实性证明。未分析音频与文本。";
export const medianScore = (frames: Frame[]) => {
  const values = frames.map((f) => f.synthetic_score).sort((a, b) => a - b);
  return values.length ? (values[Math.floor((values.length - 1) / 2)] + values[Math.floor(values.length / 2)]) / 2 : 0;
};
export function verdictLabel(result: Result) {
  return evidenceReport(result).title;
}
export function evidenceReport(result: Result) {
  const frames = result.frames, count = frames.length, score = medianScore(frames);
  const high = frames.filter((f) => result.cross_check ? f.band === "high" : f.synthetic_score >= .8).length;
  const low = frames.filter((f) => result.cross_check ? f.band === "low" : f.synthetic_score <= .2).length;
  const peak = frames.reduce((best, f, index) => f.synthetic_score > (frames[best]?.synthetic_score ?? -1) ? index : best, 0);
  const mixed = high > 0 && low > 0;
  const accounted = count + (result.excluded_samples?.length || 0);
  const band = result.complete && !count ? "insufficient" : !result.complete || accounted !== result.sampling.requested ? "pending" : result.cross_check ? result.cross_check.band : mixed ? "uncertain" : score >= .8 ? "high" : score <= .2 ? "low" : "uncertain";
  const title = band === "insufficient" ? "未发现适用的人脸，无法形成检测结论" : band === "pending" ? "检验尚未完成" : result.cross_check && band === "uncertain" ? "双模型或片段信号存在分歧，需人工复核" : mixed ? "片段信号存在分歧" : band === "high" ? "检出合成视觉信号" : band === "low" ? "未检出稳定合成信号" : "现有信号无法可靠判定";
  const summary = band === "insufficient" ? "采样中没有可检测的人脸，已保存原件和范围限制。请使用通用图像模型或补充包含清晰人脸的原件。" : band === "pending" ? "当前记录不形成完整结论。"
    : result.cross_check ? `${count} 个采样中，${result.cross_check.agreement_samples} 个得到双模型一致判断，${result.cross_check.opposed_samples} 个模型判断相反。两个模型分数分别保留；待定或冲突采样需要人工复核。`
    : mixed ? `${count} 个采样中，${high} 个高分、${low} 个低分。片段间信号不一致，不能将局部输出推及整个文件。`
    : band === "high" ? `${count} 个采样中，${high} 个达到高分区间。模型输出支持存在合成视觉线索，尚不足以确认生成来源或篡改部位。`
    : band === "low" ? `${count} 个采样中，${low} 个处于低分区间。未发现稳定的合成视觉信号；不能据此排除 AI 生成或局部编辑。`
    : `${count} 个采样中，${count - high - low} 个落在不确定区间。证据强度不足，暂不作真假判断。`;
  const actions = band === "high" || mixed
    ? ["复核高分采样及其前后片段", "核对原始文件、生成记录与编辑工程"]
    : ["补充原始文件及拍摄 / 创作来源", "结合其他检测工具与人工复核"];
  const limitations = [
    "逐帧图像分类，未检测音频、身份或时序物理一致性。",
    "分数未校准，不是 AI 含量、真实性概率或侵权结论。",
  ];
  limitations.push(...(result.limitations || []));
  if (result.source.kind === "video") limitations.push(`仅覆盖 ${count} 个离散时间点，未检片段可能包含局部编辑。`);
  if (result.sampling.preview_is_derived) limitations.push("采样来自兼容副本，转码可能改变检测信号。");
  if (result.engine === "face") limitations.push("人脸定位、裁剪与分类流程尚无独立业务验证。");
  if (result.model.validation) {
    const v = result.model.validation;
    limitations.push(`该模型公开视频原件对照 ${v.correct}/${v.count}，保留组 ${v.holdout_correct}/${v.holdout_count}；不是独立生产验证，不能单独用于定性。`);
  }
  return { version: 2, band, title, summary, score, count, high, low, uncertain: count - high - low, mixed, peak, actions, limitations };
}
// Evidence-artifact archiving (Prompt 04 案件回流): the fixed set of purposes a
// reviewer can tag an archived detection with, kept next to the type so the
// <select> options and the union type never drift apart.
export const ARCHIVE_PURPOSES = ["真实性初筛", "来源核验", "侵权比对辅助", "其他"] as const;
export type EvidenceArchivePurpose = (typeof ARCHIVE_PURPOSES)[number];
// Request body accepted by POST /cases/{id}/evidence-artifacts for an AIGC
// detection. Metadata only — never raw media, base64, or thumbnails.
export type EvidenceArtifactBody = {
  artifact_type: "detection";
  title: string;
  source_type: "upload" | "benchmark";
  original_filename: string;
  source_sha256: string;
  model_hash: string;
  engine: string;
  dimensions?: string;
  storage_policy: "browser_only";
  operation_id: string;
  payload: {
    schema_version: "aigc.archive.v1";
    purpose: EvidenceArchivePurpose;
    median: number;
    frames: number;
    sampling: Result["sampling"];
    model: { name: string; revision: string; sha256: string };
    verdict: string;
    band: string;
  };
};
// Pure, side-effect-free mapping from a completed Result to the evidence-artifact
// create body. Carries only derived metadata and integrity fingerprints; the
// operation_id (= result.id) makes re-archiving idempotent on the backend.
export function buildEvidencePayload(result: Result, purpose: EvidenceArchivePurpose): EvidenceArtifactBody {
  const report = evidenceReport(result);
  const firstFrame = result.frames[0];
  const dimensions = firstFrame?.width && firstFrame?.height ? `${firstFrame.width}x${firstFrame.height}` : undefined;
  return {
    artifact_type: "detection",
    title: `AI 成分分析 · ${result.source.title}`,
    source_type: result.source.repository === "本地上传" ? "upload" : "benchmark",
    original_filename: result.source.title,
    source_sha256: result.sha256,
    model_hash: result.model.sha256,
    engine: result.model.name,
    dimensions,
    storage_policy: "browser_only",
    operation_id: result.id,
    payload: {
      schema_version: "aigc.archive.v1",
      purpose,
      median: medianScore(result.frames),
      frames: result.frames.length,
      sampling: result.sampling,
      model: { name: result.model.name, revision: result.model.revision, sha256: result.model.sha256 },
      verdict: report.title,
      band: report.band,
    },
  };
}
export function reportMarkdown(result: Result) {
  const report = evidenceReport(result);
  const title = result.source.title.replace(/[\r\n]/g, " ");
  return [
    "# LexFlow 视觉检验记录", "", `文件：${title}`, `记录时间：${result.created}`,
    `记录编号：${result.id}`, "", `## ${report.title}`, report.summary, "",
    `${result.cross_check ? "SigLIP 分数中位数（双模型不取平均）" : "模型分数中位数"}：${report.count ? report.score.toFixed(4) : "无适用采样"}（未校准，非真实性概率）`,
    `采样：${report.count}；高分：${report.high}；不确定：${report.uncertain}；低分：${report.low}`,
    "展示区间：低分 <=0.2；高分 >=0.8。预设区间，未经业务校准。", "",
    ...(result.cross_check ? ["## 双模型交叉复核", `一致采样 ${result.cross_check.agreement_samples}/${result.cross_check.samples}；相反判断 ${result.cross_check.opposed_samples}`,
      ...Object.entries(result.cross_check.models).map(([key, value]) => `${key === "general" ? "SigLIP" : "Community"}：中位分数 ${value.median?.toFixed(6) ?? "无适用采样"}；高分 ${value.high}；低分 ${value.low}`), ""] : []),
    "## 采样记录", `| 时间（秒） | ${result.cross_check ? "SigLIP / Community" : "模型分数"} | 帧 SHA-256 |`, "| --- | --- | --- |",
    ...result.frames.map((f) => `| ${f.time.toFixed(3)} | ${f.model_scores ? `${f.model_scores.general.toFixed(6)} / ${f.model_scores.community.toFixed(6)}` : f.synthetic_score.toFixed(6)} | ${f.frame_sha256} |`),
    "", "## 建议复核", ...report.actions.map((s) => `- ${s}`), "",
    "## 方法与边界", ...report.limitations.map((s) => `- ${s}`),
    `- 检测器：${result.model.name}`, `- 模型版本：${result.model.revision}`,
    `- 模型 SHA-256：${result.model.sha256}`, `- 原件 SHA-256：${result.sha256}`,
    ...(result.model.components || []).map((component) => `- 组成模型：${component.name}；版本：${component.revision}；SHA-256：${component.sha256}`),
    `- 采样输入 SHA-256：${result.sampling.preview_sha256}`,
    `- 采样方法：${result.sampling.strategy}；解码器：${result.sampling.decoder || "browser-video-v1"}`,
    "", "## 来源记录（不参与推理）",
    `来源：${result.source.repository}；许可：${result.source.license}`,
    `原始标签：${result.source.label === "fake" ? "生成 / 篡改" : result.source.label === "real" ? "真实来源对照" : "未知"}`,
    "", "本记录由确定性规则整理模型输出，并非司法鉴定意见。", "",
  ].join("\n");
}
export function exportableResult(result: Result) {
  const uploaded = result.source.repository === "本地上传";
  return {
    ...result, source: { ...result.source, path: uploaded ? "" : result.source.path, original: uploaded ? "" : result.source.original },
    frames: result.frames.map(({ thumbnail, ...frame }) => frame), boundary,
    decision_thresholds: { low: .2, high: .8 }, summary_score: result.frames.length ? medianScore(result.frames) : null, report: evidenceReport(result),
    summary_score_engine: result.cross_check ? "general" : result.engine,
  };
}
export function validateUpload(file: File) {
  const image = /\.(jpg|jpeg|png|webp)$/i.test(file.name);
  const video = /\.(mp4|webm|mov|m4v|avi|mkv)$/i.test(file.name);
  if (!image && !video) throw new Error("这里支持视频与图片。录音请前往‘音频仿声检测’；文本暂不提供 AI 真伪结论。");
  if (!file.size || file.size > (image ? 20 : 200) * 1024 * 1024) throw new Error(image ? "图片需非空且不超过 20 MB。" : "视频需非空且不超过 200 MB。");
  return image ? "image" : "video";
}
export function uploadSource(file: File): Source {
  const kind = validateUpload(file);
  const path = URL.createObjectURL(file);
  return { id: crypto.randomUUID(), title: file.name, kind, path, original: path,
    label: "unknown", category: "待检测", engine: "general", repository: "本地上传", license: "使用者提供",
    sha256: "", preview_sha256: "", revision: "", source: "" };
}
export function preferredPreview(source: Source) {
  if (source.kind !== "video" || source.repository === "本地上传") return source.path;
  return document.createElement("video").canPlayType('video/mp4; codecs="avc1.42E01E"') ? source.h264_path || source.original : source.path;
}
const assertActive = (signal: AbortSignal) => { if (signal.aborted) throw new DOMException("Cancelled", "AbortError"); };
async function hash(blob: Blob) {
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), (v) => v.toString(16).padStart(2, "0")).join("");
}
async function fetchBlob(url: string, signal: AbortSignal) {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`素材读取失败（${response.status}）。`);
  const blob = await response.blob();
  if (blob.size > 200 * 1024 * 1024) throw new Error("素材超过 200 MB。");
  return blob;
}
export async function runAnalysis({
  source, engine, framesCount, file, signal, onStage, onResult, onProgress,
}: {
  source: Source; engine: Engine; framesCount: number; file?: File | null; previewPath?: string;
  signal: AbortSignal; onStage: (stage: string, progress: number) => void; onResult?: (result: Result) => void;
  onProgress?: (progress: DetectionProgress) => void;
}): Promise<Result> {
  if (![6, 12, 24].includes(framesCount)) throw new Error("采样帧数不合法。");
  assertActive(signal); onStage("核对源文件", 0);
  onProgress?.({ stage: "source", label: "读取原件与核对完整性", completed: 0, total: 0 });
  const original = file || await fetchBlob(source.original, signal);
  const sha256 = await hash(original); assertActive(signal);
  if (source.sha256 && source.sha256 !== sha256) throw new Error("原件哈希不匹配，已停止分析。");
  const form = new FormData();
  form.append("file", original, file?.name || source.original.split("/").pop() || source.title);
  form.append("kind", source.kind === "video" ? "video" : "image"); form.append("engine", engine); form.append("frames", String(framesCount));
  const saved = await submitDetection<Omit<Result, "source" | "sha256"> & { source_sha256: string; state: string; progress?: DetectionProgress }>(form, {
    signal, onProgress: (value) => {
      onStage(value.total ? `${value.label} · ${value.completed}/${value.total} ${value.unit || ""}` : value.label,
        value.stage === "complete" ? 100 : value.stage === "inference" && value.total ? Math.round(value.completed / value.total * 100) : 0);
      onProgress?.(value);
    },
  });
  assertActive(signal);
  if (saved.state !== "complete" || saved.source_sha256 !== sha256 || !saved.complete) throw new Error("检测记录尚未完整保存。");
  const result: Result = { ...saved, sha256, source, server_run: true };
  onStage("本地检测记录已保存", 100); onResult?.(result);
  return result;
}
