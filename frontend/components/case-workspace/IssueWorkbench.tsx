"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Check, Pencil, Play, RefreshCw, Save, Sparkles, X } from "lucide-react";
import { api, apiErrorMessage, operationId, type AIOutput, type CaseWorkspace, type WorkUnit, type MemoryItem } from "@/lib/api";
import { analysisLegalCitations, legalSourceProviderLabel } from "@/lib/legal-research";
import type { Tone } from "@/lib/tone";
import { Nil, Pip } from "@/components/ui/Display";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { recordTone, StatusBadge } from "./shared";
import { Cells, StageFoot, StageHead, StepBoard } from "./StepBoard";
import { ModificationComparison } from "./ModificationComparison";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

function analysisNeedsGeneration(output: AIOutput | undefined) {
  return !output || output.review_status === "已驳回";
}

function asText(value: unknown) {
  if (Array.isArray(value)) return value.map((item) => String(item)).filter((item) => item.trim());
  return value ? [String(value)] : [];
}

/** 把结构化分析拆成：结论（大字）、下一步（便签）、其余各节。没有内容的节不占位置。 */
function StructuredAnalysis({ output, citations, original }: { output: AIOutput; citations: ReturnType<typeof analysisLegalCitations>; original?: boolean }) {
  const structured = ((output.meta_json as { structured?: Record<string, unknown> })?.structured || {}) as Record<string, unknown>;
  const conclusion = asText(structured.core_conclusion);
  const next = asText(structured.next_actions);
  const evidence = asText(structured.evidence_needs || structured.next_evidence);
  const sections: Array<[string, string[]]> = ([
    ["主要理由", asText(structured.main_reasons)],
    ["法律方向", asText(structured.applicable_laws || structured.legal_directions || structured.supporting_basis)],
    ["反方观点", asText(structured.counter_arguments)],
    ["不确定事项", asText(structured.uncertainties)],
  ] as Array<[string, string[]]>).filter(([, lines]) => lines.length > 0);
  // 同一条法律可能支撑几个问题，列一次就够
  const laws = citations.filter((citation, index) => citations.findIndex((item) => item.title === citation.title && item.article_number === citation.article_number) === index);
  const lines = (items: string[]) => items.length > 1 ? <ul className="stage-lines">{items.map((item, index) => <li key={index}><Pip tone="none" /><span>{item}</span></li>)}</ul> : <p>{items[0]}</p>;
  if (!original && output.reviewed_content && output.review_status === "已修改") return <>
    <p className="stage-text">{output.reviewed_content}</p>
    <details className="fold"><summary>查看系统原分析</summary><StructuredAnalysis output={output} citations={citations} original /></details>
  </>;
  if (!conclusion.length && !sections.length && !next.length && !evidence.length) return output.content.replace(/[{}\[\]\s]/g, "") ? <p className="stage-text">{output.content}</p> : <Nil title="这份草稿没有内容，请重新形成" />;
  return <div className="stage-cols">
    <div className="stage-sec">
      <p className="stage-lead">{conclusion.join("\n") || "暂定结论待生成。"}</p>
      {sections.map(([label, items]) => <section className="stage-sec" key={label}><h4>{label}</h4>{lines(items)}</section>)}
      {laws.length > 0 && <section className="stage-sec"><h4>引用的法律依据</h4><ul className="stage-lines">{laws.map((citation) => <li key={citation.citation_id}>
        <Pip tone={citation.validation_status === "VALID" ? "ok" : "near"} label={citation.validation_status} />
        <span><strong>{citation.title}</strong> {citation.article_number}<br /><small className="text-ink-3">{legalSourceProviderLabel(citation.provider)}</small></span>
      </li>)}</ul></section>}
    </div>
    <div className="stage-sec">
      {structured.risk_level ? <p className={`ban ${String(structured.risk_level).includes("低") ? "ok" : String(structured.risk_level).includes("高") ? "bad" : ""}`}><strong>风险等级：{String(structured.risk_level)}</strong></p> : null}
      {(next.length > 0 || evidence.length > 0) && <aside className="note stage-sec">
        {next.length > 0 && <div><h3>下一步</h3>{lines(next)}</div>}
        {evidence.length > 0 && <div><h3>证据需求</h3>{lines(evidence)}</div>}
      </aside>}
    </div>
  </div>;
}

