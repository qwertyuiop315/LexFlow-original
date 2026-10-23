"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Check, ChevronDown, ExternalLink, RefreshCw, ShieldCheck, X } from "lucide-react";
import {
  api,
  apiErrorMessage,
  idempotentMutation,
  isNetworkError,
  operationId,
  type CaseCitationDecision,
  type CaseRetrievalRun,
  type CaseWorkspace,
} from "@/lib/api";
import { CaseComparisonPanel } from "./CaseComparisonPanel";
import { EmptyState, PanelHeading, useTransientNotice } from "./shared";

type LegalTreatment = CaseCitationDecision["legal_treatment"];

const treatmentLabels: Record<LegalTreatment, string> = {
  supporting: "支持本案观点",
  adverse: "不利因素",
  distinguished: "需区别适用",
  neutral: "中性参考",
  mixed: "利弊并存",
  unknown: "待律师判断",
};

function listValue(value: unknown) {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && Boolean(item.trim())) : [];
}

function defaultTreatment(citation: CaseCitationDecision): LegalTreatment {
  const value = citation.ranking_features.support_value;
  return typeof value === "string" && value in treatmentLabels ? value as LegalTreatment : "unknown";
}

function initialSelections(run: CaseRetrievalRun) {
  const selected = new Set<number>();
  for (const query of run.queries.filter((item) => item.status !== "stale")) {
    const adopted = query.citations.filter((item) => item.selection_status === "adopted");
    if (adopted.length) {
      for (const citation of adopted) selected.add(citation.id);
      continue;
    }
    const ranked = [...query.citations].sort((left, right) => (left.provider_rank || 10_000) - (right.provider_rank || 10_000));
    const candidate = ranked.find((item) => item.source.validation_status !== "INVALID");
    if (candidate) selected.add(candidate.id);
  }
  return selected;
}

