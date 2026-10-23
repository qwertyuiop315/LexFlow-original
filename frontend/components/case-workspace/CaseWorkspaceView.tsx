"use client";

import { type ChangeEvent, useEffect, useRef, useState } from "react";
import { AlertTriangle, X } from "lucide-react";
import { api, apiErrorMessage, downloadApiFile, idempotentMutation, isNetworkError, type CaseWorkspace, type DocumentItem } from "@/lib/api";
import { getNextWorkflowStep, getWorkflowStepConfig, getWorkflowStepState, type WorkflowStepCode } from "@/lib/workflow-config";
import { uploadValidationError } from "@/lib/upload-policy";
import {
  CaseInfoDrawer, ContextRail, ReasoningRail, ReasoningWorkbenchLayout,
} from "@/components/reasoning-workbench";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { CaseStatusBar } from "./CaseStatusBar";
import { WorkspaceAssistant } from "./WorkspaceAssistant";
import { CaseHeader } from "./CaseHeader";
import { CaseOverviewPanel } from "./CaseOverviewPanel";
import { MaterialsPanel } from "./MaterialsPanel";
import { FactReviewPanel } from "./FactReviewPanel";
import { IssueReviewPanel } from "./IssueReviewPanel";
import { LegalResearchReviewPanel } from "./LegalResearchReviewPanel";
import { CaseRetrievalReviewPanel } from "./CaseRetrievalReviewPanel";
import { IssueWorkbench } from "./IssueWorkbench";
import { ReportPanel } from "./ReportPanel";
import { ControlledReasoningPanel } from "./ControlledReasoningPanel";
import { VersionHistoryPanel } from "./VersionHistoryPanel";
import { useTransientNotice, WorkspaceFeedback } from "./shared";

function requestErrorMessage(error: unknown) {
  if (!(error instanceof Error)) return "操作未完成，请重试。";
  if (isNetworkError(error)) return "连接在处理过程中中断，系统将重新读取案件状态。";
  return apiErrorMessage(error, "操作未完成，请重试。");
}

const staleReasonLabels: Record<string, string> = {
  material_version_changed: "材料正式版本已变化",
  fact_version_changed: "事实正式版本已变化",
  issue_version_changed: "争点正式版本已变化",
};