export function IssueWorkbench({ caseId, workspace, busy, request, onAdvance, onWorkspaceReload }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance?: () => void; onWorkspaceReload: () => Promise<boolean> }) {
  const [selectedIssueId, setSelectedIssueId] = useState<number | null>(null);
  const [batchState, setBatchState] = useState<"idle" | "running" | "failed" | "complete">("idle");
  const [batchProgress, setBatchProgress] = useState({ completed: 0, total: 0 });
  const [batchError, setBatchError] = useState("");
  const [delivering, setDelivering] = useState(false);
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

  const rows = issues.map((issue, index) => ({ issue, output: currentAnalysisOutputs[index] }));
  const at = issues.findIndex((issue) => issue.id === selectedIssue?.id);
  const reviewedCount = currentAnalysisOutputs.filter((output) => output && ["已接受", "已修改"].includes(output.review_status)).length;
  const running = batchState === "running";
  const delivered = allAnalysesGenerated && workspace.case.analysis_version > 0 && reviewedCount === issues.length;
  const tone: Tone = batchState === "failed" ? "miss" : delivered ? "ok" : generatedCount ? "near" : "none";

  return (
    <StepBoard
      tone={tone}
      count={issues.length ? <>{generatedCount}<small>/{issues.length}</small></> : undefined}
      unit={!issues.length ? "尚未识别争点" : running ? "个争点，正在分析" : batchState === "failed" ? "个争点已分析，部分失败" : "个争点已分析"}
      listLabel="按争点查看分析"
      items={rows.map(({ issue, output }) => ({ key: issue.id, tone: output ? recordTone(output.review_status) : "none", title: issue.title, value: output ? output.review_status : running ? "排队中" : "未形成" }))}
      activeKey={selectedIssue?.id}
      onSelect={(key) => setSelectedIssueId(Number(key))}
      top={issues.length ? <><Cells label="已复核" done={reviewedCount} total={issues.length} /><p className="step-say">{running ? `本次进度 ${batchProgress.completed}/${batchProgress.total || issues.length}` : `已复核 ${reviewedCount} 个`}</p></> : undefined}
      foot={<>
        {allAnalysesGenerated && <button className="btn step-go" type="button" disabled={delivering} onClick={() => void confirmPublishAndAdvance()}>{delivering ? <RefreshCw className="animate-spin" /> : <Check />}确认并起草意见书<ArrowRight /></button>}
        {ready && !allAnalysesGenerated && !running && <button className="btn step-go" type="button" disabled={Boolean(busy) || !issues.length} onClick={() => void formAllDrafts()}>
          <Play />{batchState === "failed" ? "继续形成剩余草稿" : batchState === "complete" ? "重新形成待处理项" : "形成全部分析草稿"}
        </button>}
      </>}
    >
      {!ready && !allAnalysesGenerated && <div className="ban">需要先确认事实、争点并完成法律研究。</div>}
      {batchError && <div role="alert" className="ban bad"><span className="flex-1">{batchError}</span></div>}
      <div className="sr-only" role="status" aria-live="polite">{running ? `正在生成分析草稿，已完成 ${batchProgress.completed} 个` : ""}</div>
      {!selectedIssue ? <Nil title="先确认争点，再逐项分析" /> : <div className="turn" key={selectedIssue.id}>
        <StageHead
          kicker={<><EntityCode kind="issue" id={selectedIssue.id} />{currentOutput && <><span>分析草稿 V{currentOutput.version}</span><span>{currentOutput.execution_mode === "fallback" ? "备用模式" : "系统辅助形成"}</span></>}</>}
          title={selectedIssue.title}
          side={currentOutput && <StatusBadge status={currentOutput.review_status} />}
        />
        {currentOutput ? <>
          <StructuredAnalysis output={currentOutput} citations={citations} />
          <MemorySink key={currentOutput.id} workspace={workspace} issueUnit={issueUnit || null} output={currentOutput} busy={busy} request={request} />
          {relatedTraces.length > 0 && <details className="fold"><summary>修改记录 {relatedTraces.length} 条</summary><ModificationComparison traces={relatedTraces} /></details>}
        </> : <Nil title={running ? "正在形成这个争点的分析草稿" : "这个争点还没有分析草稿"} />}
        {currentOutput
          ? <ReviewActions key={currentOutput.id} output={currentOutput} busy={busy} request={request} index={at} total={issues.length} onTurn={(index) => setSelectedIssueId(issues[index].id)}
              onRerun={issueUnit && !running ? () => void request(`/cases/${caseId}/work-units/${issueUnit.id}/run`) : undefined} />
          : <StageFoot index={at} total={issues.length} onTurn={(index) => setSelectedIssueId(issues[index].id)} />}
      </div>}
    </StepBoard>
  );
}

