"use client";

import { ScanSearch } from "lucide-react";
import { EvidenceCardItem } from "@/components/EvidenceCards";
import { Pip, Trio } from "@/components/ui/Display";
import { CHECKS, checksFor, type Readiness } from "@/lib/deep-review";
import type { Material, Review } from "@/lib/handoff-packet";
import { BASIS, VERDICT, type Verdict } from "@/lib/inspection";
import { compare, conclude } from "@/lib/review-rules";
import type { ReviewDraft } from "./useHandoff";
import type { Original } from "./useOriginal";

const WAITING: Record<Exclude<Original["step"], "ready" | "failed">, string> = {
  none: "没有带原文件过来，工作台没法复核。",
  coming: "手机还在传原文件，传完就能复核。",
  opening: "正在取回原文件并解密。",
  changed: "这个文件和手机上记的指纹对不上，不是同一个文件，不能拿它复核。请求助人重新交一次。",
};

/** 工作台复核：能跑的都跑一遍，和手机初查并排放着，复核人勾选要写进意见的证据卡，再定结论。 */
export function DeskReview({ material, original, ready, review, returned, running, busy, onRun, onReview }: {
  material: Material;
  original: Original;
  ready: Readiness | null;
  review?: ReviewDraft;
  returned?: Review;
  running: string | null;
  busy: boolean;
  onRun: (file: File) => void;
  onReview: (review: ReviewDraft) => void;
}) {
  const checks = checksFor(material.media);
  const able = !!ready && checks.some((check) => !ready[check]);
  return <section className="hf-result" aria-label="工作台复核">
    <h4>工作台复核{review?.findings.length ? <span><Pip tone={VERDICT[review.verdict].tone} />{VERDICT[review.verdict].label}</span> : null}</h4>
    {running !== null && <p className="hf-running" role="status"><Trio small />{running}</p>}
    {running === null && review && <Result material={material} review={review} returned={returned} onReview={onReview} />}
    {original.step === "failed" ? <p className="ban bad" role="alert">{original.message}<button type="button" className="btn sm" onClick={original.retry}>再取一次</button></p>
      : original.step !== "ready" ? !review && <p className={original.step === "changed" ? "ban bad" : "hf-hint"} role="status">{WAITING[original.step]}</p>
      : running === null && <>
        {!review && <ul className="hf-checks">{checks.map((check) => <li key={check}><Pip tone={ready?.[check] === null ? "ok" : "none"} />
          {CHECKS[check]}{ready?.[check] && <small>{ready[check]}</small>}</li>)}</ul>}
        <button type="button" className={review ? "btn sm" : "button-primary"} disabled={busy || !able} onClick={() => onRun(original.file)}><ScanSearch />{review ? "再复核一次" : "用工作台复核"}</button>
      </>}
  </section>;
}

function Result({ material, review, returned, onReview }: { material: Material; review: ReviewDraft; returned?: Review; onReview: (review: ReviewDraft) => void }) {
  const { findings, skipped, suggested, verdict, note, chosen } = review;
  const missed = skipped.map(({ check, reason }) => <li key={check}><Pip tone="none" />{CHECKS[check]}<small>{reason}</small></li>);
  if (!findings.length) return <><p className="ban bad" role="alert">这次一项也没跑成，没有复核结论。</p><ul className="hf-checks">{missed}</ul></>;
  const told = material.inspection && compare(material.inspection.verdict, verdict);
  /** 只凭勾上的证据卡能得出什么。求助人只看得到这几张，和结论对不上会看不懂。 */
  const shown = conclude(findings.flatMap(({ card, reading }) => reading && chosen.includes(card.id) ? [reading] : []));
  const toggle = (id: string, on: boolean) => onReview({ ...review, chosen: on ? [...chosen, id] : chosen.filter((one) => one !== id) });
  return <>
    {told && <p className={`ban ${told.agree ? "ok" : ""}`} role="status">{told.text}</p>}
    <p className="hf-hint">勾上要写进意见的证据卡，结论会随意见一起送回手机。一张都不勾，就不送。</p>
    {findings.map(({ card }) => <div key={card.id} className="hf-pick">
      <input type="checkbox" aria-label={`写进意见：${card.observation}`} checked={chosen.includes(card.id)} onChange={({ target }) => toggle(card.id, target.checked)} />
      <EvidenceCardItem card={card} label={BASIS[card.basis]} />
    </div>)}
    {missed.length > 0 && <ul className="hf-checks">{missed}</ul>}
    {chosen.length > 0 && verdict === suggested && shown !== verdict && <p className="ban" role="status">
      只凭勾上的这几张，得出的是「{VERDICT[shown].label}」，和要送的「{VERDICT[verdict].label}」对不上。把没勾的也勾上，求助人才看得明白。</p>}
    <label className="field"><span>复核结论</span>
      <select value={verdict} onChange={({ target }) => onReview({ ...review, verdict: target.value as Verdict })}>
        {(Object.keys(VERDICT) as Verdict[]).map((one) => <option key={one} value={one}>{VERDICT[one].label}{one === suggested ? "（按规则算的）" : ""}</option>)}
      </select></label>
    {verdict !== suggested && <label className="field"><span>为什么改成这个结论</span>
      <input value={note} onChange={({ target }) => onReview({ ...review, note: target.value })} placeholder="如：发布页面上自己标了「AI 生成」" /></label>}
    {returned && <p className="hf-returned"><Pip tone="ok" />发回过「{VERDICT[returned.verdict].label}」。改了会随下一次意见再发。</p>}
  </>;
}
