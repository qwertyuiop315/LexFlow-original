"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, Check, ChevronDown, ExternalLink, RefreshCw, ShieldCheck, X } from "lucide-react";
import {
  api,
  idempotentMutation,
  isNetworkError,
  operationId,
  type CaseWorkspace,
  type IssueLegalCitation,
  type LegalResearchRun,
} from "@/lib/api";
import { legalSourceProviderLabel, parseLegalResearchError } from "@/lib/legal-research";
import { EmptyState, PanelHeading, useTransientNotice } from "./shared";

const validationLabel: Record<string, string> = {
  VALID: "效力校验通过",
  VALID_WITH_WARNING: "有效但需核验",
  UNKNOWN: "效力待核验",
  INVALID: "不可采用",
};

const relevanceLabel: Record<string, string> = {
  direct: "直接支撑",
  indirect: "间接支撑",
  background: "背景规则",
  not_relevant: "不建议采用",
  unassessed: "尚未评估相关性",
};

function initialSelections(run: LegalResearchRun) {
  const selected = new Set<number>();
  for (const query of run.queries.filter((item) => item.status !== "stale")) {
    const adopted = query.citations.filter((item) => item.selection_status === "adopted");
    if (adopted.length) {
      for (const citation of adopted) selected.add(citation.id);
      continue;
    }
    const ranked = [...query.citations].sort((left, right) => (left.ai_rank || 10_000) - (right.ai_rank || 10_000));
    const direct = ranked.filter((item) => item.source.validation_status === "VALID" && ["direct", "indirect"].includes(item.ai_relevance || ""));
    const fallback = ranked.find((item) => item.source.validation_status === "VALID" && item.ai_relevance !== "not_relevant");
    for (const citation of direct.slice(0, 2)) selected.add(citation.id);
    if (!direct.length && fallback) selected.add(fallback.id);
  }
  return selected;
}