export function CaseWorkspaceView({ caseId, workspace, activeStep, supplementalLoaded, onStepChange, onReload }: {
  caseId: number; workspace: CaseWorkspace; activeStep: WorkflowStepCode; supplementalLoaded: boolean; onStepChange: (step: WorkflowStepCode) => void; onReload: (options?: { silent?: boolean }) => Promise<boolean>;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useTransientNotice();
  const [caseInfoOpen, setCaseInfoOpen] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const requestLock = useRef(false);
  const reloadRef = useRef(onReload);
  const [transition, setTransition] = useState<{ target: WorkflowStepCode; reasons: string[] } | null>(null);
  const confirmAction = useConfirmation();

  useEffect(() => { reloadRef.current = onReload; }, [onReload]);

  // A mutation can commit before the full workspace projection is available.
  // Render's cold-start latency must not turn a committed review into a
  // failed action or block the next workflow stage.
  function syncWorkspaceInBackground() {
    void onReload({ silent: true }).then((refreshed) => {
      if (refreshed) {
        setError("");
        setNotice("案件状态已同步。");
      }
    }).catch(() => undefined);
  }

  useEffect(() => {
    window.dispatchEvent(new CustomEvent("lexflow:focus-mode", { detail: { active: focusMode } }));
    return () => { window.dispatchEvent(new CustomEvent("lexflow:focus-mode", { detail: { active: false } })); };
  }, [focusMode]);

  useEffect(() => {
    if (!busy) return;
    function preventAccidentalExit(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", preventAccidentalExit);
    return () => window.removeEventListener("beforeunload", preventAccidentalExit);
  }, [busy]);

  useEffect(() => {
    if (!transition) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setTransition(null);
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [transition]);

  const runningUnitIds = workspace.work_units
    .filter((unit) => unit.status === "运行中")
    .map((unit) => unit.id)
    .join(":");

  useEffect(() => {
    if (!runningUnitIds) return;
    const timer = window.setInterval(() => {
      void reloadRef.current().then((ok) => {
        if (ok) {
          setError("");
        }
      });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [runningUnitIds]);

  async function request(path: string, method = "POST", body?: unknown): Promise<boolean> {
    if (requestLock.current) return false;
    requestLock.current = true; setBusy(path); setError(""); setNotice("");
    try {
      const operationIdValue = method === "POST" && body && typeof body === "object" && "operation_id" in body
        ? String((body as { operation_id?: unknown }).operation_id || "")
        : "";
      if (operationIdValue) {
        await idempotentMutation(path, operationIdValue, body as Record<string, unknown>);
      } else {
        await api(path, body === undefined ? { method } : { method, body: JSON.stringify(body) });
      }
      // The response is the commit acknowledgement. Refreshing the complete
      // workspace is deliberately decoupled because it may be slow during a
      // Render cold start. Callers may safely advance using this acknowledgement.
      setNotice("操作已提交，正在同步案件状态。");
      syncWorkspaceInBackground();
      return true;
    } catch (reqErr) {
      // Some fail-closed operations persist an auditable failed work-unit
      // state before returning an error response. Refresh so the page can show
      // the precise failed stage and its retry guidance immediately. A network
      // interruption makes the commit outcome uncertain: never advance to a
      // downstream stage until the formal version is visible in workspace.
      syncWorkspaceInBackground();
      const outcomeMayBeCommitted = method === "POST"
        && body
        && typeof body === "object"
        && "operation_id" in body
        && isNetworkError(reqErr);
      if (outcomeMayBeCommitted) {
        setError("");
        setNotice("提交结果正在核对，请留在当前步骤；状态同步后可继续。");
        return false;
      }
      setError(requestErrorMessage(reqErr));
      return false;
    }
    finally { requestLock.current = false; setBusy(""); }
  }

  async function reloadWorkspace() { setBusy("reload"); const ok = await onReload(); setError(ok ? "" : "数据读取失败"); if (ok) setNotice(""); setBusy(""); }
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]; if (!file) return;
    const validationError = uploadValidationError([file]);
    if (validationError) { setError(validationError); event.target.value = ""; return; }
    setBusy("upload"); setError("");
    try { const form = new FormData(); form.append("file", file); await api(`/cases/${caseId}/documents/upload`, { method: "POST", body: form }); await onReload(); setNotice("材料已上传。"); }
    catch (e) { setError(requestErrorMessage(e)); }
    finally { setBusy(""); event.target.value = ""; }
  }
  async function download(item: DocumentItem) {
    setBusy(`download:${item.id}`);
    setError("");
    try {
      const response = await api<{ url: string }>(`/documents/${item.id}/download-url`);
      await downloadApiFile(response.url, item.original_filename || item.filename);
    } catch (requestError) {
      setError(requestErrorMessage(requestError));
    } finally {
      setBusy("");
    }
  }
  async function remove(item: DocumentItem) {
    const confirmed = await confirmAction({
      title: "删除案件材料？",
      description: `“${item.original_filename || item.filename}”将从当前案件移除，依赖该材料的脱敏、事实与下游产物可能需要重新生成。`,
      confirmLabel: "删除材料",
      tone: "destructive",
    });
    if (!confirmed) return;
    await request(`/cases/${caseId}/documents/${item.id}`, "DELETE");
  }

  const nextStep = getNextWorkflowStep(activeStep, workspace.case.workflow_mode);

  function transitionReasons(target: WorkflowStepCode) {
    const reasons: string[] = [];
    const state = getWorkflowStepState(workspace, target);
    if (state === "failed") reasons.push("该阶段最近一次处理失败，需要重新运行或检查服务状态。");
    if (target === "fact_review" && workspace.workflow_state?.blockers.some((item) => item.code === "REDACTION_REQUIRED")) {
      reasons.push("材料仍有脱敏事项未确认，直接继续可能不会向外部模型发送材料。");
    }
    if (target === "issue_review" && !workspace.facts_adopted) reasons.push("事实版本尚未确认。");
    if (target === "legal_research" && !workspace.issues_adopted) reasons.push("争点版本尚未确认。");
    if (target === "case_retrieval" && !workspace.legal_research?.current_published_run) reasons.push("法律依据尚未形成正式研究版本。");
    if (target === "legal_analysis" && workspace.case.workflow_mode === "ai_case") {
      if (!workspace.legal_research?.current_published_run) reasons.push("法律依据尚未形成正式研究版本。");
      if (!workspace.case_retrieval?.current_published_run) reasons.push("类案参考尚未形成正式研究版本。");
    }
    if (target === "report" && workspace.case.analysis_version <= 0) reasons.push("分析意见尚未完成审核并发布正式版本。");
    return reasons;
  }

  function goToStep(target: WorkflowStepCode, guarded = true) {
    if (!guarded) { onStepChange(target); return; }
    const reasons = transitionReasons(target);
    if (reasons.length) { setTransition({ target, reasons }); return; }
    onStepChange(target);
  }

  const historyRefreshKey = `${workspace.case.material_version}:${workspace.case.fact_version}:${workspace.case.issue_version}:${workspace.case.analysis_version}:${workspace.case.report_version}`;

  return (
    <>
      <ReasoningWorkbenchLayout
        header={<CaseHeader workspace={workspace} activeStep={activeStep} busy={Boolean(busy)} focusMode={focusMode} onToggleFocus={() => setFocusMode((v) => !v)} onOpenCaseInfo={() => setCaseInfoOpen(true)} onRefreshFacts={undefined} />}
        reasoningRail={({ collapsed, onToggle }) => <ReasoningRail workspace={workspace} activeStep={activeStep} onChange={(step) => goToStep(step)} collapsed={collapsed} onToggle={onToggle} />}
        contextRail={({ collapsed, onToggle }) => <ContextRail workspace={workspace} activeStep={activeStep} collapsed={collapsed} onToggle={onToggle} />}
        compactRails={false}
        focusMode={focusMode}
      >
        <WorkspaceFeedback loading={Boolean(busy) && busy !== "reload"} error={error} notice={notice} onRetry={() => void reloadWorkspace()} />

        {/* Layer 1: Default Work Layer — case status bar + main step content */}
        <CaseStatusBar caseId={caseId} workspace={workspace} activeStep={activeStep} onStepChange={(step) => goToStep(step)} />

        {workspace.workflow_state?.stale_outputs?.length ? (
          <details className="rounded-md border border-[var(--warning-border)] bg-[var(--warning-bg)] px-3 py-2 text-xs text-[var(--warning)]">
            <summary className="cursor-pointer font-medium">{workspace.workflow_state.stale_outputs.length} 项产物需更新</summary>
          </details>
        ) : null}

        {/* Main step content */}
        {activeStep === "case_input" && <CaseOverviewPanel workspace={workspace} onNext={(step) => goToStep(step)} />}
        {activeStep === "materials" && <MaterialsPanel caseId={caseId} rawFacts={workspace.case.raw_facts} documents={workspace.documents} facts={workspace.facts} busy={busy} onUpload={upload} onDownload={(item) => void download(item)} onDelete={(item) => void remove(item)} onWorkspaceReload={onReload} onContinue={() => goToStep("fact_review")} />}
        {activeStep === "fact_review" && <FactReviewPanel caseId={caseId} workspace={workspace} busy={busy} request={request} onAdvance={() => goToStep(nextStep || "issue_review", false)} />}
        {activeStep === "issue_review" && <IssueReviewPanel caseId={caseId} workspace={workspace} busy={busy} request={request} onAdvance={() => goToStep(nextStep || "legal_research", false)} />}
        {activeStep === "legal_research" && workspace.case.workflow_mode === "ai_case" && <LegalResearchReviewPanel caseId={caseId} workspace={workspace} onWorkspaceReload={onReload} onReturnToIssues={() => goToStep("issue_review", false)} onAdvance={() => goToStep(nextStep || "case_retrieval", false)} />}
        {activeStep === "case_retrieval" && workspace.case.workflow_mode === "ai_case" && <CaseRetrievalReviewPanel caseId={caseId} workspace={workspace} autoPrepareAllowed={supplementalLoaded} onWorkspaceReload={onReload} onAdvance={() => goToStep(nextStep || "legal_analysis", false)} />}
        {activeStep === "legal_analysis" && <IssueWorkbench caseId={caseId} workspace={workspace} busy={busy} request={request} onWorkspaceReload={onReload} onAdvance={() => goToStep("report", false)} />}
        {activeStep === "report" && <><ReportPanel caseId={caseId} workspace={workspace} busy={busy} request={request} onBackToAnalysis={() => goToStep("legal_analysis", false)} /><ControlledReasoningPanel caseId={caseId} workspace={workspace} onWorkspaceReload={onReload} /><VersionHistoryPanel caseId={caseId} refreshKey={historyRefreshKey} /></>}

        {/* Workspace assistant — evidence/timeline/risk/AI trail/versions */}
        <WorkspaceAssistant caseId={caseId} workspace={workspace} />
      </ReasoningWorkbenchLayout>

      {transition && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4" role="dialog" aria-modal="true" aria-labelledby="transition-title">
          <div className="w-full max-w-lg rounded-lg border border-line bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between gap-4">
              <div><h2 id="transition-title" className="text-lg font-semibold text-ink">当前步骤还有待处理项</h2></div>
              <button type="button" className="button-ghost h-8 w-8 p-0" aria-label="关闭提示" onClick={() => setTransition(null)}><X size={16} /></button>
            </div>
            <div className="mt-4 space-y-2 rounded-md bg-[var(--warning-bg)] p-3 text-sm text-[var(--warning)]">{transition.reasons.map((reason) => <div className="flex items-start gap-2" key={reason}><AlertTriangle size={14} className="mt-1 shrink-0" /><span>{reason}</span></div>)}</div>
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <button type="button" className="button-secondary" onClick={() => setTransition(null)}>返回修改</button>
              <button type="button" className="button-primary" onClick={() => { const target = transition.target; setTransition(null); onStepChange(target); }}>先查看{getWorkflowStepConfig(transition.target).title}</button>
            </div>
          </div>
        </div>
      )}

      <CaseInfoDrawer open={caseInfoOpen} caseItem={workspace.case} onClose={() => setCaseInfoOpen(false)} onUpdated={async () => { await onReload(); }} onDeleted={() => { window.location.href = "/cases"; }} />
    </>
  );
}
