"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, Check, Gavel, History, LoaderCircle, Play, RefreshCw, Scale, Sparkles,
} from "lucide-react";
import { api, apiErrorMessage, operationId, type AIOutput, type CaseWorkspace, type WorkUnit, type MemoryItem } from "@/lib/api";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { analysisLegalCitations, legalSourceProviderLabel } from "@/lib/legal-research";
import { EmptyState, StatusBadge } from "./shared";
import { ModificationComparison } from "./ModificationComparison";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

function analysisNeedsGeneration(output: AIOutput | undefined) {
  return !output || output.review_status === "已驳回";
}

function StructuredAnalysis({ output }: { output: AIOutput }) {
  const structured = ((output.meta_json as { structured?: Record<string, unknown> })?.structured || {}) as Record<string, unknown>;
  const fields: Array<[string, unknown, string]> = [
    ["暂定结论", structured.core_conclusion, "border-[var(--court-border)] bg-[var(--court-subtle)]"],
    ["风险等级", structured.risk_level, "border-[var(--warning-border)] bg-[var(--warning-bg)]"],
    ["主要理由", structured.main_reasons, "border-line bg-white"],
    ["法律方向", structured.applicable_laws || structured.legal_directions || structured.supporting_basis, "border-line bg-white"],
    ["反方观点", structured.counter_arguments, "border-line bg-white"],
    ["不确定事项", structured.uncertainties, "border-line bg-white"],
    ["证据需求", structured.evidence_needs || structured.next_evidence, "border-line bg-white"],
    ["下一步", structured.next_actions, "border-line bg-white"],
  ];
  return (
    <div className="space-y-2">
      {fields.map(([label, value, border]) => (
        <section key={label} className={`rounded-md border p-3 ${border}`}>
          <div className="text-xs font-semibold text-slate-500">{label}</div>
          <div className="mt-1 whitespace-pre-wrap text-sm leading-7 text-slate-700">{value ? (Array.isArray(value) ? value.map((v: unknown) => `• ${String(v)}`).join("\n") : String(value)) : "待生成"}</div>
        </section>
      ))}
    </div>
  );
}