export function LegalResearchReviewPanel({
  caseId,
  workspace,
  onWorkspaceReload,
  onReturnToIssues,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  onWorkspaceReload: (options?: { silent?: boolean }) => Promise<boolean>;
  onReturnToIssues: () => void;
  onAdvance: () => void;
}) {
  const research = workspace.legal_research;
  const run = research?.active_run || research?.current_published_run || null;
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useTransientNotice(12000);
  const [verifying, setVerifying] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [warningAcknowledged, setWarningAcknowledged] = useState<Set<number>>(new Set());
  const [reason, setReason] = useState("律师已集中审阅推荐法律依据、相关性说明和效力提示，同意发布当前研究版本。");
  const initializedDraft = useRef("");
  const autoPrepared = useRef(false);

  const currentQueries = useMemo(() => run?.queries.filter((item) => item.status !== "stale") || [], [run]);
  const issueById = useMemo(() => new Map(workspace.issues.map((issue) => [issue.id, issue])), [workspace.issues]);
  const published = Boolean(research?.current_published_run?.status === "published" && research.current_published_run.id === run?.id);
  const needsPreparation = Boolean(
    workspace.facts_adopted
      && workspace.issues_adopted
      && !published
      && (!run || currentQueries.some((query) => query.status !== "executed" || !["completed", "deterministic"].includes(query.ranking_status))),
  );
  const draftSignature = run ? `${run.id}:${run.queries.flatMap((query) => query.citations).map((item) => `${item.id}:${item.ai_recommendation_version || 0}`).join(",")}` : "";
  const hasResearchDraft = Boolean(run);

  useEffect(() => {
    if (!run || initializedDraft.current === draftSignature) return;
    initializedDraft.current = draftSignature;
    setSelected(initialSelections(run));
    setWarningAcknowledged(new Set(run.queries.flatMap((query) => query.citations).filter((item) => Boolean(item.warning_acknowledged_at)).map((item) => item.id)));
  }, [draftSignature, run]);

  async function prepare(force = false) {
    const id = operationId(`legal-research-draft-${caseId}`);
    setBusy("prepare"); setVerifying(false); setProblem(""); setNotice("");
    try {
      const prepared = await idempotentMutation<LegalResearchRun>(`/cases/${caseId}/legal-research/prepare-draft`, id, {
        reason: "自动生成检索条件、检索候选来源并形成推荐草稿。", force,
      });
      setNotice(`法律依据推荐 R${prepared.generation_version} 已形成，正在同步审查结果。`);
      void onWorkspaceReload({ silent: true });
    } catch (error) {
      if (isNetworkError(error)) {
        setVerifying(true);
        setNotice("连接中断，正在核对后端是否已创建研究任务。");
      } else {
        setVerifying(false);
        setProblem(parseLegalResearchError(error).message);
      }
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    if (!verifying || run) {
      if (run) setVerifying(false);
      return;
    }
    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      void onWorkspaceReload({ silent: true }).then(() => {
        if (attempts < 4) return;
        window.clearInterval(timer);
        setVerifying(false);
        setNotice("");
        setProblem("后端未创建法律研究任务。请点击“开始准备法律依据”重试；如仍失败，请管理员查看后端日志。");
      });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [onWorkspaceReload, run, verifying]);

  useEffect(() => {
    if (!needsPreparation || autoPrepared.current) return;
    autoPrepared.current = true;
    void prepare(false);
  }, [needsPreparation]);

  const citations = currentQueries.flatMap((query) => query.citations);
  const selectedCitations = citations.filter((item) => selected.has(item.id));
  const selectedUniqueSourceCount = new Set(selectedCitations.map((item) => item.source_record_id)).size;
  const warningSelections = selectedCitations.filter((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status));
  const missingCoverage = currentQueries.filter((query) => {
    const slot = run?.support_plans.flatMap((plan) => plan.slots).find((item) => item.id === query.support_slot_id);
    return Boolean(slot?.required && !slot.waived && !query.citations.some((item) => selected.has(item.id)));
  });
  const canPublish = Boolean(
    run
      && currentQueries.length
      && currentQueries.every((query) => query.status === "executed")
      && selectedCitations.length
      && warningSelections.every((item) => warningAcknowledged.has(item.id)),
  );

  function toggleCitationGroup(group: IssueLegalCitation[]) {
    const remove = group.some((item) => selected.has(item.id));
    setSelected((current) => {
      const next = new Set(current);
      for (const citation of group) {
        if (citation.source.validation_status === "INVALID") continue;
        if (remove) next.delete(citation.id); else next.add(citation.id);
      }
      return next;
    });
  }

  function acknowledgeWarningGroup(group: IssueLegalCitation[], checked: boolean) {
    setWarningAcknowledged((current) => {
      const next = new Set(current);
      for (const citation of group) {
        if (!["VALID_WITH_WARNING", "UNKNOWN"].includes(citation.source.validation_status)) continue;
        if (checked) next.add(citation.id); else next.delete(citation.id);
      }
      return next;
    });
  }

  async function confirmAndPublish() {
    if (!run || !canPublish) return;
    const id = operationId(`legal-research-confirm-${caseId}`);
    setBusy("publish"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/legal-research/confirm-draft`, id, {
        run_id: run.id,
        reason,
        adopted_citation_ids: Array.from(selected),
        acknowledge_warning_citation_ids: Array.from(warningAcknowledged).filter((item) => selected.has(item)),
      });
      setNotice("法律依据已确认，正在同步正式版本。");
      void onWorkspaceReload({ silent: true });
      onAdvance();
    } catch (error) {
      void onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("发布结果正在核对；可先查看下一步，正式状态以同步结果为准。");
        onAdvance();
      } else {
        setProblem(parseLegalResearchError(error).message);
      }
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="space-y-4">
      <PanelHeading
        title="法律研究"

        action={<button className={hasResearchDraft ? "button-secondary" : "button-primary"} type="button" disabled={Boolean(busy) || verifying || !workspace.issues_adopted} onClick={() => void prepare(hasResearchDraft)}><RefreshCw size={16} className={busy === "prepare" || verifying ? "animate-spin" : ""} />{busy === "prepare" ? "正在准备法律依据" : verifying ? "正在核对研究任务" : hasResearchDraft ? "重新准备推荐" : "开始准备法律依据"}</button>}
      />

      {problem && <div role="alert" className="feedback-state border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]"><AlertTriangle size={17} />{problem}</div>}
      {notice && <div role="status" className="feedback-state border-[var(--mint-border)] bg-[var(--mint-subtle)] text-[var(--mint)]"><ShieldCheck size={17} />{notice}</div>}
      {busy === "prepare" && <div className="workspace-card flex items-center gap-3 border-[var(--ai-border)] bg-[var(--ai-50)]"><RefreshCw className="animate-spin text-[var(--ai-600)]" size={19} /><div><div className="font-medium text-ink">正在准备法律依据建议</div></div></div>}
      {verifying && !run && <div className="workspace-card flex items-center gap-3 border-[var(--warning-border)] bg-[var(--warning-bg)]"><RefreshCw className="animate-spin text-[var(--warning)]" size={19} /><div><div className="font-medium text-ink">正在核对研究任务</div></div></div>}

      {!run && busy !== "prepare" && !verifying ? (
        workspace.workflow_state?.issues_confirmed && !workspace.issues_adopted
          ? <EmptyState
              title="争点尚未发布为正式版本"

              action={<button type="button" className="button-primary" onClick={onReturnToIssues}>返回争点并发布</button>}
            />
          : <EmptyState
              title="尚未准备法律依据"

              action={<button type="button" className="button-primary" disabled={!workspace.issues_adopted} onClick={() => void prepare(false)}><RefreshCw size={16} />开始准备法律依据</button>}
            />
      ) : run && (
        <>
          <div className="verification-metrics">
            <div><span>法律问题覆盖</span><strong>{currentQueries.length - missingCoverage.length}/{currentQueries.length}</strong><small>必需支撑项</small></div>
            <div><span>正式版本候选</span><strong>{selectedUniqueSourceCount}</strong><small>条核心依据</small></div>
            <div data-tone={warningSelections.length ? "warning" : "success"}><span>需特别核验</span><strong>{warningSelections.length}</strong><small>效力或版本提示</small></div>
          </div>

          <div className="space-y-4">
            {Array.from(new Set(currentQueries.map((query) => query.issue_id).filter((item): item is number => item !== null))).map((issueId) => {
              const issueQueries = currentQueries.filter((query) => query.issue_id === issueId);
              const issue = issueById.get(issueId);
              const groups = Array.from(issueQueries.flatMap((query) => query.citations).reduce((result, citation) => {
                const current = result.get(citation.source_record_id) || [];
                current.push(citation);
                result.set(citation.source_record_id, current);
                return result;
              }, new Map<number, IssueLegalCitation[]>()).values()).sort((left, right) => (left[0].ai_rank || 10_000) - (right[0].ai_rank || 10_000));
              const chosenGroups = groups.filter((group) => group.some((item) => selected.has(item.id)));
              const otherGroups = groups.filter((group) => !group.some((item) => selected.has(item.id)));
              const covered = issueQueries.filter((query) => query.citations.some((item) => selected.has(item.id))).length;
              return <article key={issueId} className="verification-issue">
                <header className="border-b border-line bg-[var(--surface-subtle)] px-4 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-medium text-[var(--court)]">核心争点</p><h3 className="mt-1 font-semibold text-ink">{issue?.title || issueQueries[0]?.issue_title_snapshot}</h3><p className="mt-1 text-xs text-slate-500">{issueQueries.length} 个法律问题</p></div><span className={`status-badge ${covered === issueQueries.length ? "status-confirmed" : "status-pending"}`}>法律支撑 {covered}/{issueQueries.length}</span></div>
                </header>
                <div className="space-y-3 p-4">
                  {chosenGroups.length ? chosenGroups.map((group) => <RecommendedLawCard key={group[0].source_record_id} citation={group[0]} supportCount={group.length} selected warningAcknowledged={group.filter((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status)).every((item) => warningAcknowledged.has(item.id))} onToggle={() => toggleCitationGroup(group)} onWarning={(checked) => acknowledgeWarningGroup(group, checked)} />) : <p className="rounded-md border border-dashed border-line px-4 py-5 text-sm text-slate-500">暂无可用依据</p>}
                  <details className="rounded-md border border-line bg-[var(--surface-subtle)]">
                    <summary className="flex cursor-pointer list-none items-center justify-between px-3 py-2 text-sm font-medium text-[var(--court)]">查看其他候选与检索依据 <ChevronDown size={15} /></summary>
                    <div className="space-y-2 border-t border-line p-3">{otherGroups.map((group) => <RecommendedLawCard key={group[0].source_record_id} citation={group[0]} supportCount={group.length} selected={false} warningAcknowledged={false} onToggle={() => toggleCitationGroup(group)} onWarning={(checked) => acknowledgeWarningGroup(group, checked)} />)}<details className="text-xs text-slate-500"><summary className="cursor-pointer">检索记录</summary><div className="mt-2 space-y-2 rounded-md bg-white p-3">{issueQueries.map((query) => <div key={query.id} className="border-b border-line-subtle pb-2 last:border-0"><strong className="text-ink">{query.support_slot_title || query.issue_title}</strong><p className="mt-1">检索词：{query.confirmed_terms.join("、") || "未记录"}</p><p>Prompt：{query.ranking_prompt_version || "deterministic"} · Query {query.id} · R{query.revision}</p></div>)}</div></details></div>
                  </details>
                </div>
              </article>;
            })}
          </div>

          {published ? (
            <div className="comparison-advance">
              <div>
                <strong>法律依据正式版本已发布</strong>
                <span>研究 V{run.published_version || 1} 已绑定 {selectedUniqueSourceCount} 条经审查来源，可继续查看类案参考。</span>
              </div>
              <button type="button" className="button-primary" onClick={onAdvance}>进入类案参考<ArrowRight size={16} /></button>
            </div>
          ) : <section className="publication-gate">
            <div className="flex flex-wrap items-center justify-between gap-4"><div className="min-w-0"><h3 className="font-semibold text-ink">律师集中确认</h3></div><button className="button-primary" type="button" disabled={Boolean(busy) || !canPublish} onClick={() => void confirmAndPublish()}><Check size={16} />确认并发布法律依据</button></div>
            <details className="mt-3"><summary className="cursor-pointer text-xs text-[var(--court)]">修改确认说明</summary><textarea className="mt-2 min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm" value={reason} onChange={(event) => setReason(event.target.value)} /></details>
          </section>}
        </>
      )}
    </section>
  );
}

function RecommendedLawCard({ citation, supportCount, selected, warningAcknowledged, onToggle, onWarning }: { citation: IssueLegalCitation; supportCount: number; selected: boolean; warningAcknowledged: boolean; onToggle: () => void; onWarning: (checked: boolean) => void }) {
  const invalid = citation.source.validation_status === "INVALID";
  const warning = ["VALID_WITH_WARNING", "UNKNOWN"].includes(citation.source.validation_status);
  const validationTone = invalid ? "invalid" : warning ? "warning" : "valid";
  return <section className="source-verification-card" data-selected={selected} data-validation={validationTone}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="entity-code">{citation.ai_rank || "–"}</span><h4 className="font-semibold text-ink">{citation.source.title} {citation.source.article_number || ""}</h4><span className="badge bg-[var(--ai-100)] text-[var(--ai-700)]">{relevanceLabel[citation.ai_relevance || ""] || "相关来源"}</span>{supportCount > 1 && <span className="badge bg-white text-slate-600">覆盖 {supportCount} 个法律问题</span>}</div><p className="mt-2 text-sm leading-6 text-slate-700"><span className="font-medium text-ink">推荐依据：</span>{citation.ai_reasoning || citation.source.provider_summary || "尚无相关性说明。"}</p>{citation.ai_limitations && <p className="mt-2 text-xs text-[var(--warning)]">适用提示：{citation.ai_limitations}</p>}<p className="mt-2 text-xs text-slate-500">{legalSourceProviderLabel(citation.source.provider)} · {validationLabel[citation.source.validation_status] || citation.source.validation_status}</p></div><button className={selected ? "button-secondary" : "button-primary"} type="button" disabled={invalid} onClick={onToggle}>{selected ? <><X size={14} />移除</> : <><Check size={14} />加入正式版本</>}</button></div>
    <div className="source-verification-meta">
      <span><strong>效力</strong>{validationLabel[citation.source.validation_status] || citation.source.validation_status}</span>
      <span><strong>版本</strong>{citation.source.version_label || "未提供"}</span>
      <span><strong>施行日期</strong>{citation.source.effective_date || "未提供"}</span>
      <span><strong>最后核验</strong>{citation.source.validated_at ? new Date(citation.source.validated_at).toLocaleDateString("zh-CN") : "待核验"}</span>
    </div>
    {warning && selected && <label className="mt-3 flex items-start gap-2 rounded-md bg-[var(--warning-bg)] p-2 text-xs text-[var(--warning)]"><input className="mt-0.5" type="checkbox" checked={warningAcknowledged} onChange={(event) => onWarning(event.target.checked)} /><span>我已核验该来源的效力、版本和案件时点，并确认保留警告。</span></label>}
    <details className="mt-2 text-xs text-slate-500"><summary className="cursor-pointer">查看条文正文与来源</summary><p className="mt-2 whitespace-pre-wrap rounded-md bg-white p-3 leading-6">{citation.source.article_text || "数据库未返回可核验正文"}</p>{citation.source.source_url && !citation.source.source_url.includes("example.invalid") && <a className="mt-2 inline-flex items-center gap-1" href={citation.source.source_url} target="_blank" rel="noreferrer">打开数据库来源<ExternalLink size={12} /></a>}</details>
  </section>;
}
