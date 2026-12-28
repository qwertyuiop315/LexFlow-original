import type { Tone } from "./tone";

/** 鉴别结果。字段和手机端 Inspection.kt 一致，标签也照着它写，两边看到的说法才一样。 */

export type Media = "image" | "video" | "audio" | "text";
export type Arrival = "shared" | "picked" | "screenshot" | "screen" | "typed";
export type Verdict = "declared" | "clues" | "captured" | "nothing" | "unclear";
export type Basis = "credential" | "mark" | "trace" | "visible" | "model" | "quality";
export type Ploy =
  | "money" | "secret" | "hurry" | "hush" | "new-contact" | "lead-away" | "proxy" | "profit" | "authority" | "endorsement";

/** 看到了什么、能支持什么、不能判断什么。 */
export type Card = { id: string; basis: Basis; observation: string; support: string; limit: string; details?: string[] };
export type Inspection = {
  media: Media;
  arrival: Arrival;
  verdict: Verdict;
  cards: Card[];
  signs?: { ploy: Ploy; quote: string }[];
  engine?: string[];
  at: string;
};

export const MEDIA: Record<Media, string> = { image: "图片", video: "视频", audio: "语音", text: "文字" };

/** caution 有值，说明拿到的不是原文件。 */
export const ARRIVAL: Record<Arrival, { label: string; caution?: string }> = {
  shared: { label: "从别的应用分享来的" },
  picked: { label: "从手机里选的" },
  screenshot: { label: "屏幕截图", caution: "这是截图，不是原文件。文件里的标识都丢了，没找到标识说明不了什么。最好请求助人要一份原文件。" },
  screen: { label: "从屏幕上取的样", caution: "这是从屏幕上取的样，不是原文件。文件里的标识都丢了，没找到标识说明不了什么。最好请求助人要一份原文件。" },
  typed: { label: "复制来的文字", caution: "这是复制来的文字，没有原文件可以核对。是谁发的、什么时候发的，要另外问清楚。" },
};

/** 只说依据到了什么程度，没有「这是真的」这一档。 */
export const VERDICT: Record<Verdict, { label: string; tone: Tone }> = {
  declared: { label: "写明是 AI 生成", tone: "ok" },
  clues: { label: "有 AI 线索", tone: "near" },
  captured: { label: "有拍摄凭证", tone: "ok" },
  nothing: { label: "没看出 AI 痕迹", tone: "none" },
  unclear: { label: "没法判断", tone: "none" },
};

export const BASIS: Record<Basis, string> = {
  credential: "签名凭证", mark: "文件标识", trace: "文件痕迹", visible: "文字提示", model: "模型估计", quality: "材料情况",
};

export const PLOY: Record<Ploy, string> = {
  money: "要你转钱",
  secret: "要验证码、密码或共享屏幕",
  hurry: "催你马上办",
  hush: "不让你告诉别人",
  "new-contact": "换了号码或账号来找你",
  "lead-away": "引你去别的地方",
  proxy: "说自己办不了，让你代付代买",
  profit: "许诺稳赚或返利",
  authority: "自称熟人、领导、客服或公检法",
  endorsement: "搬出名人、专家或神效",
};
