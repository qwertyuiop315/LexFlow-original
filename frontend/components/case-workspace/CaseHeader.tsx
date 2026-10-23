"use client";

import Link from "next/link";
import { ArrowLeft, BriefcaseBusiness, Maximize2, Minimize2, RefreshCw } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { getWorkflowStepConfig, type WorkflowStepCode } from "@/lib/workflow-config";
import { EntityCode } from "@/components/ui/ReasoningUI";

export function CaseHeader({
  workspace,
  activeStep,
  busy,
  onRefreshFacts,
  onOpenCaseInfo,
  focusMode,
  onToggleFocus,
}: {
  workspace: CaseWorkspace;
  activeStep: WorkflowStepCode;
  busy: boolean;
  onRefreshFacts?: () => void;
  onOpenCaseInfo: () => void;
  focusMode: boolean;
  onToggleFocus: () => void;
}) {
  const item = workspace.case;
  const currentStep = getWorkflowStepConfig(activeStep);

  return (
    <header className={`case-workspace-header ${focusMode ? "case-workspace-header-focus" : ""}`}>
      <div className="case-header-primary">
        <Link href="/cases" className="case-header-back" title="返回案件工作区" aria-label="返回案件工作区">
          <ArrowLeft size={15} />
        </Link>
        <div className="case-header-copy">
          <div className="case-header-kicker">
            <EntityCode kind="case" id={item.id} />
            <span className="text-xs text-slate-500">{item.case_no || `案件 ${item.id}`}</span>
            <span>{item.case_type || "案件分析"}</span>
          </div>
          <h1>{item.title}</h1>
          <div className="case-header-state">
            <span><span className="case-live-dot" />当前步骤 · {currentStep.title}</span>
            <span>F{item.fact_version} / I{item.issue_version} / A{item.analysis_version} / R{item.report_version}</span>
          </div>
        </div>
      </div>
      <div className="case-header-tools">
        <button className="case-tool-button" type="button" onClick={onToggleFocus} title={focusMode ? "退出专注模式" : "进入专注模式"}>
          {focusMode ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          <span className="hidden sm:inline">{focusMode ? "退出专注" : "专注模式"}</span>
        </button>
          {onRefreshFacts && (
            <button className="case-tool-button" type="button" disabled={busy} onClick={onRefreshFacts}>
              <RefreshCw size={16} /><span>重新整理事实</span>
            </button>
          )}
          <button className="case-tool-button" type="button" onClick={onOpenCaseInfo}>
            <BriefcaseBusiness size={16} /><span>案件信息</span>
          </button>
      </div>
    </header>
  );
}
