"use client";

import { Check, Plus } from "lucide-react";
import { Pip } from "@/components/ui/Display";
import { proof, type CasePacket } from "@/lib/handoff-packet";
import type { Tone } from "@/lib/tone";
import { Masked } from "./Masked";

/** 手机里写的「我」和「对方」，到了帮手眼前要换个说法，免得分不清是谁。 */
const WHO: Record<string, string> = { 我: "求助人", 对方: "另一方" };
const PROOF_TONE = { 有材料: "ok", 还不够: "near", 没有材料: "miss" } as const;

/** 要证明的事里，三种情况各有几件。 */
export function countProof(elements: CasePacket["elements"]) {
  const count = (tone: Tone) => elements.filter((element) => PROOF_TONE[proof(element)] === tone).length;
  return { ok: count("ok"), near: count("near"), miss: count("miss") };
}

/** 左边一栏的前半：想请你看什么、经过、要证明的事、材料。 */
export function CaseReader({ packet, replied, requests, onRequest }: {
  packet: CasePacket;
  replied: boolean;
  requests: string[];
  onRequest: (title: string) => void;
}) {
  return <>
    <section className={`hf-ask ${replied ? "block-ok" : "block-near"}`}>
      <h2>想请你看</h2>
      <p><Masked>{packet.ask}</Masked></p>
    </section>

    <section id="hf-story" tabIndex={-1} className="hf-card card">
      <h2>经过</h2>
      <p className="hf-lead"><Masked>{packet.summary}</Masked></p>
      <ol className="hf-timeline">{packet.timeline.map(({ day, who, text }, at) => <li key={at}>
        <time dateTime={day}>{plainDay(day)}</time><b>{WHO[who] ?? who}</b><p><Masked>{text}</Masked></p>
      </li>)}</ol>
      {!!packet.questions?.length && <>
        <h3>还没说清的</h3>
        <ul className="hf-questions">{packet.questions.map((question) => <li key={question}><Pip tone="near" /><Masked>{question}</Masked></li>)}</ul>
      </>}
    </section>

    <section id="hf-proof" tabIndex={-1} className="hf-card card">
      <header><h2>要证明的事</h2><p><b>{countProof(packet.elements).ok}</b> / {packet.elements.length} 件有材料</p></header>
      <ul className="hf-proof">{packet.elements.map((element) => {
        const tone = PROOF_TONE[proof(element)];
        return <li key={element.title}>
          <Pip tone={tone} />
          <div>
            <h3>{element.title}<span className={`chip ${tone}`}>{proof(element)}</span></h3>
            {element.materials.length > 0 && <p><Masked>{element.materials.join("、")}</Masked></p>}
            {!element.proven && element.missing.length > 0 && <div className="hf-missing">
              <span>可以补</span>
              {element.missing.map((title) => {
                const asked = requests.includes(title);
                return <button key={title} type="button" className="chip" aria-pressed={asked} title={asked ? "已经列进要补的材料，再点一下去掉" : "列进要补的材料"} onClick={() => onRequest(title)}>
                  {asked ? <Check /> : <Plus />}{title}
                </button>;
              })}
            </div>}
          </div>
        </li>;
      })}</ul>
    </section>

    <section id="hf-evidence" tabIndex={-1} className="hf-card card">
      <header><h2>材料</h2><p>{packet.evidence.length ? `${packet.evidence.length} 份，原件都留在手机上` : "一份也没有"}</p></header>
      <ul className="hf-evidence">{packet.evidence.map(({ id, title, kind, text }) => <li key={id}>
        {text
          ? <details><summary><Pip tone="ok" /><strong><Masked>{title}</Masked></strong><span className="chip">{kind}</span><small>看文字</small></summary><p><Masked>{text}</Masked></p></details>
          : <div><Pip tone="none" /><strong><Masked>{title}</Masked></strong><span className="chip">{kind}</span><small>没带文字</small></div>}
      </li>)}</ul>
    </section>
  </>;
}

/** 2026-12-04 → 12月4日；不是今年的带上年份。 */
export function plainDay(day: string) {
  const [year, month, date] = day.split("-").map(Number);
  return `${year === new Date().getFullYear() ? "" : `${year}年`}${month}月${date}日`;
}
