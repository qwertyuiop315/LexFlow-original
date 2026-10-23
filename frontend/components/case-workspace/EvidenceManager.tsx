"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowRight, Check, ClipboardList, Gavel, Link2, Plus, RefreshCw, Search, X } from "lucide-react";
import { api, type Evidence, type CaseWorkspace } from "@/lib/api";

interface EvidenceGap { issue_id: number; issue_title: string; relevant_evidence_count: number; strong_count: number; medium_count: number; weak_evidence: string[]; missing_evidence: string[]; suggestion: string; }
interface ProofChainItem { fact_id: number; fact_category: string; fact_text: string; supporting_evidence: Array<{ evidence_id: number; evidence_name: string; strength: string; fact_to_prove: string }>; evidence_count: number; strong_evidence_count: number; linked_issues: Array<{ issue_id: number; issue_title: string }>; }

const strengthMeta: Record<string, { label: string; color: string; bg: string }> = {
  high: { label: "强", color: "text-[var(--mint)]", bg: "bg-[var(--mint-subtle)]" },
  medium: { label: "中", color: "text-[var(--warning)]", bg: "bg-[var(--warning-bg)]" },
  low: { label: "弱", color: "text-[var(--danger)]", bg: "bg-[var(--danger-bg)]" },
  weak: { label: "弱", color: "text-[var(--danger)]", bg: "bg-[var(--danger-bg)]" },
};