function ReviewActions({ output, busy, request, index, total, onTurn, onRerun }: { output: AIOutput; busy: string; request: Request; index: number; total: number; onTurn: (index: number) => void; onRerun?: () => void }) {
  const [revision, setRevision] = useState(output.reviewed_content || output.content);
  const [reason, setReason] = useState("人工复核后确认。");
  const [showEdit, setShowEdit] = useState(false);
  const disabled = Boolean(busy);

  const submit = async (action: string, body: Record<string, unknown> = {}) => {
    const ok = await request(`/ai-outputs/${output.id}/review`, "POST", { action, ...body, reason });
    if (!ok) return;
    setShowEdit(false);
    if (action !== "驳回" && index < total - 1) onTurn(index + 1);
  };

  if (showEdit) return <>
    <div className="stage-form">
      <label className="field"><span>分析结论</span><textarea autoFocus className="min-h-48" value={revision} onChange={(event) => setRevision(event.target.value)} /></label>
      <label className="field"><span>修改原因</span><input value={reason} onChange={(event) => setReason(event.target.value)} /></label>
    </div>
    <StageFoot>
      <button className="button-primary" type="button" disabled={disabled || !revision.trim()} onClick={() => void submit("修改", { human_revision: revision })}><Save />保存修改</button>
      <button className="btn quiet" type="button" onClick={() => setShowEdit(false)}>取消</button>
    </StageFoot>
  </>;

  const reviewed = output.review_status === "已接受" || output.review_status === "已修改";
  return <StageFoot index={index} total={total} onTurn={onTurn}>
    {reviewed ? <button className="btn" type="button" disabled={disabled} onClick={() => void submit("驳回")}><X />驳回重新分析</button> : <>
      <button className="button-primary" type="button" disabled={disabled} onClick={() => void submit("接受", { human_revision: output.content })}><Check />接受</button>
      <button className="btn" type="button" disabled={disabled} onClick={() => setShowEdit(true)}><Pencil />修改后确认</button>
      <button className="btn quiet" type="button" disabled={disabled} onClick={() => void submit("驳回")}><X />驳回</button>
    </>}
    {onRerun && <button className="btn quiet" type="button" disabled={disabled} onClick={onRerun}><RefreshCw />重新形成此项</button>}
  </StageFoot>;
}

/** 法律记忆沉淀：把复核过的分析整理成可复用的经验。 */
function MemorySink({ workspace, issueUnit, output, busy, request }: { workspace: CaseWorkspace; issueUnit: WorkUnit | null; output: AIOutput; busy: string; request: Request }) {
  const flowUnit = issueUnit || workspace.work_units.find((u) => u.ai_output_id === output.id);
  const stored = workspace.memory_candidates?.find((item) => item.source_work_unit_id === flowUnit?.id);
  const [created, setCreated] = useState<MemoryItem | null>(null);
  const candidate = stored || created;
  const [generating, setGenerating] = useState(false);
  const [problem, setProblem] = useState("");
  const [memoryEdit, setMemoryEdit] = useState<MemoryItem | null>(null);

  if (!flowUnit || !["已接受", "已修改"].includes(output.review_status)) return null;

  async function generateCandidate() {
    if (!flowUnit) return;
    setGenerating(true); setProblem("");
    try {
      setCreated(await api<MemoryItem>(`/work-units/${flowUnit.id}/memory-candidate`, {
        method: "POST", headers: { "Content-Type": "application/json" },
      }));
    } catch (error) { setProblem(apiErrorMessage(error, "候选记录未能整理，请重试。")); }
    finally { setGenerating(false); }
  }

  async function decideCandidate(action: string, body: Record<string, unknown> = {}) {
    if (!candidate) return;
    const ok = await request(`/memory/${candidate.id}/decision`, "POST", {
      action, reason: "人工核验法律分析后的经验沉淀决策。",
      title: candidate.title, rule_summary: candidate.rule_summary,
      decision_pattern: candidate.decision_pattern, category: candidate.category,
      ...body,
    });
    if (ok) setMemoryEdit(null);
  }

  const disabled = Boolean(busy);
  return <details className="fold"><summary>保存到法律记忆</summary>
    <div className="stage-sec">
      {problem && <div role="alert" className="ban bad">{problem}</div>}
      {!candidate ? <div><button className="btn" type="button" disabled={disabled || generating} onClick={() => void generateCandidate()}><Sparkles />{generating ? "整理中" : "整理候选记录"}</button></div> : <>
        <p className="diff-head"><strong>{candidate.title}</strong><StatusBadge status={candidate.status} /></p>
        <p>{candidate.rule_summary}</p>
        {memoryEdit ? <div className="stage-form">
          <label className="field"><span>标题</span><input value={memoryEdit.title} onChange={(event) => setMemoryEdit({ ...memoryEdit, title: event.target.value })} /></label>
          <label className="field"><span>经验要点</span><textarea value={memoryEdit.rule_summary} onChange={(event) => setMemoryEdit({ ...memoryEdit, rule_summary: event.target.value })} /></label>
          <div className="acts"><button className="button-primary" type="button" disabled={disabled} onClick={() => void decideCandidate("修改后沉淀", { title: memoryEdit.title, rule_summary: memoryEdit.rule_summary, decision_pattern: memoryEdit.decision_pattern, category: memoryEdit.category })}><Save />保存修改</button><button className="btn quiet" type="button" onClick={() => setMemoryEdit(null)}>取消</button></div>
        </div> : candidate.status === "候选" && <div className="acts">
          <button className="button-primary" type="button" disabled={disabled} onClick={() => void decideCandidate("批准沉淀")}><Check />确认保存</button>
          <button className="btn" type="button" disabled={disabled} onClick={() => setMemoryEdit(candidate)}><Pencil />编辑</button>
          <button className="btn quiet" type="button" disabled={disabled} onClick={() => void decideCandidate("忽略")}>忽略</button>
        </div>}
      </>}
    </div>
  </details>;
}
