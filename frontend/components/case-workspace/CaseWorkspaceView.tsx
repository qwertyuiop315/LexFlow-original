"use client";

import { type ChangeEvent, type CSSProperties, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { api, apiErrorMessage, downloadApiFile, idempotentMutation, isNetworkError, type CaseWorkspace, type DocumentItem } from "@/lib/api";
import { WORKFLOW_STEPS, getNextWorkflowStep, getWorkflowStepConfig, getWorkflowStepState, type WorkflowStepCode } from "@/lib/workflow-config";
import { uploadValidationError } from "@/lib/upload-policy";
import { CaseInfoDrawer, ContextRail } from "@/components/reasoning-workbench";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Pip } from "@/components/ui/Display";
import { Rail } from "@/components/shell/Rail";
import { CaseStatusBar, useStageInfo } from "./CaseStatusBar";
import { WorkspaceAssistant } from "./WorkspaceAssistant";
import DossierPanel from "./DossierPanel";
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
import { useTransientNotice, visualStateMeta, WorkspaceFeedback } from "./shared";
import "./workspace.css";

const CONTEXT_KEY = "lexflow:context-rail-collapsed";

function requestErrorMessage(error: unknown) {
  if (!(error instanceof Error)) return "操作未完成，请重试。";
  if (isNetworkError(error)) return "连接在处理过程中中断，系统将重新读取案件状态。";
  return apiErrorMessage(error, "操作未完成，请重试。");
}

