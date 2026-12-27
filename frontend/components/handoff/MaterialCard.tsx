"use client";

import { Check, Plus } from "lucide-react";
import { EvidenceCardItem } from "@/components/EvidenceCards";
import { Pip } from "@/components/ui/Display";
import type { Readiness } from "@/lib/deep-review";
import type { Material, Review } from "@/lib/handoff-packet";
import { ARRIVAL, BASIS, MEDIA, PLOY, VERDICT, type Inspection } from "@/lib/inspection";
import { DeskReview } from "./DeskReview";
import { Masked } from "./Masked";
import type { ReviewDraft, Working } from "./useHandoff";
import { useOriginal, type Original } from "./useOriginal";

/** 一份材料：怎么到手的、原文件、手机初查，旁边是工作台复核。 */
export function MaterialCard({ material, working, ready, review, returned, running, busy, onRun, onReview, asked, onAsk }: {
  material: Material;
  working: Working;
  ready: Readiness | null;
  review?: ReviewDraft;
  returned?: Review;
  /** 正在复核这一份时，写着跑到哪一步。 */
  running: string | null;
  busy: boolean;
  onRun: (file: File) => void;
  onReview: (review: ReviewDraft) => void;
  asked: boolean;
  onAsk: () => void;
}) {
  const { title, media, arrival, sha256, text, inspection, attachment } = material;
  const original = useOriginal(working, material);
  const { label, caution } = ARRIVAL[arrival];
  const reviewable = media === "image" || media === "video" || media === "audio";
  return <article className="hf-material" aria-label={title}>
    <header>
      <h3><Masked>{title}</Masked></h3>
      {media && <span className="chip">{MEDIA[media]}</span>}
      <span className={`chip ${caution ? "near" : ""}`}>{label}</span>
    </header>
    {caution && <p className="ban">{caution}</p>}
    <Preview original={original} title={title} type={attachment?.type ?? ""} />
    {sha256 && <details className="hf-print"><summary>文件指纹 {sha256.slice(0, 12)}{original.step === "ready" && "，核对过，和手机上的是同一个文件"}</summary><code>SHA-256 {sha256}</code></details>}
    {text && <details className="hf-text" open={!inspection}><summary>看文字</summary><p><Masked>{text}</Masked></p></details>}
    <div className="hf-compare" data-single={!reviewable}>
      <PhoneResult inspection={inspection} />
      {reviewable && <DeskReview material={material} original={original} ready={ready} review={review} returned={returned}
        running={running} busy={busy} onRun={onRun} onReview={onReview} />}
    </div>
    {reviewable && !attachment && <button type="button" className="chip hf-ask-for" aria-pressed={asked} onClick={onAsk}>
      {asked ? <Check /> : <Plus />}{asked ? "已经列进要补的材料" : "请求助人补原文件"}
    </button>}
  </article>;
}

function PhoneResult({ inspection }: { inspection?: Inspection }) {
  if (!inspection) return <section className="hf-result"><h4>手机初查</h4><p className="hf-hint">手机上没有查过这一份。</p></section>;
  const { verdict, cards, signs = [], engine = [], at } = inspection;
  return <section className="hf-result" aria-label="手机初查">
    <h4>手机初查<span><Pip tone={VERDICT[verdict].tone} />{VERDICT[verdict].label}</span></h4>
    {signs.length > 0 && <div className="ban bad"><strong>话术提醒</strong>
      <ul>{signs.map(({ ploy, quote }, index) => <li key={index}>{PLOY[ploy]}{quote && <q><Masked>{quote}</Masked></q>}</li>)}</ul>
    </div>}
    {cards.map((card) => <EvidenceCardItem key={card.id} card={card} label={BASIS[card.basis]} />)}
    <p className="hf-hint">{new Date(at).toLocaleString("zh-CN", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" })} 查的</p>
    {engine.length > 0 && <details className="hf-hint"><summary>用了哪些规则和模型</summary><ul>{engine.map((one) => <li key={one}>{one}</li>)}</ul></details>}
  </section>;
}

function Preview({ original, title, type }: { original: Original; title: string; type: string }) {
  if (original.step !== "ready") return null;
  if (type.startsWith("video/")) return <video className="hf-media" src={original.url} controls aria-label={`原视频：${title}`} />;
  if (type.startsWith("audio/")) return <audio className="hf-media" src={original.url} controls aria-label={`原录音：${title}`} />;
  return <img className="hf-media" src={original.url} alt={`原图：${title}`} />;
}
