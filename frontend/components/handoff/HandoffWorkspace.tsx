"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type Ref } from "react";
import { ArrowRight, BriefcaseBusiness, Trash2 } from "lucide-react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Rail, type RailItem } from "@/components/shell/Rail";
import { api, type CaseItem } from "@/lib/api";
import { forensicRequest } from "@/lib/forensics";
import { caseForm, casePath, caseType } from "@/lib/handoff-case";
import { VERSION, aliases, type Advice, type Review } from "@/lib/handoff-packet";
import type { SavedHandoff } from "@/lib/handoff-store";
import { VERDICT } from "@/lib/inspection";
import { readLawBook, type LawBook } from "@/lib/pocket";
import type { Tone } from "@/lib/tone";
import { AdviceForm } from "./AdviceForm";
import { countProof, Proof, Story } from "./CaseReader";
import { DraftCard } from "./DraftCard";
import { Masked } from "./Masked";
import { Materials } from "./Materials";
import { useAction } from "./useAction";
import { keepDraft, type AdviceDraft, type EndReason, type ReviewDraft, type Working } from "./useHandoff";

const EMPTY: AdviceDraft = { comment: "", laws: [], requests: [], edits: {}, reviews: {} };

/** 送回手机的复核：只带复核人勾选的证据卡和用到的模型，结论改过的才带理由。 */
function adopted(material: string, { sha256, suggested, verdict, findings, chosen, note }: ReviewDraft): Review {
  const picked = findings.filter(({ card }) => chosen.includes(card.id));
  return {
    material, sha256, verdict,
    cards: picked.map(({ card }) => card),
    engine: picked.flatMap(({ engine }) => engine),
    ...(verdict !== suggested && { note: note.trim() }),
  };
}

