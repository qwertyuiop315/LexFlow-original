"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, GitCompare, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { api, apiErrorMessage, operationId, recoverNetworkMutation, type CaseComparisonItem, type CaseComparisonWorkspace, type CaseWorkspace } from "@/lib/api";
import { EmptyState, PanelHeading } from "./shared";

function values(value: unknown) {
  if (Array.isArray(value)) return value.length ? value.map(String).join("；") : "暂无记录";
  if (typeof value === "string") return value || "暂无记录";
  return value ? JSON.stringify(value) : "暂无记录";
}

function matrixRows(item: CaseComparisonItem) {
  return [
    ["相似事实", item.similarity.similar_facts || item.similarity.similarFacts],
    ["相似争点", item.similarity.similar_issues || item.similarity.similarIssues],
    ["相似法律关系", item.similarity.similar_legal_relationships || item.similarity.similarLegalRelationships],
    ["关键事实差异", item.difference.key_fact_differences || item.difference.keyFactDifferences || item.similarity.key_fact_differences],
    ["程序差异", item.difference.procedural_differences || item.difference.proceduralDifferences],
    ["法律适用差异", item.difference.legal_application_differences || item.difference.legalApplicationDifferences],
  ] as Array<[string, unknown]>;
}

export function CaseComparisonPanel({
  caseId,
  workspace,
  retrievalReady = false,
  onWorkspaceReload,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  retrievalReady?: boolean;
  onWorkspaceReload: () => Promise<boolean>;
  onAdvance?: () => void;
}) {
  const [comparison, setComparison] = useState<CaseComparisonWorkspace | null>(workspace.case_comparison || null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => setComparison(workspace.case_comparison || null), [workspace.case_comparison]);

  async function refresh() {
    const next = await api<CaseComparisonWorkspace>(`/cases/${caseId}/case-comparison`);
    setComparison(next);
  }

  async function generate() {
    const id = operationId(`case-comparison-${caseId}`);
    setBusy(true); setProblem(""); setNotice("");
    try {
      await api(`/cases/${caseId}/case-comparison/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": id },
        body: JSON.stringify({ operation_id: id, reason: "基于已发布类案研究生成可审查比较矩阵。" }),
      });
      await refresh();
      await onWorkspaceReload();
      setNotice("类案比较草稿已形成。");
    } catch (error) {
      if (await recoverNetworkMutation(error, onWorkspaceReload)) {
        setProblem("");
        setNotice("连接曾短暂中断，已重新读取类案比较状态；已完成的草稿会直接显示。");
      } else {
        setProblem(apiErrorMessage(error, "类案比较草稿未能形成，请重试。"));
      }
    }
    finally { setBusy(false); }
  }

  const output = comparison?.current_output;
  const items = (output?.content.items || []) as CaseComparisonItem[];
  const snapshot = output?.input_snapshot || {};
  const llmMeta = output?.content._llm && typeof output.content._llm === "object"
    ? output.content._llm as Record<string, unknown>
    : {};
  const curatedComparison = ["FAKE_CASE_AI", "VERIFIED_CASE_RULES"].includes(String(llmMeta.provider));

  return <section className="space-y-5">
    <PanelHeading title="类案比较"  action={<button className="button-primary" type="button" disabled={busy || (!comparison?.current_output && !retrievalReady && !workspace.case_retrieval?.current_published_run)} onClick={() => void generate()}><Sparkles size={16} />{output ? "重新形成比较" : "形成比较草稿"}</button>} />
    {problem && <div role="alert" className="feedback-state border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]"><AlertTriangle size={17} />{problem}</div>}
    {notice && <div role="status" className="feedback-state border-[var(--mint)] bg-[var(--mint-subtle)] text-[var(--mint)]"><GitCompare size={17} />{notice}</div>}
    {curatedComparison ? (
      <span className="status-badge bg-[var(--court-subtle)] text-[var(--court)]"><ShieldCheck size={14} />{llmMeta.provider === "VERIFIED_CASE_RULES" ? "官方案例规则对照" : "测试资料对照"}</span>
    ) : output ? (
      <span className="status-badge bg-[var(--court-subtle)] text-[var(--court)]"><ShieldCheck size={14} />模型分析</span>
    ) : null}
    {!output ? <EmptyState title="尚未形成类案比较"  /> : <>
      {(comparison?.stale || output.stale) && <div className="feedback-state border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]"><RefreshCw size={17} />当前比较已失效：{comparison?.stale_reason || output.stale_reason || "类案研究输入已经变化"}。请重新生成。</div>}
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--court-border)] bg-[var(--court-subtle)] px-4 py-3 text-xs"><span className="status-badge bg-[var(--mint-subtle)] text-[var(--mint)]">已绑定正式类案输入</span><span className="text-slate-500">{items.length} 个已采用案例</span></div>
      <div className="space-y-4">{items.map((item) => <article key={`${item.citation_id}:${item.source_record_id}`} className="workspace-card"><div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold text-ink">{item.case_name || "未提供案例名称"}</h3><p className="mt-1 text-xs text-slate-500">{item.case_number || "案号未提供"} · {item.court || "法院未提供"} · {item.judgment_date || "日期未提供"}</p></div><span className="status-badge bg-[var(--court-subtle)] text-[var(--court)]">{item.legal_value}</span></div><div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">{matrixRows(item).map(([label, value]) => <section key={label} className="rounded-md border border-line bg-[var(--surface-subtle)] p-3"><div className="text-xs font-semibold text-slate-500">{label}</div><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{values(value)}</p></section>)}<section className="rounded-md border border-[var(--warning-border)] bg-[var(--warning-bg)] p-3 md:col-span-2 xl:col-span-3"><div className="text-xs font-semibold text-[var(--warning)]">使用风险与适用限制</div><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{values(item.risk.usage_risks || item.risk.usageRisks)}</p><p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-700">{values(item.risk.applicability_limits || item.risk.applicabilityLimits)}</p></section></div></article>)}</div>
      <details className="rounded-md border border-line bg-[var(--surface)]"><summary className="cursor-pointer px-4 py-3 text-sm font-medium text-ink">查看比较输入与技术审计信息</summary><div className="grid gap-2 border-t border-line px-4 py-3 text-xs text-slate-500 sm:grid-cols-2"><div>检索批次：{String(snapshot.retrieval_run_id || "未记录")}</div><div>检索版本：{String(snapshot.retrieval_version || "未记录")}</div><div>争点：{values(snapshot.issue_ids)}</div><div>引用：{values(snapshot.citation_ids)}</div><div>来源记录：{values(snapshot.source_record_ids)}</div><div>内容摘要：{String(snapshot.content_hash || "未记录")}</div></div></details>
    </>}
    {onAdvance && <div className="comparison-advance"><div><strong>类案参考已完成</strong><span>{output ? "比较矩阵已形成，可带入分析意见作为辅助材料。" : "类案比较为可选步骤，也可直接进入分析意见。"}</span></div><button type="button" className="button-primary" onClick={onAdvance}>进入分析意见<ArrowRight size={16} /></button></div>}
  </section>;
}
