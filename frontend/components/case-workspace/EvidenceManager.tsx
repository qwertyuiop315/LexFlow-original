"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, apiErrorMessage, type Evidence } from "@/lib/api";
import type { Tone } from "@/lib/tone";
import { Nil, Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";

interface EvidenceGap { issue_id: number; issue_title: string; relevant_evidence_count: number; strong_count: number; medium_count: number; weak_evidence: string[]; missing_evidence: string[]; suggestion: string; }
interface ProofChainItem { fact_id: number; fact_category: string; fact_text: string; supporting_evidence: Array<{ evidence_id: number; evidence_name: string; strength: string; fact_to_prove: string }>; evidence_count: number; strong_evidence_count: number; linked_issues: Array<{ issue_id: number; issue_title: string }>; }

const strengthMeta: Record<string, { label: string; tone: Tone }> = {
  high: { label: "强", tone: "ok" },
  medium: { label: "中", tone: "near" },
  low: { label: "弱", tone: "miss" },
  weak: { label: "弱", tone: "miss" },
};
const LEVELS = [{ value: "high", label: "强" }, { value: "medium", label: "中" }, { value: "low", label: "弱" }] as const;

export function EvidenceManager({ caseId }: { caseId: number }) {
  const [evidences, setEvidences] = useState<Evidence[]>([]);
  const [gaps, setGaps] = useState<EvidenceGap[]>([]);
  const [chain, setChain] = useState<ProofChainItem[]>([]);
  const [view, setView] = useState<"list" | "chain">("list");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");

  async function load() {
    try {
      const [e, g, c] = await Promise.all([
        api<Evidence[]>(`/cases/${caseId}/evidences`).catch(() => [] as Evidence[]),
        api<EvidenceGap[]>(`/cases/${caseId}/evidence-gaps`).catch(() => []),
        api<ProofChainItem[]>(`/cases/${caseId}/evidence-proof-chain`).catch(() => []),
      ]);
      setEvidences(e); setGaps(g); setChain(c);
    } catch { /*silent*/ }
  }
  useEffect(() => { void load(); }, [caseId]);

  async function generate() {
    setBusy("generate"); setNotice(""); setProblem("");
    try { await api(`/cases/${caseId}/workflow/run-evidence`, { method: "POST" }); await load(); setNotice("证据清单已更新。"); }
    catch (error) { setProblem(apiErrorMessage(error, "证据清单未能更新，请重试。")); }
    finally { setBusy(""); }
  }
  async function updateEvidence(item: Evidence, changes: Record<string, unknown>) {
    setProblem("");
    try { await api(`/evidences/${item.id}`, { method: "PATCH", body: JSON.stringify(changes) }); await load(); }
    catch (error) { setProblem(apiErrorMessage(error, "证据强弱未能保存，请重试。")); }
  }

  const strongCount = evidences.filter((e) => e.strength === "high").length;
  const weakCount = evidences.filter((e) => e.strength === "weak" || e.strength === "low").length;
  const totalMissing = gaps.reduce((s, g) => s + g.missing_evidence.length, 0);
  const chainWeakFacts = chain.filter((f) => f.strong_evidence_count === 0);
  const chainStrongFacts = chain.filter((f) => f.strong_evidence_count >= 2);

  const figures: Array<[string, number, Tone]> = [["证据总数", evidences.length, "none"], ["强证明力", strongCount, "ok"], ["需补强", weakCount, "near"], ["证据缺口", totalMissing, "miss"]];

  return <>
    <dl className="dossier-figs">{figures.map(([label, value, tone]) => <div key={label} data-tone={value ? tone : "none"}><dd>{value}</dd><dt>{label}</dt></div>)}</dl>
    <div className="dossier-bar">
      <Seg small label="查看方式" value={view} onChange={setView} options={[{ value: "list", label: "清单" }, { value: "chain", label: "证明链" }]} />
      <button className="btn sm" type="button" disabled={Boolean(busy)} onClick={() => void generate()}><RefreshCw className={busy === "generate" ? "animate-spin" : ""} />{busy === "generate" ? "正在整理" : "更新证据清单"}</button>
    </div>
    {notice && <div role="status" className="ban ok">{notice}</div>}
    {problem && <div role="alert" className="ban bad">{problem}</div>}

    {view === "chain" && (!chain.length ? <Nil title="暂无证明链" /> : <>
      <p>{chainStrongFacts.length} 项事实证明链完整，{chainWeakFacts.length} 项证据不足。</p>
      <ul className="dossier-grid">{chain.map((item) => <li key={item.fact_id} className={`dossier-tile ${item.strong_evidence_count === 0 ? "s-near" : ""}`}>
        <small>{item.fact_category}</small>
        <p>{item.fact_text}</p>
        {item.supporting_evidence.length ? <ul>{item.supporting_evidence.map((evidence) => { const meta = strengthMeta[evidence.strength] || strengthMeta.medium; return <li key={evidence.evidence_id}><Pip tone={meta.tone} label={`证明力${meta.label}`} /> {evidence.evidence_name}</li>; })}</ul> : <p className="text-miss-2">没有直接证据支持</p>}
        {item.linked_issues.length > 0 && <small>对应争点：{item.linked_issues.map((issue) => issue.issue_title).join("、")}</small>}
      </li>)}</ul>
    </>)}

    {view === "list" && <>
      {gaps.length > 0 && <section className="stage-sec"><h3>证据缺口</h3><ul className="dossier-grid">{gaps.map((gap) => <li key={gap.issue_id} className="dossier-tile s-near">
        <header><strong>{gap.issue_title}</strong><small>{gap.strong_count} 强 {gap.medium_count} 中</small></header>
        {gap.missing_evidence.length > 0 && <ul>{gap.missing_evidence.map((item, index) => <li key={index}><Pip tone="miss" /> {item}</li>)}</ul>}
        <p className="sub">{gap.suggestion}</p>
      </li>)}</ul></section>}
      {evidences.length ? <ul className="dossier-grid">{evidences.map((item) => { const meta = strengthMeta[item.strength] || strengthMeta.medium; return <li key={item.id} className="dossier-tile">
        <header><strong><Pip tone={meta.tone} /> {item.name}</strong><small>{item.category}</small></header>
        <p>{item.fact_to_prove}</p>
        <small>来源：{item.source_document}</small>
        <Seg small label={`${item.name}的证明力`} value={item.strength === "weak" ? "low" : item.strength} onChange={(strength) => void updateEvidence(item, { strength })} options={LEVELS.map((level) => ({ ...level, disabled: Boolean(busy) }))} />
      </li>; })}</ul> : <Nil title="暂无证据，可点「更新证据清单」" />}
    </>}
  </>;
}