/** 第三步：左边看材料，右边写意见。 */
export function HandoffWorkspace({ ref, working, offline, onSend, onEnd, onCase }: {
  ref: Ref<HTMLElement>;
  working: Working;
  offline: boolean;
  onSend: (working: Working, advice: Advice) => Promise<void>;
  onEnd: (handoff: SavedHandoff, because: EndReason) => Promise<void>;
  onCase: (working: Working, casePath: string) => Promise<void>;
}) {
  const { packet, handoff, sent } = working;
  const confirmAction = useConfirmation();
  const sending = useAction(), closing = useAction();
  const [draft, setDraft] = useState(working.draft ?? EMPTY);
  const [book, setBook] = useState<LawBook | null>(null);
  const known = useMemo(() => aliases(JSON.stringify(packet)), [packet]);
  const alias = Array.from(known)[0];
  const change = (changes: Partial<AdviceDraft>) => setDraft((current) => ({ ...current, ...changes }));

  useEffect(() => { readLawBook().then(setBook).catch(() => setBook({ laws: [], articles: [] })); }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => void keepDraft(working, draft), 400);
    return () => window.clearTimeout(timer);
  }, [working, draft]);

  /** 上次发回去的改法；再改就接着它改。 */
  const latest = (id: string) => sent.flatMap((advice) => advice.draft_edits).filter((edit) => edit.id === id).pop()?.text;
  const edited = packet.drafts.filter(({ id, text }) => draft.edits[id] && draft.edits[id].text !== (latest(id) ?? text));
  /** 上次发回去的复核；勾选、结论有变化的才再发。 */
  const returned = new Map(sent.flatMap((advice) => advice.reviews).map((review) => [review.material, review]));
  const reviews = Object.entries(draft.reviews).filter(([, { findings }]) => findings.length).map(([id, review]) => adopted(id, review));
  const fresh = reviews.filter((review) => review.cards.length && JSON.stringify(review) !== JSON.stringify(returned.get(review.material)));
  const unexplained = fresh.find(({ material, verdict, note }) => verdict !== draft.reviews[material].suggested && !note);
  const requests = draft.requests.map((line) => line.trim()).filter(Boolean);
  const unsent = !!(draft.comment.trim() || draft.laws.length || requests.length || edited.length || fresh.length);

  function edit(id: string, next: AdviceDraft["edits"][string] | null) {
    const { [id]: _, ...others } = draft.edits;
    change({ edits: next ? { ...others, [id]: next } : others });
  }

  /** 复核要跑一会儿，跑完时别的地方可能已经改过，所以接着最新的草稿写。 */
  const review = (material: string, next: ReviewDraft) => setDraft((current) => ({ ...current, reviews: { ...current.reviews, [material]: next } }));
  const request = (title: string) => change({ requests: requests.includes(title) ? requests.filter((item) => item !== title) : [...requests, title] });
  const originals = packet.materials.some(({ attachment }) => attachment);
  const runs = Object.values(draft.reviews).flatMap(({ findings }) => findings.flatMap(({ run }) => run ?? []));

  const send = () => sending.run(async () => {
    await onSend(working, {
      schema_version: VERSION,
      comment: draft.comment.trim(),
      laws: draft.laws,
      reviews: fresh,
      draft_edits: edited.map(({ id }) => ({ id, text: draft.edits[id].text, reason: draft.edits[id].reason.trim() })),
      evidence_requests: requests,
    });
    setDraft((current) => current === draft ? { ...EMPTY, reviews: draft.reviews } : current); // 发的时候又动过的，不清掉
  });

  async function saveAsCase() {
    if (!await confirmAction({
      title: "转成工作台里的案件？",
      description: `经过、材料上的文字和稿子会存进工作台，不再加密，能打开工作台的人都看得到。人名和号码还是代号，真名不会过去。${
        originals ? runs.length ? "复核过的原文件和检测记录一起带过去，没复核的不带。" : "原文件不会带过去：要带的话，先用工作台复核，再转。" : ""}`,
      confirmLabel: "转成案件",
    })) return;
    await closing.run(async () => {
      const created = await api<CaseItem>("/ai-cases", { method: "POST", body: caseForm(packet, reviews) });
      await onCase(working, casePath(created.id, caseType(packet)));
      for (const run of runs) await forensicRequest(`/runs/${run}/archive`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ case_id: created.id, purpose: "手机移交材料的复核" }),
      });
    });
  }

  async function finish() {
    if (!await confirmAction({
      title: "结束这次移交？",
      description: `${unsent ? "你还有写好没发的意见。" : ""}服务器上的材料、原文件和意见，这台电脑上的钥匙${runs.length ? "，复核时存下的原文件和检测记录" : ""}，都会删掉，找不回来。手机还没取走的意见也会一起删掉，先问一声看到了没有。${handoff.casePath ? "转成案件的那份不受影响。" : ""}`,
      confirmLabel: "结束并删掉",
      tone: "destructive",
    })) return;
    await closing.run(() => onEnd(handoff, "done"));
  }

  const verdicts: Partial<Record<Tone, number>> = {};
  for (const { id, inspection } of packet.materials) {
    const verdict = reviews.find(({ material }) => material === id)?.verdict ?? inspection?.verdict;
    const tone = verdict ? VERDICT[verdict].tone : "none";
    verdicts[tone] = (verdicts[tone] ?? 0) + 1;
  }
  const rail: RailItem[] = [
    { key: "hf-materials", label: "材料和鉴别", mix: verdicts },
    ...(packet.facts.length || packet.timeline.length || packet.questions.length ? [{ key: "hf-story", label: "经过", tone: "ok" as const }] : []),
    ...(packet.elements.length ? [{ key: "hf-proof", label: "要证明的事", mix: countProof(packet.elements) }] : []),
    { key: "hf-drafts", label: "稿子", tone: edited.length ? "near" : packet.drafts.some(({ id }) => latest(id)) ? "ok" : "none" },
    { key: "hf-advice", label: "给意见", tone: unsent || !sent.length ? "near" : "ok" },
  ];

  return <section ref={ref} tabIndex={-1} className="hf-work">
    <header className="hf-head">
      <div>
        <h1><Masked>{packet.title}</Masked></h1>
        <span className="chip">{packet.playbook_title}</span>
        <p className="hf-hint">
          {alias && <Masked>{`${alias} 这样的是代号，真名只在求助人手机上。`}</Masked>}
          这些内容 {new Date(working.expiresAt).toLocaleString("zh-CN", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" })} 自动删掉。
        </p>
      </div>
      <div className="acts">
        {handoff.casePath
          ? <Link className="button-secondary" href={handoff.casePath}>打开转成的案件<ArrowRight /></Link>
          : <button type="button" className="button-secondary" disabled={closing.busy} onClick={saveAsCase}><BriefcaseBusiness />转成案件</button>}
        <button type="button" className="button-secondary" disabled={closing.busy} onClick={finish}><Trash2 />结束</button>
      </div>
    </header>
    {closing.error && <p className="ban bad" role="alert">{closing.error}</p>}
    {offline && <p className="ban bad" role="status">连不上服务器，正在重试。写好的意见不会丢。</p>}

    <div className="hf-columns">
      <div className="hf-read">
        <section className={`hf-ask ${sent.length ? "block-ok" : "block-near"}`}><h2>想请你看</h2><p><Masked>{packet.ask}</Masked></p></section>
        <Materials working={working} reviews={draft.reviews} returned={returned} requests={requests} onReview={review} onRequest={request} />
        <Story packet={packet} />
        <Proof elements={packet.elements} requests={requests} onRequest={request} />
        <section id="hf-drafts" tabIndex={-1} className="hf-card card">
          <header><h2>稿子</h2>{!packet.drafts.length && <p>没有带稿子过来</p>}</header>
          {packet.drafts.map((item) => <DraftCard key={item.id} draft={item} latest={latest(item.id)} edit={draft.edits[item.id]} known={known} book={book} onEdit={(next) => edit(item.id, next)} />)}
        </section>
      </div>
      <AdviceForm draft={draft} onDraft={change} book={book} edited={edited} reviews={fresh} unexplained={unexplained} cited={packet.drafts.flatMap(({ laws = [] }) => laws)}
        titles={new Map([...packet.drafts, ...packet.materials].map(({ id, title }) => [id, title]))} sent={sent} busy={sending.busy} error={sending.error} onSend={send} />
    </div>
    <Rail label="这件事的内容" items={rail.map((item) => ({ ...item, onSelect: () => jump(item.key) }))} />
  </section>;
}

function jump(id: string) {
  const section = document.getElementById(id);
  section?.scrollIntoView();
  section?.focus({ preventScroll: true });
}
