import { api, apiErrorMessage } from "./api";
import { forensicRequest, submitDetection } from "./forensics";
import type { Media } from "./inspection";
import { visionRequest } from "./local-vision";
import { originFinding, pictureFinding, voiceFinding, type Finding, type OriginResult, type PictureRun, type VoiceRun } from "./review-cards";

/** 深度复核：把一份原文件交给工作台已有的几样检查。哪样没装、没跑成，如实说，其他的照跑。 */

export type Check = "picture" | "voice" | "origin";
/** 每样检查能不能跑。能跑的是空，不能跑的写明原因。 */
export type Readiness = Record<Check, string | null>;
export type Checkup = { findings: Finding[]; skipped: { check: Check; reason: string }[] };

/** 为哪次移交做的。检测记录和原文件归在它名下，它一结束，服务器就一起删。 */
type Purpose = { handoff: string; onProgress: (text: string) => void };

export const CHECKS: Record<Check, string> = { picture: "看画面，两个模型各看一遍", voice: "给声音打分，只供参考", origin: "查文件里的标识和凭证" };

/** 视频的画面和声音分开看：换了脸不一定换了声音。 */
export function checksFor(media?: Media): Check[] {
  if (media === "video") return ["picture", "voice", "origin"];
  if (media === "image") return ["picture", "origin"];
  return media === "audio" ? ["voice", "origin"] : [];
}

const NOT_INSTALLED = "这台工作台没装这个模型，没法复核";

/** 装没装看权重有多大，不看 ready：那是「已经读进内存」，头一次用之前都是假的。 */
export async function readiness(): Promise<Readiness> {
  const ready = (asking: Promise<string | null>) => asking.catch((error) => apiErrorMessage(error, "没有问到，先跳过"));
  const [picture, voice, origin] = await Promise.all([
    ready(visionRequest<{ engines: { id: string; bytes: number }[] }>("/aigc/status").then(({ engines }) =>
      ["general", "community"].every((id) => engines.some((engine) => engine.id === id && engine.bytes > 0)) ? null : NOT_INSTALLED)),
    ready(forensicRequest<{ models: { installed: boolean }[] }>("/audio/status").then(({ models }) =>
      models.every(({ installed }) => installed) ? null : NOT_INSTALLED)),
    ready(api<{ available: boolean; reason?: string }>("/v1/ai-origin/capabilities").then(({ available, reason }) =>
      available ? null : reason ?? "来源分析服务里没装读标识的程序，没法复核")),
  ]);
  return { picture, voice, origin };
}

/** 一样一样跑：这台工作台同一时间只跑一个模型。 */
export async function checkUp(media: Media, file: File, ready: Readiness, { handoff, onProgress }: Purpose): Promise<Checkup> {
  const run: Record<Check, () => Promise<Finding>> = {
    picture: async () => pictureFinding(await detect<PictureRun>(file, { handoff, kind: media, engine: "verify", frames: "12" }, onProgress)),
    voice: async () => voiceFinding(await detect<VoiceRun>(file, { handoff, kind: "audio" }, onProgress)),
    origin: async () => originFinding(await findOrigin(file)),
  };
  const done: Checkup = { findings: [], skipped: [] };
  for (const check of checksFor(media)) {
    onProgress(CHECKS[check]);
    try {
      if (ready[check]) done.skipped.push({ check, reason: ready[check] });
      else done.findings.push(await run[check]());
    } catch (error) {
      done.skipped.push({ check, reason: apiErrorMessage(error, "这一项没有跑成") });
    }
  }
  return done;
}

function detect<T extends { id: string; state: string }>(file: File, options: Record<string, string>, onProgress: Purpose["onProgress"]) {
  const form = new FormData();
  form.append("file", file);
  for (const [name, value] of Object.entries(options)) form.append(name, value);
  return submitDetection<T>(form, {
    onProgress: ({ label, completed, total }) => onProgress(total ? `${label}，${completed} / ${total}` : label),
  });
}

async function findOrigin(file: File) {
  const base = "/v1/ai-origin";
  const material = await api<{ id: string }>(`${base}/materials`, { method: "POST", body: file });
  let run = await api<{ id: string; state: string }>(`${base}/runs`, {
    method: "POST", body: JSON.stringify({ operation_id: crypto.randomUUID(), material_id: material.id }),
  });
  while (run.state === "queued" || run.state === "running") {
    await new Promise((resolve) => window.setTimeout(resolve, 400));
    run = await api(`${base}/runs/${run.id}`);
  }
  try {
    if (run.state !== "completed") throw new Error("来源分析没有跑完，请再试一次。");
    return await api<OriginResult>(`${base}/runs/${run.id}/results`);
  } finally {
    // 结果拿到就删原文件。没删成也不要紧，那边隔天自己会清。
    await api(`${base}/runs/${run.id}`, { method: "DELETE" }).catch(() => undefined);
  }
}
