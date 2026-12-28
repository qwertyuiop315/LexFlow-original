import { ARRIVAL, VERDICT, type Arrival, type Card, type Inspection, type Media, type Verdict } from "./inspection.ts";

/** 手机交来的材料和电脑送回的意见。字段和手机端 Packets.kt 一致，等于默认值的字段手机不会带。 */

export const VERSION = 2;

export type Draft = { id: string; title: string; text: string; laws?: string[] };
export type Material = {
  id: string;
  title: string;
  media?: Media;
  arrival: Arrival;
  sha256?: string;
  text?: string;
  inspection?: Inspection;
  /** 有值说明原文件也加密传过来，大小按加密前算。 */
  attachment?: { type: string; bytes: number };
};
export type CasePacket = {
  schema_version: number;
  title: string;
  playbook?: string;
  playbook_title: string;
  facts: { label: string; value: string }[];
  materials: Material[];
  timeline: { day: string; who: string; text: string }[];
  elements: { title: string; proven: boolean; materials: string[]; missing: string[] }[];
  drafts: Draft[];
  questions: string[];
  ask: string;
};

/** 工作台对一份原文件的复核。指纹和手机上的一样，手机才收。 */
export type Review = { material: string; sha256: string; verdict: Verdict; cards: Card[]; engine: string[]; note?: string };
export type Advice = {
  schema_version: number;
  comment: string;
  laws: string[];
  reviews: Review[];
  draft_edits: { id: string; text: string; reason: string }[];
  evidence_requests: string[];
};

export function readPacket(text: string): CasePacket {
  const packet = { facts: [], timeline: [], elements: [], drafts: [], questions: [], ...JSON.parse(text) } as CasePacket;
  if (packet.schema_version !== VERSION) throw new Error("手机和工作台的版本对不上");
  const known = packet.materials.every(({ arrival, inspection }) => arrival in ARRIVAL && (!inspection || inspection.verdict in VERDICT));
  if (!known) throw new Error("材料里有工作台不认识的结论");
  return packet;
}

/** 手机里写的「我」和「对方」，到了复核人眼前要换个说法，免得分不清是谁。 */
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
