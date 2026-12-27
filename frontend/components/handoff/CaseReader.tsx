"use client";

import { Check, Plus } from "lucide-react";
import { Pip } from "@/components/ui/Display";
import { WHO, proof, type CasePacket } from "@/lib/handoff-packet";
import type { Tone } from "@/lib/tone";
import { Masked } from "./Masked";

const PROOF_TONE = { 有材料: "ok", 还不够: "near", 没有材料: "miss" } as const;

/** 要证明的事里，三种情况各有几件。 */
export function countProof(elements: CasePacket["elements"]) {
  const count = (tone: Tone) => elements.filter((element) => PROOF_TONE[proof(element)] === tone).length;
  return { ok: count("ok"), near: count("near"), miss: count("miss") };
}

/** 情况、经过，和求助人还没回答的。 */
export function Story({ packet: { facts, timeline, questions } }: { packet: CasePacket }) {
  if (!facts.length && !timeline.length && !questions.length) return null;
  return <section id="hf-story" tabIndex={-1} className="hf-card card">
    <h2>经过</h2>
    {facts.length > 0 && <dl className="hf-facts">{facts.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd><Masked>{value}</Masked></dd></div>)}</dl>}
    {timeline.length > 0 && <ol className="hf-timeline">{timeline.map(({ day, who, text }, at) => <li key={at}>
      <time dateTime={day}>{plainDay(day)}</time><b>{WHO[who] ?? who}</b><p><Masked>{text}</Masked></p>
    </li>)}</ol>}
    {questions.length > 0 && <>
      <h3>求助人还没回答的</h3>
      <ul className="hf-questions">{questions.map((question) => <li key={question}><Pip tone="near" /><Masked>{question}</Masked></li>)}</ul>
    </>}
  </section>;
}

/** 要证明的事，各有哪些材料、还能补什么。 */
export function Proof({ elements, requests, onRequest }: { elements: CasePacket["elements"]; requests: string[]; onRequest: (title: string) => void }) {
  if (!elements.length) return null;
  return <section id="hf-proof" tabIndex={-1} className="hf-card card">
    <header><h2>要证明的事</h2><p><b>{countProof(elements).ok}</b> / {elements.length} 件有材料</p></header>
    <p className="hf-hint">手机上的原话，「你」指求助人。</p>
    <ul className="hf-proof">{elements.map((element) => {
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
  </section>;
}

/** 2026-12-04 → 12月4日；不是今年的带上年份。 */
function plainDay(day: string) {
  const [year, month, date] = day.split("-").map(Number);
  return `${year === new Date().getFullYear() ? "" : `${year}年`}${month}月${date}日`;
}