export function CaseRetrievalReviewPanel({
  caseId,
  workspace,
  autoPrepareAllowed,
  onWorkspaceReload,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  autoPrepareAllowed: boolean;
  onWorkspaceReload: (options?: { silent?: boolean }) => Promise<boolean>;
  onAdvance: () => void;
}) {
  const retrieval = workspace.case_retrieval;
  const run = retrieval?.active_run || retrieval?.current_published_run || null;
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useTransientNotice();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [treatments, setTreatments] = useState<Record<number, LegalTreatment>>({});
  const [justPublished, setJustPublished] = useState(false);
  const [reason, setReason] = useState("律师已集中审阅类案比较因素、来源状态和适用限制，同意发布当前类案研究版本。");
  const initializedDraft = useRef("");
  const autoPrepared = useRef(false);
  const currentQueries = useMemo(() => run?.queries.filter((item) => item.status !== "stale") || [], [run]);
  const issueById = useMemo(() => new Map(workspace.issues.map((issue) => [issue.id, issue])), [workspace.issues]);
  const published = Boolean(retrieval?.current_published_run?.status === "published" && retrieval.current_published_run.id === run?.id);
  const legalResearchReady = Boolean(workspace.legal_research?.current_published_run);
  const needsPreparation = Boolean(autoPrepareAllowed && legalResearchReady && !published && (!run || currentQueries.some((query) => query.status !== "executed" || (query.citations.length && query.citations.some((item) => !item.ranking_model_version)))));
  const draftSignature = run ? `${run.id}:${run.queries.flatMap((query) => query.citations).map((item) => `${item.id}:${item.ranking_digest || ""}`).join(",")}` : "";

  useEffect(() => {
    if (published) setJustPublished(true);
  }, [published]);

  useEffect(() => {
    if (!run || initializedDraft.current === draftSignature) return;
    initializedDraft.current = draftSignature;
    setSelected(initialSelections(run));
    setTreatments(Object.fromEntries(run.queries.flatMap((query) => query.citations).map((item) => [item.id, item.legal_treatment !== "unknown" ? item.legal_treatment : defaultTreatment(item)])));
  }, [draftSignature, run]);

  async function prepare(force = false) {
    const id = operationId(`case-retrieval-draft-${caseId}`);
    setBusy("prepare"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/case-retrieval/prepare-draft`, id, {
        reason: "自动生成类案检索条件、查询候选案例并形成参考草稿。", max_results: 10, force,
      });
      setNotice("类案推荐草稿已提交，正在同步结果。");
      void onWorkspaceReload({ silent: true });
    } catch (error) {
      void onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("推荐任务已提交，正在后台核对结果。");
      } else {
        setProblem(apiErrorMessage(error, "类案推荐草稿未能完成，请重试。"));
      }
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    if (!needsPreparation || autoPrepared.current) return;
    autoPrepared.current = true;
    void prepare(false);
  }, [needsPreparation]);

  const citations = currentQueries.flatMap((query) => query.citations);
  const selectedCitations = citations.filter((item) => selected.has(item.id));
  const unresolvedQueries = currentQueries.filter((query) => query.result_status !== "no_results" && !query.citations.some((item) => selected.has(item.id)));
  const canPublish = Boolean(run && currentQueries.length && currentQueries.every((query) => query.status === "executed") && selectedCitations.length);

  function toggle(citation: CaseCitationDecision) {
    if (citation.source.validation_status === "INVALID") return;
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(citation.id)) next.delete(citation.id); else next.add(citation.id);
      return next;
    });
  }

  async function confirmAndPublish() {
    if (!run || !canPublish) return;
    const id = operationId(`case-retrieval-confirm-${caseId}`);
    setBusy("publish"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/case-retrieval/confirm-draft`, id, {
        run_id: run.id,
        reason,
        adopted_citation_ids: Array.from(selected),
        legal_treatments: Object.fromEntries(Array.from(selected).map((item) => [item, treatments[item] || "unknown"])),
      });
      setNotice("类案参考已确认，正在同步正式版本。");
      setJustPublished(true);
      await onWorkspaceReload({ silent: true });
    } catch (error) {
      await onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("发布结果正在核对；正式状态同步后可形成类案比较。");
      } else {
        setProblem(apiErrorMessage(error, "类案研究未能发布，请检查推荐选择。"));
      }
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="space-y-4">
      <PanelHeading
        title="类案参考"

        action={<button className="button-secondary" type="button" disabled={Boolean(busy) || !legalResearchReady} onClick={() => void prepare(true)}><RefreshCw size={16} className={busy === "prepare" ? "animate-spin" : ""} />重新准备推荐</button>}
      />

      {!legalResearchReady && <div className="feedback-state border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]"><AlertTriangle size={17} />请先集中确认并发布法律研究，系统随后自动准备类案推荐。</div>}
      {problem && <div role="alert" className="feedback-state border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]"><AlertTriangle size={17} />{problem}</div>}
      {notice && <div role="status" className="feedback-state border-[var(--mint-border)] bg-[var(--mint-subtle)] text-[var(--mint)]"><ShieldCheck size={17} />{notice}</div>}
      {busy === "prepare" && <div className="workspace-card flex items-center gap-3 border-[var(--ai-border)] bg-[var(--ai-50)]"><RefreshCw className="animate-spin text-[var(--ai-600)]" size={19} /><div><div className="font-medium text-ink">正在准备类案参考建议</div></div></div>}
      {!run && busy !== "prepare" ? <EmptyState title="正在等待类案研究输入"  /> : run && (
        <>
          {citations.some((item) => item.source.provider.includes("FAKE")) && <div className="feedback-state border-[var(--court-border)] bg-[var(--court-subtle)] text-[var(--court)]"><ShieldCheck size={17} />当前候选来自内置类案资料库。可用于因素比较与流程复核，正式引用前应回查裁判文书原文。</div>}
          {citations.some((item) => item.source.provider === "PKULAW_CASE_MCP") && <div className="feedback-state border-[var(--court-border)] bg-[var(--court-subtle)] text-[var(--court)]"><ShieldCheck size={17} />候选案例来自北大法宝类案 MCP。系统只在该候选集合内做因素排序，仍需律师核验原文并确认是否采用。</div>}
          <div className="verification-metrics"><div><span>争点检索</span><strong>{currentQueries.filter((item) => item.status === "executed").length}/{currentQueries.length}</strong><small>已执行查询</small></div><div><span>正式版本候选</span><strong>{selectedCitations.length}</strong><small>个类案</small></div><div data-tone={unresolvedQueries.length ? "warning" : "success"}><span>待补充选择</span><strong>{unresolvedQueries.length}</strong><small>未覆盖争点</small></div></div>
          <div className="space-y-4">{currentQueries.map((query) => {
            const issue = issueById.get(query.issue_id);
            const ranked = [...query.citations].sort((left, right) => (left.provider_rank || 10_000) - (right.provider_rank || 10_000));
            const chosen = ranked.filter((item) => selected.has(item.id));
            return <article key={query.id} className="verification-issue"><header className="border-b border-line bg-[var(--surface-subtle)] px-4 py-3"><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-medium text-[var(--court)]">{issue?.title || "当前争点"}</p><h3 className="mt-1 font-semibold text-ink">候选类案</h3></div><span className={`status-badge ${query.result_status === "no_results" || chosen.length ? "status-confirmed" : "status-pending"}`}>{query.result_status === "no_results" ? "未检出候选" : `建议采用 ${chosen.length} 个`}</span></div></header><div className="space-y-3 p-4">{query.result_status === "no_results" ? <p className="rounded-md border border-dashed border-line px-4 py-5 text-sm text-slate-500">暂无候选案例</p> : chosen.length ? chosen.map((citation) => <RecommendedCaseCard key={citation.id} citation={citation} selected treatment={treatments[citation.id] || "unknown"} onTreatment={(value) => setTreatments((current) => ({ ...current, [citation.id]: value }))} onToggle={() => toggle(citation)} />) : <p className="rounded-md border border-dashed border-line px-4 py-5 text-sm text-slate-500">暂无保留案例</p>}<details className="rounded-md border border-line bg-[var(--surface-subtle)]"><summary className="flex cursor-pointer list-none items-center justify-between px-3 py-2 text-sm font-medium text-[var(--court)]">其他候选 <ChevronDown size={15} /></summary><div className="space-y-2 border-t border-line p-3">{ranked.filter((item) => !selected.has(item.id)).map((citation) => <RecommendedCaseCard key={citation.id} citation={citation} selected={false} treatment={treatments[citation.id] || "unknown"} onTreatment={(value) => setTreatments((current) => ({ ...current, [citation.id]: value }))} onToggle={() => toggle(citation)} />)}<details className="text-xs text-slate-500"><summary className="cursor-pointer">检索记录</summary><div className="mt-2 grid gap-1 rounded-md bg-white p-3"><span>检索词：{query.confirmed_terms.join("、") || "未记录"}</span><span>Query ID：{query.id} · Revision {query.revision}</span><span>结果数：{query.result_count}</span></div></details></div></details></div></article>;
          })}</div>
          {!justPublished && <section className="publication-gate"><div className="flex flex-wrap items-center justify-between gap-4"><div className="min-w-0"><h3 className="font-semibold text-ink">律师集中确认</h3></div><button className="button-primary" type="button" disabled={Boolean(busy) || !canPublish} onClick={() => void confirmAndPublish()}><Check size={16} />确认并发布类案参考</button></div><details className="mt-3"><summary className="cursor-pointer text-xs text-[var(--court)]">修改确认说明</summary><textarea className="mt-2 min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm" value={reason} onChange={(event) => setReason(event.target.value)} /></details></section>}
          {justPublished && <CaseComparisonPanel caseId={caseId} workspace={workspace} retrievalReady onWorkspaceReload={() => onWorkspaceReload()} onAdvance={onAdvance} />}
        </>
      )}
    </section>
  );
}

