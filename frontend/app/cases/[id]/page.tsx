"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { CaseWorkspaceView } from "@/components/case-workspace/CaseWorkspaceView";
import { api, apiErrorMessage, type CaseWorkspace } from "@/lib/api";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { getDefaultWorkflowStep, type WorkflowStepCode } from "@/lib/workflow-config";

const workflowStepCodes = new Set<WorkflowStepCode>([
  "case_input",
  "materials",
  "fact_review",
  "issue_review",
  "legal_research",
  "case_retrieval",
  "legal_analysis",
  "report",
]);

function loadErrorMessage(error: unknown) {
  if (!(error instanceof Error)) return "案件加载失败，请重试。";
  if (error.message === "Failed to fetch" || error.message.toLowerCase().includes("networkerror")) return "暂时无法连接后端服务。请等待 Render 服务唤醒后重新加载。";
  return apiErrorMessage(error, "案件加载失败，请重试。");
}

export default function CaseDetailPage() {
  const params = useParams<{ id: string }>();
  const caseId = Number(params.id);
  const [workspace, setWorkspace] = useState<CaseWorkspace | null>(null);
  const [activeStep, setActiveStep] = useState<WorkflowStepCode>("case_input");
  const [defaultStepApplied, setDefaultStepApplied] = useState(false);
  const [error, setError] = useState("");
  const [supplementalLoaded, setSupplementalLoaded] = useState(false);
  const supplementalLoadInFlight = useRef(false);

  async function loadSupplemental() {
    if (supplementalLoadInFlight.current) return;
    supplementalLoadInFlight.current = true;
    try {
      const [retrieval, comparison] = await Promise.allSettled([
        api<CaseWorkspace["case_retrieval"]>(`/cases/${caseId}/case-retrieval`),
        api<CaseWorkspace["case_comparison"]>(`/cases/${caseId}/case-comparison`),
      ]);
      setWorkspace((current) => {
        if (!current || current.case.id !== caseId) return current;
        return {
          ...current,
          case_retrieval: retrieval.status === "fulfilled" ? retrieval.value : current.case_retrieval,
          case_comparison: comparison.status === "fulfilled" ? comparison.value : current.case_comparison,
        };
      });
    } finally {
      supplementalLoadInFlight.current = false;
      setSupplementalLoaded(true);
    }
  }

  async function load(options: { silent?: boolean } = {}): Promise<boolean> {
    try {
      // api() already applies the bounded GET retry policy. A second loop here
      // previously multiplied one slow workspace refresh into as many as nine
      // requests on a sleeping Render instance.
      const base = await api<CaseWorkspace>(`/cases/${caseId}/workspace`);
      setWorkspace((current) => ({
        ...base,
        case_retrieval: current?.case.id === caseId ? current.case_retrieval : base.case_retrieval,
        case_comparison: current?.case.id === caseId ? current.case_comparison : base.case_comparison,
      }));
      if (!defaultStepApplied) {
        const requested = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("step") : null;
        const requestedStep = requested && workflowStepCodes.has(requested as WorkflowStepCode)
          ? requested as WorkflowStepCode
          : null;
        const availableRequestedStep = requestedStep
          && (base.case.workflow_mode === "ai_case" || !["legal_research", "case_retrieval"].includes(requestedStep))
          ? requestedStep
          : null;
        setActiveStep(availableRequestedStep || getDefaultWorkflowStep(base));
        setDefaultStepApplied(true);
      }
      setError("");
      // 底部轨道一直显示类案这一步的状态，所以首次打开也要读一次
      if ((base.case.workflow_mode === "ai_case" && !supplementalLoaded) || ["case_retrieval", "legal_analysis", "report"].includes(activeStep)) void loadSupplemental();
      return true;
    } catch (loadError) {
      if (!options.silent) setError(loadErrorMessage(loadError));
    }
    return false;
  }

  useEffect(() => {
    setSupplementalLoaded(false);
    void load();
  }, [caseId]);
  useEffect(() => {
    if (["case_retrieval", "legal_analysis", "report"].includes(activeStep)) void loadSupplemental();
  }, [activeStep, caseId]);

  function changeStep(step: WorkflowStepCode) {
    setActiveStep(step);
    const url = new URL(window.location.href);
    url.searchParams.set("step", step);
    // 传 null，让 Next 一起记住新地址；带上原 state 它会当成自己的跳转，之后又改回旧步骤
    window.history.replaceState(null, "", `${url.pathname}${url.search}`);
  }

  if (!workspace) return error ? <ErrorState message={error} onRetry={() => void load()} /> : <LoadingState label="正在打开案件" />;

  return <CaseWorkspaceView caseId={caseId} workspace={workspace} activeStep={activeStep} supplementalLoaded={supplementalLoaded} onStepChange={changeStep} onReload={load} />;
}
