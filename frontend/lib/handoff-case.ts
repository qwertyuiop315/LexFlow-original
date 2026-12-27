import { ARRIVAL, MEDIA, VERDICT } from "./inspection.ts";
import { WHO, proof, type CasePacket, type Material, type Review } from "./handoff-packet.ts";

/** 把手机交来的一件事写成工作台建案要的样子。 */

/** 脸和声音被人用了、有人拿它冒充或带货：都是同一种核验。 */
const LIKENESS = ["likeness", "impostor", "goods"];

/**
 * 能落到「内容核验」任务的，就用那边的案件类型（见后端 content_matters.py），其余的是普通案件。
 * 只有录音的算声音权益；脸和声音都有的算换脸，录音的检测记录一样会归档进去。
 */
export function caseType({ playbook = "", materials }: CasePacket) {
  const has = (...media: Material["media"][]) => materials.some((material) => media.includes(material.media));
  if (LIKENESS.includes(playbook) && has("image", "video")) return "AI换脸肖像核验";
  if (LIKENESS.includes(playbook) && has("audio")) return "AI声音权益核验";
  return playbook === "work" && has("video") ? "视频二创版权核验" : "其他";
}

/** 工作台里的地址：核验任务和普通案件在不同的页面。 */
export function casePath(id: number, type: string) {
  return type.endsWith("核验") ? `/content-matters/${id}` : `/cases/${id}`;
}

/** 经过写成一篇，带文字的材料和稿子各存一份文本。 */
export function caseForm(packet: CasePacket, reviews: Review[]) {
  const list = (title: string, lines: string[]) => lines.length ? `${title}\n${lines.map((line) => `- ${line}`).join("\n")}` : "";
  const facts = [
    list("情况", packet.facts.map(({ label, value }) => `${label}：${value}`)),
    list("材料和鉴别结果", packet.materials.map((material) => describe(material, reviews.find((review) => review.material === material.id)))),
    list("经过", packet.timeline.map(({ day, who, text }) => `${day} ${WHO[who] ?? who}：${text}`)),
    list("要证明的事（「你」指求助人）", packet.elements.map((element) => [
      `${element.title}：${proof(element)}`,
      element.materials.length ? `（${element.materials.join("、")}）` : "",
      !element.proven && element.missing.length ? `，可以补${element.missing.join("、")}` : "",
    ].join(""))),
    list("求助人还没回答的", packet.questions),
    `想请人看的\n${packet.ask}`,
  ].filter(Boolean).join("\n\n");

  const form = new FormData();
  form.append("title", packet.title);
  form.append("case_type", caseType(packet));
  form.append("claims", "");
  form.append("fact_text", facts);
  const texts = new Map<string, string>(); // 建案接口不收两份一样的内容，用正文去重
  for (const { title, text } of packet.materials) if (text?.trim()) texts.set(text, `材料-${title}`);
  for (const { title, text } of packet.drafts) if (text.trim()) texts.set(text, `稿子-${title}`);
  texts.forEach((name, text) => form.append("files", new File([text], `${name.replace(/[\\/:*?"<>|]/g, " ")}.txt`, { type: "text/plain" })));
  return form;
}

function describe({ title, media, arrival, sha256, inspection }: Material, review?: Review) {
  return [
    `${title}（${[media && MEDIA[media], ARRIVAL[arrival].label].filter(Boolean).join("，")}）`,
    inspection && `手机初查：${VERDICT[inspection.verdict].label}`,
    review && `工作台复核：${VERDICT[review.verdict].label}${review.note ? `，${review.note}` : ""}`,
    sha256 && `SHA-256 ${sha256}`,
  ].filter(Boolean).join("；");
}