function RecommendedCaseCard({ citation, selected, treatment, onTreatment, onToggle }: { citation: CaseCitationDecision; selected: boolean; treatment: LegalTreatment; onTreatment: (value: LegalTreatment) => void; onToggle: () => void }) {
  const similar = listValue(citation.ranking_features.similar_facts);
  const differences = listValue(citation.ranking_features.differences);
  const risks = listValue(citation.ranking_features.risks);
  const invalid = citation.source.validation_status === "INVALID";
  return <section className="case-position-card" data-selected={selected} data-treatment={treatment}><div className="case-position-label">{treatmentLabels[treatment]}</div><div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="entity-code">{citation.provider_rank || "–"}</span><h4 className="font-semibold text-ink">{citation.source.case_name || "未命名案例"}</h4><span className="badge bg-[var(--ai-100)] text-[var(--ai-700)]">因素比较</span></div><p className="mt-1 text-xs text-slate-500">{citation.source.case_number || "案号未提供"} · {citation.source.court_name || "法院未提供"} · {citation.source.judgment_date || "裁判日期未提供"}</p><div className="mt-3 grid gap-2 text-xs sm:grid-cols-2"><Factor title="相似事实" values={similar} /><Factor title="关键差异" values={differences} /><Factor title="裁判关键因素" values={listValue(citation.ranking_features.deciding_reason ? [citation.ranking_features.deciding_reason] : [])} /><Factor title="风险与限制" values={risks} /></div></div><button className={selected ? "button-secondary" : "button-primary"} type="button" disabled={invalid} onClick={onToggle}>{selected ? <><X size={14} />移除</> : <><Check size={14} />加入正式版本</>}</button></div>{selected && <label className="mt-3 block text-xs text-slate-500">本案处理方式<select className="mt-1 w-full rounded-md border border-line bg-white px-3 py-2 text-sm text-ink" value={treatment} onChange={(event) => onTreatment(event.target.value as LegalTreatment)}>{Object.entries(treatmentLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>}<details className="mt-2 text-xs text-slate-500"><summary className="cursor-pointer">查看案例摘要与来源</summary><p className="mt-2 rounded-md bg-white p-3 leading-6">{citation.source.provider_summary || citation.source.source_excerpt || "数据源未返回摘要。"}</p>{citation.source.source_url && !citation.source.source_url.includes("example.invalid") && <a className="mt-2 inline-flex items-center gap-1" href={citation.source.source_url} target="_blank" rel="noreferrer">打开案例来源<ExternalLink size={12} /></a>}</details></section>;
}

function Factor({ title, values }: { title: string; values: string[] }) {
  return <div className="rounded-md bg-white p-2"><strong className="text-ink">{title}</strong>{values.length ? <ul className="mt-1 space-y-1 text-slate-600">{values.map((value) => <li key={value}>• {value}</li>)}</ul> : <p className="mt-1 text-slate-400">来源未提供可核验信息</p>}</div>;
}