export function CaseWorkspaceView({ caseId, workspace, activeStep, supplementalLoaded, onStepChange, onReload }: {
  caseId: number; workspace: CaseWorkspace; activeStep: WorkflowStepCode; supplementalLoaded: boolean; onStepChange: (step: WorkflowStepCode) => void; onReload: (options?: { silent?: boolean }) => Promise<boolean>;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useTransientNotice(5000);
  const [caseInfoOpen, setCaseInfoOpen] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const stage = useStageInfo(caseId, workspace);
  const requestLock = useRef(false);
  const reloadRef = useRef(onReload);
  // 面板等接口返回后才翻页，那时手里的 workspace 已经是旧的，判断一律读最新的
  const latest = useRef(workspace);
  latest.current = workspace;
  const [transition, setTransition] = useState<{ target: WorkflowStepCode; reasons: string[] } | null>(null);
  const confirmAction = useConfirmation();

  useEffect(() => { reloadRef.current = onReload; }, [onReload]);

  // 换步骤后从头看起
  const firstStep = useRef(true);
  useEffect(() => {
    if (firstStep.current) { firstStep.current = false; return; }
    window.scrollTo({ top: 0 });
  }, [activeStep]);

  // 宽屏记住「案件依据」是否展开；窄屏它是盖在页面上的抽屉，不自动弹出。
  useEffect(() => {
    if (window.innerWidth >= 1280 && window.localStorage.getItem(CONTEXT_KEY) === "false") setContextOpen(true);
  }, []);

  function toggleContext() {
    const next = !contextOpen;
    setContextOpen(next);
    if (window.innerWidth >= 1280) window.localStorage.setItem(CONTEXT_KEY, String(!next));
  }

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
    const workspace = latest.current;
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

  const steps = WORKFLOW_STEPS.filter((step) => workspace.case.workflow_mode === "ai_case" || !["legal_research", "case_retrieval"].includes(step.code));
  const at = steps.findIndex((step) => step.code === activeStep);
  const previous = steps[at - 1];
  const following = steps[at + 1];
  const progress = stage?.progress_percent;

  return (
    <>
      <div className="case-room" data-context={contextOpen}>
        <CaseHeader workspace={workspace} activeStep={activeStep} steps={steps} stage={stage} detailOpen={detailOpen} onToggleDetail={() => setDetailOpen((value) => !value)}
          contextOpen={contextOpen} onToggleContext={toggleContext} focusMode={focusMode} onToggleFocus={() => setFocusMode((value) => !value)}
          onOpenCaseInfo={() => setCaseInfoOpen(true)} onStepChange={(step) => goToStep(step)} />
        {detailOpen && <CaseStatusBar workspace={workspace} stage={stage} activeStep={activeStep} onStepChange={(step) => goToStep(step)} />}
        <WorkspaceFeedback loading={Boolean(busy) && busy !== "reload"} error={error} notice={notice} onRetry={() => void reloadWorkspace()} />

        <DossierPanel key={caseId} caseId={caseId} refreshKey={`${historyRefreshKey}:${workspace.facts.map(f => f.updated_at).join(",")}:${workspace.documents.map(d => d.updated_at).join(",")}`} />
        <div className="case-room-body">
          <div className="case-room-step" key={activeStep}>
            {activeStep === "case_input" && <CaseOverviewPanel workspace={workspace} onNext={(step) => goToStep(step)} />}
            {activeStep === "materials" && <MaterialsPanel caseId={caseId} rawFacts={workspace.case.raw_facts} documents={workspace.documents} facts={workspace.facts} busy={busy} onUpload={upload} onDownload={(item) => void download(item)} onDelete={(item) => void remove(item)} onWorkspaceReload={onReload} onContinue={() => window.setTimeout(() => goToStep("fact_review"))} />}
            {activeStep === "fact_review" && <FactReviewPanel key={`${caseId}:${workspace.case.material_version}`} caseId={caseId} workspace={workspace} busy={busy} request={request} onReload={onReload} onAdvance={() => goToStep(nextStep || "issue_review", false)} />}
            {activeStep === "issue_review" && <IssueReviewPanel caseId={caseId} workspace={workspace} busy={busy} request={request} onAdvance={() => goToStep(nextStep || "legal_research", false)} />}
            {activeStep === "legal_research" && workspace.case.workflow_mode === "ai_case" && <LegalResearchReviewPanel caseId={caseId} workspace={workspace} onWorkspaceReload={onReload} onReturnToIssues={() => goToStep("issue_review", false)} onAdvance={() => goToStep(nextStep || "case_retrieval", false)} />}
            {activeStep === "case_retrieval" && workspace.case.workflow_mode === "ai_case" && <CaseRetrievalReviewPanel caseId={caseId} workspace={workspace} autoPrepareAllowed={supplementalLoaded} onWorkspaceReload={onReload} onAdvance={() => goToStep(nextStep || "legal_analysis", false)} />}
            {activeStep === "legal_analysis" && <IssueWorkbench caseId={caseId} workspace={workspace} busy={busy} request={request} onWorkspaceReload={onReload} onAdvance={() => goToStep("report", false)} />}
            {activeStep === "report" && <><ReportPanel caseId={caseId} workspace={workspace} busy={busy} request={request} onBackToAnalysis={() => goToStep("legal_analysis", false)} /><div className="case-extra"><ControlledReasoningPanel caseId={caseId} workspace={workspace} onWorkspaceReload={onReload} /><VersionHistoryPanel caseId={caseId} refreshKey={historyRefreshKey} /></div></>}
          </div>
          {contextOpen && <ContextRail workspace={workspace} activeStep={activeStep} onClose={toggleContext} />}
        </div>

        <WorkspaceAssistant caseId={caseId} workspace={workspace} />
      </div>

      <Rail label="案件办理流程"
        lead={<span className="case-ring" role="img" aria-label={progress === undefined ? "正在读取办理进度" : `办理进度 ${progress}%`} style={{ "--p": progress ?? 0 } as CSSProperties}><b>{progress ?? "—"}</b></span>}
        items={steps.map((step) => {
          const meta = visualStateMeta[getWorkflowStepState(workspace, step.code)];
          return { key: step.code, label: step.title, title: `${step.title}：${meta.label}`, tone: meta.tone, current: step.code === activeStep, onSelect: () => goToStep(step.code) };
        })}
        prev={previous ? { label: `上一步：${previous.title}`, onSelect: () => goToStep(previous.code) } : null}
        next={following ? { label: following.title, ariaLabel: `下一步：${following.title}`, onSelect: () => goToStep(following.code) } : null} />

      {transition && (
        <div className="confirmation-layer" role="dialog" aria-modal="true" aria-labelledby="transition-title">
          <button type="button" className="confirmation-backdrop" aria-label="关闭提示" tabIndex={-1} onClick={() => setTransition(null)} />
          <div className="confirmation-dialog">
            <button type="button" className="x" aria-label="关闭提示" onClick={() => setTransition(null)}><X /></button>
            <div className="confirmation-copy"><h2 id="transition-title"><Pip tone="near" />当前步骤还有待处理项</h2></div>
            <ul className="case-reasons">{transition.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
            <div className="confirmation-actions">
              <button type="button" className="button-secondary" onClick={() => setTransition(null)}>返回修改</button>
              <button type="button" className="button-primary" autoFocus onClick={() => { const target = transition.target; setTransition(null); onStepChange(target); }}>先查看{getWorkflowStepConfig(transition.target).title}</button>
            </div>
          </div>
        </div>
      )}

      <CaseInfoDrawer open={caseInfoOpen} caseItem={workspace.case} onClose={() => setCaseInfoOpen(false)} onUpdated={async () => { await onReload(); }} onDeleted={() => { window.location.href = "/cases"; }} />
    </>
  );
}
