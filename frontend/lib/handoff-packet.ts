/** 手机交来的材料和电脑送回的意见。字段和手机端 Packets.kt 一致，手机没有的内容不会带上那个字段。 */

export type Draft = { id: string; title: string; text: string; laws?: string[] };
export type CasePacket = {
  schema_version?: number;
  title: string;
  playbook: string;
  playbook_title: string;
  summary: string;
  amount?: string;
  due_date?: string;
  timeline: { day: string; who: string; text: string }[];
  elements: { title: string; proven: boolean; materials: string[]; missing: string[] }[];
  evidence: { id: string; title: string; kind: string; text?: string }[];
  drafts: Draft[];
  questions?: string[];
  ask: string;
};

export type Advice = {
  schema_version: 1;
  comment: string;
  laws: string[];
  draft_edits: { id: string; text: string; reason: string }[];
  evidence_requests: string[];
};

export function readPacket(text: string): CasePacket {
  const packet = JSON.parse(text) as CasePacket;
  if ((packet.schema_version ?? 1) !== 1) throw new Error("手机上的 LexFlow 比工作台新");
  return packet;
}

/** 手机里写的「我」和「对方」，到了帮手眼前要换个说法，免得分不清是谁。 */
export const WHO: Record<string, string> = { 我: "求助人", 对方: "另一方" };

/** 一件要证明的事，手上的材料够不够。 */
export function proof({ proven, materials }: CasePacket["elements"][number]) {
  return proven ? "有材料" : materials.length ? "还不够" : "没有材料";
}

/** 代号，如【自然人_001】。真名换成了它，对照表只在手机上。 */
const ALIAS = /(【[^【】_]+_\d{3,}】)/g;

export function aliases(text: string) {
  return new Set(text.match(ALIAS));
}

/** 按代号切开，单数位置上的是代号。 */
export function splitAliases(text: string) {
  return text.split(ALIAS);
}

/** 改过的稿子里，少了哪些代号，多了哪些手机不认识的。 */
export function aliasChanges(before: string, after: string, known: Set<string>) {
  const kept = aliases(after);
  return {
    lost: Array.from(aliases(before)).filter((alias) => !kept.has(alias)),
    unknown: Array.from(kept).filter((alias) => !known.has(alias)),
  };
}

const CASE_TYPES: Record<string, string> = { wage: "劳动争议", other: "其他" };

/** 把材料写成工作台建案要的样子：经过写成一篇，带文字的材料和稿子各存一份文本。 */
export function caseForm(packet: CasePacket) {
  const list = (title: string, lines: string[] = []) => lines.length ? `${title}\n${lines.map((line) => `- ${line}`).join("\n")}` : "";
  const facts = [
    packet.summary,
    list("经过", packet.timeline.map(({ day, who, text }) => `${day} ${WHO[who] ?? who}：${text}`)),
    list("要证明的事（「你」指求助人）", packet.elements.map((element) => [
      `${element.title}：${proof(element)}`,
      element.materials.length ? `（${element.materials.join("、")}）` : "",
      !element.proven && element.missing.length ? `，可以补${element.missing.join("、")}` : "",
    ].join(""))),
    list("材料（原件留在手机上）", packet.evidence.map(({ title, kind }) => `${title}（${kind}）`)),
    list("求助人还没回答的", packet.questions),
    `想请人看的\n${packet.ask}`,
  ].filter(Boolean).join("\n\n");

  const form = new FormData();
  form.append("title", packet.title);
  form.append("case_type", CASE_TYPES[packet.playbook] ?? "合同纠纷");
  form.append("claims", packet.amount ? `要回 ${packet.amount}` : "");
  form.append("fact_text", facts);
  const texts = new Map<string, string>(); // 建案接口不收两份一样的内容，用正文去重
  for (const { title, text } of packet.evidence) if (text?.trim()) texts.set(text, `材料-${title}`);
  for (const { title, text } of packet.drafts) if (text.trim()) texts.set(text, `稿子-${title}`);
  texts.forEach((name, text) => form.append("files", new File([text], `${name.replace(/[\\/:*?"<>|]/g, " ")}.txt`, { type: "text/plain" })));
  return form;
}