export function IssueWorkbench({ caseId, workspace, busy, request, onAdvance, onWorkspaceReload }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance?: () => void; onWorkspaceReload: () => Promise<boolean> }) {
  const [selectedIssueId, setSelectedIssueId] = useState<number | null>(null);
  const [batchState, setBatchState] = useState<"idle" | "running" | "failed" | "complete">("idle");
  const [batchProgress, setBatchProgress] = useState({ completed: 0, total: 0 });
  const [batchError, setBatchError] = useState("");
  const [delivering, setDelivering] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const autoStartedKey = useRef("");
  const batchRunningRef = useRef(false);
  const reloadRef = useRef(onWorkspaceReload);
  reloadRef.current = onWorkspaceReload;
  const issues = useMemo(() => workspace.issues.filter((i) => i.status !== "已驳回"), [workspace.issues]);
  const selectedIssue = issues.find((i) => i.id === selectedIssueId) || issues[0];

  useEffect(() => {
    if (!selectedIssueId && issues[0]) setSelectedIssueId(issues[0].id);
    if (selectedIssueId && !issues.some((i) => i.id === selectedIssueId)) setSelectedIssueId(issues[0]?.id || null);
  }, [issues, selectedIssueId]);

  const issueUnit = useMemo(() => {
    if (!selectedIssue) return null;
    return workspace.work_units.find(
      (u) => u.code.startsWith("legal_analysis:") && u.parent_issue_id === selectedIssue.id
    );
  }, [selectedIssue, workspace.work_units]);

  const outputs = useMemo(() => {
    if (!issueUnit) return [];
    return workspace.ai_outputs
      .filter((o) => o.work_unit_id === issueUnit.id && o.output_type === "legal_analysis")
      .sort((a, b) => b.version - a.version);
  }, [issueUnit, workspace.ai_outputs]);

  const currentOutput = outputs.find(
    (o) => o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version
  );

  const citations = useMemo(() => {
    if (!currentOutput) return [];
    return analysisLegalCitations(currentOutput, workspace);
  }, [currentOutput, workspace]);

  // Trace for this analysis
  const relatedTraces = workspace.traces.filter((t) =>
    t.ai_output_id === currentOutput?.id || (t.object_type === "legal_analysis" && t.ai_suggestion)
  );

  const ready = Boolean(workspace.legal_research?.current_published_run && workspace.issues_adopted);
  const currentAnalysisOutputs = useMemo(() => issues.map((issue) => {
    const unit = workspace.work_units.find((item) => item.code.startsWith("legal_analysis:") && item.parent_issue_id === issue.id);
    return unit ? workspace.ai_outputs.find((output) => output.work_unit_id === unit.id && output.output_type === "legal_analysis" && output.fact_version === workspace.case.fact_version && output.issue_version === workspace.case.issue_version) : undefined;
  }), [issues, workspace.ai_outputs, workspace.case.fact_version, workspace.case.issue_version, workspace.work_units]);
  const allAnalysesGenerated = Boolean(issues.length && currentAnalysisOutputs.every((output) => !analysisNeedsGeneration(output)));
  const generatedCount = currentAnalysisOutputs.filter((output) => !analysisNeedsGeneration(output)).length;

  // A workspace refresh can arrive after the final queued unit completes but
  // before the local batch promise resolves. The actual outputs are the source
  // of truth: once every current issue has a draft, release the delivery action.
  useEffect(() => {
    if (allAnalysesGenerated) {
      setBatchState((current) => current === "running" ? "complete" : current);
      setDetailsOpen(true);
    }
  }, [allAnalysesGenerated]);

  const formAllDrafts = useCallback(async () => {
    if (!ready || !issues.length || batchRunningRef.current) return;
    batchRunningRef.current = true;
    setBatchState("running");
    setBatchError("");
    setBatchProgress({ completed: 0, total: issues.length - generatedCount });
    try {
      const prepared = await api<WorkUnit[]>(`/cases/${caseId}/analyses/prepare`, { method: "POST" });
      const currentIssueIds = new Set(issues.map((issue) => issue.id));
      const existingOutputUnitIds = new Set(
        currentAnalysisOutputs
          .filter((output) => !analysisNeedsGeneration(output))
          .map((output) => output!.work_unit_id),
      );
      const queue = prepared.filter(
        (unit) => unit.parent_issue_id && currentIssueIds.has(unit.parent_issue_id) && !existingOutputUnitIds.has(unit.id),
      );
      if (!queue.length) {
        await reloadRef.current();
        setBatchState("complete");
        return;
      }
      setBatchProgress({ completed: 0, total: queue.length });
      let cursor = 0;
      let completed = 0;
      const failures: string[] = [];
      const worker = async () => {
        while (cursor < queue.length) {
          const unit = queue[cursor++];
          try {
            await api(`/cases/${caseId}/work-units/${unit.id}/run`, { method: "POST" });
          } catch (error) {
            failures.push(`${unit.title}：${apiErrorMessage(error, "分析请求未能完成")}`);
          } finally {
            completed += 1;
            setBatchProgress({ completed, total: queue.length });
          }
        }
      };
      await Promise.all(Array.from({ length: Math.min(2, queue.length) }, () => worker()));
      await reloadRef.current();
      if (failures.length) {
        setBatchError(failures.join("；"));
        setBatchState("failed");
      } else {
        setBatchState("complete");
      }
    } catch (error) {
      setBatchError(apiErrorMessage(error, "分析任务初始化失败，请重试。"));
      setBatchState("failed");
      await reloadRef.current();
    } finally {
      batchRunningRef.current = false;
    }
  }, [caseId, currentAnalysisOutputs, generatedCount, issues, ready]);

  useEffect(() => {
    if (!ready || allAnalysesGenerated || !issues.length || busy || batchState !== "idle") return;
    const key = `${caseId}:${workspace.case.material_version}:${workspace.case.fact_version}:${workspace.case.issue_version}`;
    if (autoStartedKey.current === key) return;
    autoStartedKey.current = key;
    void formAllDrafts();
  }, [allAnalysesGenerated, batchState, busy, caseId, formAllDrafts, issues.length, ready, workspace.case.fact_version, workspace.case.issue_version, workspace.case.material_version]);

  async function confirmPublishAndAdvance() {
    if (!allAnalysesGenerated || delivering) return;
    setDelivering(true);
    try {
      const delivered = await request(`/cases/${caseId}/analyses/deliver`, "POST", {
        operation_id: operationId(`analysis-delivery-${caseId}`),
        reason: "律师集中审阅后确认完整分析集合，并据此形成法律意见书草稿。",
      });
      if (!delivered) return;

      // The endpoint only acknowledges after it has created the reviewable
      // opinion draft. Refresh before navigation so the report page never
      // opens with an empty, stale workspace projection.
      const refreshed = await onWorkspaceReload();
      if (refreshed) onAdvance?.();
    } finally {
      setDelivering(false);
    }
  }

  return (
    <section className="space-y-5">
      {/* Header */}
      <div className="section-header">
        <div className="min-w-0">
          <h2>分析意见</h2>

        </div>
        <div className="flex flex-wrap gap-2">
          {ready && !allAnalysesGenerated && batchState !== "running" && (
            <button className="button-primary" disabled={Boolean(busy) || !issues.length} onClick={() => void formAllDrafts()}>
              <Play size={16} />{batchState === "failed" ? "继续形成剩余草稿" : batchState === "complete" ? "重新形成待处理项" : "形成全部分析草稿"}
            </button>
          )}
          {allAnalysesGenerated && (
            <button className="button-primary" disabled={delivering} onClick={() => void confirmPublishAndAdvance()}>
              {delivering ? <LoaderCircle size={16} className="animate-spin" /> : <Check size={16} />}确认并起草意见书
            </button>
          )}
        </div>
      </div>

      {!ready && <div className="feedback-state border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]"><AlertTriangle size={17} />需要先确认事实、争点并完成法律研究。</div>}

      {ready && !allAnalysesGenerated && (
        <div className={`rounded-lg border px-4 py-4 ${batchState === "failed" ? "border-[var(--warning-border)] bg-[var(--warning-bg)]" : "border-[var(--court-border)] bg-[var(--court-subtle)]"}`} role="status" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-start gap-3">
              {batchState === "running" ? <LoaderCircle size={20} className="mt-0.5 shrink-0 animate-spin text-[var(--court)]" /> : <Scale size={20} className="mt-0.5 shrink-0 text-[var(--court)]" />}
              <div>
                <h3 className="text-sm font-semibold text-ink">{batchState === "failed" ? "部分分析草稿未能形成" : batchState === "running" ? "正在生成分析草稿" : "准备分析"}</h3>
                <p className="mt-1 text-xs leading-6 text-slate-600">
                  {batchState === "failed"
                    ? `已完成 ${generatedCount} 个草稿，可继续剩余争点。`
                    : `已完成 ${generatedCount}/${issues.length} 个争点。`}
                </p>
                {batchError && <p className="mt-2 text-xs leading-5 text-[var(--danger)]">{batchError}</p>}
              </div>
            </div>
            {batchState === "running" && <span className="version-chip version-chip-court">本次进度 {batchProgress.completed}/{batchProgress.total || issues.length}</span>}
          </div>
        </div>
      )}

      <details className="rounded-lg border border-line bg-white" open={detailsOpen} onToggle={(event) => setDetailsOpen(event.currentTarget.open)}>
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-ink">逐争点分析明细</h3>
          </div>
          <span className="version-chip version-chip-court">已形成 {generatedCount}/{issues.length}</span>
        </summary>
        <div className="space-y-4 border-t border-line p-4">
      <div className="flex flex-wrap gap-2">
        {issues.map((issue) => {
          const unit = workspace.work_units.find((u) => u.code.startsWith("legal_analysis:") && u.parent_issue_id === issue.id);
          const output = unit ? workspace.ai_outputs.find((o) => o.work_unit_id === unit.id && o.output_type === "legal_analysis" && o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version) : undefined;
          return (
            <button key={issue.id} type="button" onClick={() => setSelectedIssueId(issue.id)}
              className={`rounded-lg border px-4 py-3 text-left transition ${selectedIssue?.id === issue.id ? "border-[var(--court)] bg-[var(--court-subtle)]" : "border-line hover:bg-[var(--surface-subtle)]"}`}>
              <div className="flex items-center gap-2">
                <Gavel size={14} className={selectedIssue?.id === issue.id ? "text-[var(--court)]" : "text-slate-400"} />
                <span className="text-sm font-medium text-ink">{issue.title}</span>
              </div>
              <div className="mt-1 flex flex-wrap gap-1.5 text-[11px]">
                <span className={`badge-compact ${output?.review_status === "已接受" || output?.review_status === "已修改" ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
                  {output?.review_status || issue.status}
                </span>
                {output?.execution_mode === "llm" && <span className="badge-compact bg-[var(--ai-100)] text-[var(--ai-600)]">大模型</span>}
                {!output && batchState === "running" && <span className="badge-compact bg-slate-100 text-slate-500">排队处理中</span>}
              </div>
            </button>
          );
        })}
        {!issues.length && <EmptyState title="尚未识别争点"  />}
      </div>

      {/* Selected issue detail */}
      {selectedIssue && (
        <>
          {/* Citations */}
          {citations.length > 0 && (
            <section className="rounded-lg border border-line bg-white p-4">
              <h3 className="mb-3 text-sm font-semibold text-ink">引用的法律依据</h3>
              <div className="space-y-2">
                {citations.map((c) => (
                  <div key={c.citation_id} className="flex items-start gap-3 rounded-md border border-line p-2.5">
                    <Scale size={14} className="mt-0.5 shrink-0 text-[var(--court)]" />
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-ink">{c.title}</p>
                      <p className="text-xs text-slate-500">{c.article_number} · {legalSourceProviderLabel(c.provider)}</p>
                    </div>
                    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] ${c.validation_status === "VALID" ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>{c.validation_status}</span>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Analysis content */}
          {currentOutput ? (
            <section className="rounded-lg border border-line bg-white p-5">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Scale size={16} className="text-[var(--court)]" />
                  <h3 className="font-semibold text-ink">法律分析草稿</h3>
                  <span className="text-xs text-slate-400">V{currentOutput.version}</span>
                </div>
                <span className={`badge-compact ${currentOutput.execution_mode === "llm" ? "bg-[var(--ai-100)] text-[var(--ai-600)]" : "bg-slate-100 text-slate-500"}`}>
                  {currentOutput.execution_mode === "fallback" ? "备用模式" : "系统辅助形成"}
                </span>
              </div>
              <div className="mb-4 flex justify-end">
                <button className="button-secondary" disabled={Boolean(busy) || batchState === "running" || !issueUnit} onClick={() => issueUnit && request(`/cases/${caseId}/work-units/${issueUnit.id}/run`)}>
                  <RefreshCw size={15} />重新形成此项
                </button>
              </div>
              <StructuredAnalysis output={currentOutput} />

              {/* Lawyer review section */}
              <div className="mt-5 border-t border-line pt-5">
                <div className="mb-3 flex items-center gap-2">
                  <Check size={14} className="text-[var(--court)]" />
                  <h4 className="text-sm font-semibold text-ink">律师复核</h4>
                  <span className="text-xs text-slate-400">系统辅助整理，律师审核判断</span>
                </div>
                <ReviewActions output={currentOutput} busy={busy} request={request} />
              </div>

              {/* Modification history */}
              {relatedTraces.length > 0 && (
                <div className="mt-5 border-t border-line pt-5">
                  <div className="mb-3 flex items-center gap-2">
                    <History size={14} className="text-slate-400" />
                    <h4 className="text-sm font-semibold text-slate-600">修改记录</h4>
                  </div>
                  <ModificationComparison traces={relatedTraces} emptyLabel="暂无修改记录。" />
                </div>
              )}
            </section>
          ) : ready ? (
            <EmptyState title={batchState === "running" ? "正在形成该争点的分析草稿" : "该争点尚未形成分析草稿"}  />
          ) : null}
        </>
      )}
        </div>
      </details>
    </section>
  );
}

function ReviewActions({ output, busy, request }: { output: AIOutput; busy: string; request: Request }) {
  const [revision, setRevision] = useState(output.reviewed_content || output.content);
  const [reason, setReason] = useState("人工复核后确认。");
  const [showEdit, setShowEdit] = useState(false);
  useEffect(() => setRevision(output.reviewed_content || output.content), [output.id]);

  const submit = (action: string, body: Record<string, unknown> = {}) =>
    request(`/ai-outputs/${output.id}/review`, "POST", { action, ...body, reason });

  return (
    <div>
      {output.review_status === "已接受" || output.review_status === "已修改" ? (
        <div className="rounded-md bg-[var(--mint-subtle)] px-4 py-3">
          <div className="flex items-center gap-2 text-sm text-[var(--mint)]"><Check size={16} />已复核</div>

          <button className="button-secondary mt-2" disabled={Boolean(busy)} onClick={() => submit("驳回")}>驳回重新分析</button>
        </div>
      ) : (
        <div>
          {!showEdit ? (
            <div className="flex flex-wrap gap-2">
              <button className="button-primary" disabled={Boolean(busy)} onClick={() => submit("接受", { human_revision: output.content })}><Check size={15} />接受</button>
              <button className="button-secondary" disabled={Boolean(busy)} onClick={() => setShowEdit(true)}>✎ 修改后确认</button>
              <button className="button-secondary" disabled={Boolean(busy)} onClick={() => submit("驳回")}>驳回</button>
            </div>
          ) : (
            <div className="space-y-3 rounded-md border border-line bg-[var(--surface-subtle)] p-4">
              <textarea className="min-h-32 w-full rounded-md border border-line px-3 py-2 text-sm" value={revision} onChange={(e) => setRevision(e.target.value)} placeholder="修改分析结论" />
              <input className="w-full rounded-md border border-line px-3 py-2 text-sm" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="修改原因" />
              <div className="flex gap-2">
                <button className="button-primary" disabled={Boolean(busy)} onClick={() => submit("修改", { human_revision: revision })}>保存修改</button>
                <button className="button-secondary" disabled={Boolean(busy)} onClick={() => setShowEdit(false)}>取消</button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}


/** 法律记忆沉淀：将已完成复核的分析作为可复用经验沉淀为法律记忆。
 * 这是既有能力（AnalysisPanel 曾提供）在重构后的恢复，非新增功能。 */
function MemorySink({ caseId, workspace, issueUnit, output, busy, request }: {
  caseId: number; issueUnit: WorkUnit | null; output: AIOutput; busy: string; request: Request;
  workspace: CaseWorkspace;
}) {
  const flowUnit = issueUnit || workspace.work_units.find((u) => u.ai_output_id === output.id);
  const [candidate, setCandidate] = useState<MemoryItem | null>(
    workspace.memory_candidates?.find((m) => m.source_work_unit_id === flowUnit?.id) || null
  );
  const [generating, setGenerating] = useState(false);
  const [memoryEdit, setMemoryEdit] = useState<MemoryItem | null>(null);

  if (!flowUnit) return null;
  const reviewed = ["已接受", "已修改"].includes(output.review_status);

  async function generateCandidate() {
    if (!flowUnit) return;
    setGenerating(true);
    try {
      const created = await api<MemoryItem>(`/work-units/${flowUnit.id}/memory-candidate`, {
        method: "POST", headers: { "Content-Type": "application/json" },
      });
      setCandidate(created);
    } catch { /* 静默：依赖 WorkspaceAssistant 的审计端展示错误 */ }
    finally { setGenerating(false); }
  }

  async function decideCandidate(action: string, body: Record<string, unknown> = {}) {
    if (!candidate) return;
    await request(`/memory/${candidate.id}/decision`, "POST", {
      action, reason: "人工核验法律分析后的经验沉淀决策。",
      title: candidate.title, rule_summary: candidate.rule_summary,
      decision_pattern: candidate.decision_pattern, category: candidate.category,
      ...body,
    });
  }

  return (
    <div className="mt-5 border-t border-line pt-5">
      <div className="mb-3 flex items-center gap-2">
        <Sparkles size={14} className="text-[var(--court)]" />
        <h4 className="text-sm font-semibold text-ink">保存到法律记忆</h4>
      </div>
      {!reviewed ? <span className="text-xs text-slate-500">待律师复核</span> : !candidate ? (
        <button className="button-secondary" type="button" disabled={Boolean(busy) || generating} onClick={() => void generateCandidate()}>
          <Sparkles size={15} />{generating ? "整理中…" : "整理候选记录"}
        </button>
      ) : (
        <div className="rounded-md border border-[var(--ai-border)] bg-[var(--ai-100)] p-4">
          <div className="flex items-center gap-2">
            <h5 className="font-medium text-ink">{candidate.title}</h5>
            <StatusBadge status={candidate.status} />
          </div>
          <p className="mt-2 text-xs text-slate-600">{candidate.rule_summary}</p>
          {candidate.status === "候选" && (
            <div className="mt-3 flex flex-wrap gap-2">
              <button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => void decideCandidate("批准沉淀")}>确认保存</button>
              <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => setMemoryEdit(candidate)}>编辑</button>
              <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => void decideCandidate("忽略")}>忽略</button>
            </div>
          )}
          {memoryEdit?.id === candidate.id && (
            <div className="mt-3 space-y-2">
              <input className="w-full rounded-md border border-line px-3 py-2 text-sm" value={memoryEdit.title} onChange={(e) => setMemoryEdit({ ...memoryEdit, title: e.target.value })} />
              <textarea className="min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm" value={memoryEdit.rule_summary} onChange={(e) => setMemoryEdit({ ...memoryEdit, rule_summary: e.target.value })} />
              <button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => void decideCandidate("修改后沉淀", { title: memoryEdit.title, rule_summary: memoryEdit.rule_summary, decision_pattern: memoryEdit.decision_pattern, category: memoryEdit.category })}>保存修改</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