export function EvidenceManager({ caseId, workspace }: { caseId: number; workspace: CaseWorkspace }) {
  const [evidences, setEvidences] = useState<Evidence[]>([]);
  const [gaps, setGaps] = useState<EvidenceGap[]>([]);
  const [chain, setChain] = useState<ProofChainItem[]>([]);
  const [view, setView] = useState<"list" | "chain">("list");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");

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
    setBusy("generate"); setNotice("");
    try { await api(`/cases/${caseId}/workflow/run-evidence`, { method: "POST" }); await load(); setNotice("证据清单已更新。"); }
    catch { setNotice("生成失败"); }
    finally { setBusy(""); }
  }
  async function updateEvidence(item: Evidence, changes: Record<string, unknown>) {
    try { await api(`/evidences/${item.id}`, { method: "PATCH", body: JSON.stringify(changes) }); await load(); }
    catch { /*silent*/ }
  }

  const strongCount = evidences.filter((e) => e.strength === "high").length;
  const weakCount = evidences.filter((e) => e.strength === "weak" || e.strength === "low").length;
  const totalMissing = gaps.reduce((s, g) => s + g.missing_evidence.length, 0);
  const chainWeakFacts = chain.filter((f) => f.strong_evidence_count === 0);
  const chainStrongFacts = chain.filter((f) => f.strong_evidence_count >= 2);

  return (
    <section className="rounded-lg border border-line bg-white">
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <div className="flex items-center gap-2">
          <ClipboardList size={16} className="text-[var(--court)]" />
          <h2 className="text-sm font-semibold text-ink">证据管理</h2>
          <span className="text-xs text-slate-400">{evidences.length} 项</span>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className={`px-2 py-1 text-xs rounded ${view === "list" ? "bg-[var(--court-subtle)] text-[var(--court)]" : "text-slate-400"}`} onClick={() => setView("list")}>清单</button>
          <button className={`px-2 py-1 text-xs rounded ${view === "chain" ? "bg-[var(--court-subtle)] text-[var(--court)]" : "text-slate-400"}`} onClick={() => setView("chain")}>证明链</button>
          <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => void generate()}><RefreshCw size={13} className={busy === "generate" ? "animate-spin" : ""} /></button>
        </div>
      </div>

      {notice && <div className="mx-5 mt-3 rounded-md border border-[var(--mint)] bg-[var(--mint-subtle)] px-3 py-2 text-xs text-[var(--mint)]">{notice}</div>}

      <div className="border-t border-line px-5 py-4">
        {/* Stats */}
        <div className="mb-4 grid grid-cols-4 gap-3">
          <StatBox value={evidences.length} label="证据总数" />
          <StatBox value={strongCount} label="强证明力" tone="mint" />
          <StatBox value={weakCount} label="需补强" tone="warning" />
          <StatBox value={totalMissing} label="证据缺口" tone="danger" />
        </div>

        {/* Proof chain view */}
        {view === "chain" && (
          <div className="space-y-3 max-h-[600px] overflow-y-auto">
            {!chain.length ? (
              <p className="text-sm text-slate-400 text-center py-4">暂无证明链</p>
            ) : (
              <>
                <div className="flex gap-4 text-xs text-slate-400 mb-2">
                  <span className="flex items-center gap-1"><Check size={11} className="text-[var(--mint)]"/>证明链完整: {chainStrongFacts.length} 项</span>
                  <span className="flex items-center gap-1"><AlertTriangle size={11} className="text-[var(--warning)]"/>证据不足: {chainWeakFacts.length} 项</span>
                </div>
                {chain.map((item) => (
                  <div key={item.fact_id} className={`rounded-md border p-3 ${item.strong_evidence_count === 0 ? "border-[var(--warning-border)] bg-[var(--warning-bg)]" : "border-line"}`}>
                    <div className="text-xs font-semibold text-slate-500">{item.fact_category}</div>
                    <p className="mt-1 text-sm text-ink">{item.fact_text}</p>

                    {/* Supporting evidence */}
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {item.supporting_evidence.map((e) => {
                        const s = strengthMeta[e.strength] || strengthMeta.medium;
                        return <span key={e.evidence_id} className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] ${s.bg} ${s.color}`}>
                          <Link2 size={9} />{e.evidence_name}
                        </span>;
                      })}
                      {item.supporting_evidence.length === 0 && <span className="text-[10px] text-[var(--danger)]">⚠ 无直接证据支持</span>}
                    </div>

                    {/* Linked issues */}
                    {item.linked_issues.length > 0 && (
                      <div className="mt-1.5 flex items-center gap-1 text-[10px] text-slate-400">
                        <ArrowRight size={10} />
                        {item.linked_issues.map((iss) => (
                          <span key={iss.issue_id} className="rounded bg-[var(--court-subtle)] px-1.5 py-0.5 text-[var(--court)]">{iss.issue_title}</span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {/* List view */}
        {view === "list" && (
          <>
            {/* Gaps */}
            {gaps.length > 0 && (
              <div className="mb-4 rounded-md border border-[var(--warning-border)] bg-[var(--warning-bg)] p-3">
                <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-[var(--warning)]"><AlertTriangle size={13} />证据缺口分析</div>
                {gaps.map((gap) => (
                  <div key={gap.issue_id} className="mt-2 rounded border border-[var(--warning-border)] bg-white p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-medium text-ink">{gap.issue_title}</span>
                      <span className="text-[11px] text-slate-400">{gap.strong_count}强 · {gap.medium_count}中</span>
                    </div>
                    {gap.missing_evidence.map((item, i) => (
                      <span key={i} className="mr-1 inline-block rounded-full bg-[var(--danger-bg)] px-2 py-0.5 text-[11px] text-[var(--danger)] mt-1"><X size={9} className="inline mr-0.5" />{item}</span>
                    ))}
                    <p className="mt-1 text-[11px] text-slate-500">{gap.suggestion}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Evidence list */}
            <div className="max-h-[400px] overflow-y-auto space-y-2">
              {evidences.map((item) => {
                const s = strengthMeta[item.strength] || strengthMeta.medium;
                return (
                  <div key={item.id} className="rounded-md border border-line p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium text-ink">{item.name}</span>
                          <span className="text-[11px] text-slate-400">{item.category}</span>
                          <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${s.bg} ${s.color}`}>{s.label}</span>
                        </div>
                        <p className="mt-1 text-xs text-slate-600">{item.fact_to_prove}</p>
                        <span className="text-[11px] text-slate-400">来源：{item.source_document}</span>
                      </div>
                      <div className="flex shrink-0 gap-1">
                        {(["high", "medium", "low"] as const).map((level) => (
                          <button key={level} type="button" disabled={Boolean(busy)}
                            className={`rounded px-2 py-1 text-[10px] ${item.strength === level ? (strengthMeta[level]?.bg + " font-medium " + strengthMeta[level]?.color) : "text-slate-400 hover:bg-slate-100"}`}
                            onClick={() => void updateEvidence(item, { strength: level })}>{strengthMeta[level]?.label}</button>
                        ))}
                      </div>
                    </div>
                  </div>
                );
              })}
              {!evidences.length && <p className="py-6 text-center text-sm text-slate-400">暂无证据，点击刷新</p>}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function StatBox({ value, label, tone }: { value: number; label: string; tone?: "mint" | "warning" | "danger" }) {
  const c = tone === "mint" ? "text-[var(--mint)]" : tone === "warning" ? "text-[var(--warning)]" : tone === "danger" ? "text-[var(--danger)]" : "text-ink";
  return <div className="rounded-md bg-[var(--surface-subtle)] p-2 text-center"><div className={`text-lg font-bold ${c}`}>{value}</div><div className="text-[11px] text-slate-500">{label}</div></div>;
}
