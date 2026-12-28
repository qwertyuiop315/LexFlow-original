import type { ForensicRun } from "./forensics.ts";
import type { Card } from "./inspection.ts";
import type { Reading } from "./review-rules.ts";

/** 把工作台三种检查的结果写成证据卡，格式和手机的一样。reading 为空的只给人看，不参与定结论。 */

export type Finding = { card: Card; reading: Reading | null; engine: string[]; run?: string };

type Scores = { median: number; high: number; low: number };
export type PictureRun = Pick<ForensicRun, "id" | "kind" | "result_sha256" | "state"> & {
  cross_check: { band: string; samples: number; agreement_samples: number; opposed_samples: number; models: { general: Scores; community: Scores } };
  frames: { time: number; model_scores: { general: number; community: number } }[];
  model: { components: { id: string; name: string; revision: string }[] };
};
export type VoiceRun = Pick<ForensicRun, "id" | "result_sha256" | "state" | "summary" | "segments" | "model">;
export type OriginResult = {
  engine: string;
  signals: { source: string; kind: string; field: string | null; description: string; validation: string; ingredient: boolean }[];
};

const READINGS: Record<string, Reading> = { high: "high", low: "low" };
const SCALE = "满分 1 分，越高越像 AI";
const points = (score: number) => `${score.toFixed(2)} 分`;
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
const record = ({ id, result_sha256 }: { id: string; result_sha256: string }) => [`工作台检测记录 ${id}`, `结果指纹 ${result_sha256}`];
const named = ({ name, revision }: { name: string; revision: string }) => `${name}（${revision.slice(0, 8)}）`;

/** 画面：两个模型各看各的，对得上才算数。 */
export function pictureFinding(run: PictureRun): Finding {
  const { band, samples, agreement_samples: agreed, opposed_samples: opposed, models: { general, community } } = run.cross_check;
  const video = run.kind === "video";
  const told = video
    ? `抽了 ${samples} 帧，两个看画面的模型各看一遍，中位数是 ${points(general.median)}和 ${points(community.median)}`
    : `两个看画面的模型分别给了 ${points(general.median)}和 ${points(community.median)}`;
  const split = opposed ? "说法相反" : "说不准";
  const verdict = band === "high" ? "都偏高" : band === "low" ? "都偏低" : video ? `有 ${opposed || samples - agreed} 帧${split}` : split;
  return {
    reading: READINGS[band] ?? "unsure",
    engine: run.model.components.map(named),
    run: run.id,
    card: {
      id: "desk-picture",
      basis: "model",
      observation: `${told}，${verdict}。${SCALE} 做的画面。`,
      support: {
        high: "两个分开训练的模型都看到了和 AI 画面相似的痕迹，可以作为进一步核实的理由。",
        low: "两个模型都没看出 AI 画面常有的痕迹。这不等于是真的：新工具做的画面，它们可能认不出来。",
      }[band] ?? "两个模型没有说到一起，支持不了任何一边。可以先看看分数相差大的那几处。",
      limit: "这是模型给的分数，不是概率，压缩、滤镜、翻拍都会影响。两个模型看的是整个画面像不像 AI 生成，不是专门查换脸的"
        + `${video ? "，没抽到的画面也没有看" : ""}。不能单独说明是 AI 做的，更不能说明是谁做的。`,
      details: [
        ...run.frames.map(({ time, model_scores }) => `${video ? `${clock(time)}.${Math.floor(time * 10) % 10} 这一帧，` : ""}SigLIP ${points(model_scores.general)}，Community ${points(model_scores.community)}`),
        ...record(run),
      ],
    },
  };
}

/**
 * 声音：分数只列出来，不拿它下结论。
 *
 * 拿 30 段公开的真人录音试过，22 段也得了 0.8 分以上，和合成语音分不开，见 evaluation/inspect。
 */
export function voiceFinding(run: VoiceRun): Finding {
  const { band, median, high, low, coverage = 0 } = run.summary!;
  const segments = run.segments ?? [];
  const scored = segments.filter(({ score }) => score !== null).length;
  return {
    reading: null,
    engine: [named(run.model)],
    run: run.id,
    card: {
      id: "desk-voice",
      basis: "model",
      observation: band === "insufficient" || median === null
        ? `每 4 秒左右听一段，只有 ${Math.round(coverage * 100)}% 的时间能打分，其余听不清有人说话。`
        : `每 4 秒左右听一段，给 ${scored} 段打了分，中位数是 ${points(median)}，${high} 段在 0.8 分以上，${low} 段在 0.2 分以下。${SCALE} 合成或变声。`,
      support: "支持不了任何一边，不参与结论。可以按分数挑几段，请人对着本人的录音听。",
      limit: "我们拿 30 段真人录音试过，22 段也得了 0.8 分以上。开头有没有一段安静，就能让分数差出很多。真要证明是仿声，请找司法鉴定机构比对声音。",
      details: [
        ...segments.map(({ start, end, score, excluded_reason }) => `${clock(start)} 到 ${clock(end)}，${score === null ? `没有打分，${excluded_reason}` : points(score)}`),
        ...record(run),
      ],
    },
  };
}

/** 几种标识的名字，换成不懂技术的人也认得的说法；原来的字段名留在细节里。 */
const MARKS: [RegExp, string][] = [
  [/^c2pa/i, "签名凭证"],
  [/AIGC/i, "国家标准规定的 AI 标识"],
  [/DigitalSourceType/i, "国际通用的 AI 来源标注"],
];
const markName = ({ field, source }: OriginResult["signals"][number]) => MARKS.find(([pattern]) => pattern.test(`${source} ${field}`))?.[1] ?? field ?? source.toUpperCase();

/**
 * 文件里的标识和签名凭证。写明是 AI 的才算数。
 *
 * 来源分析服务还会猜有没有隐形水印，普通的渐变图它也会报，所以只列出来，不拿它下结论。
 */
export function originFinding({ engine, signals }: OriginResult): Finding {
  const written = signals.filter(({ kind, ingredient, validation }) => kind === "declaration" && !ingredient && validation !== "invalid");
  const credential = written.some(({ source }) => source.toLowerCase() === "c2pa");
  const broken = signals.some(({ validation }) => validation === "invalid");
  const reused = signals.some(({ ingredient }) => ingredient);
  const guessed = signals.filter(({ kind }) => kind !== "declaration").length;
  const notes = [
    broken && "签名凭证验证不通过，签名以后文件可能被改过。",
    reused && "用到的素材里有 AI 标识，说的是素材，不是这个文件。",
    guessed > 0 && `另外有 ${guessed} 处只是推测的痕迹，常有误报，没有算进结论。`,
  ].filter(Boolean).join("");
  return {
    reading: written.length ? "declared" : null,
    engine: [engine],
    card: {
      id: "desk-origin",
      basis: credential ? "credential" : "mark",
      observation: (written.length
        ? `文件里写明是 AI 生成，写在${Array.from(new Set(written.map(markName))).join("和")}里。`
        : "没有找到写明是 AI 的标识或凭证。") + notes,
      support: written.length
        ? "标识和凭证是随文件写进去的，可以当场打开文件核对原文，直接支持「这个文件是 AI 生成的」。"
        : "支持不了任何一边。转发、截图、压缩都会把标识弄丢。",
      limit: written.length
        ? "标识可以改，也可以删。它说明不了是谁做的，也说明不了 AI 做了多少。"
        : "没找到标识，不等于不是 AI 做的，更不等于是真的。",
      details: signals.map(({ field, source, description }) => `${field ?? source}：${description}`),
    },
  };
}
