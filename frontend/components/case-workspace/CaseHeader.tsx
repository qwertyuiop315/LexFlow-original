"use client";

import Link from "next/link";
import { ArrowLeft, ArrowRight, BookOpenCheck, BriefcaseBusiness, ChevronDown, Maximize2, Minimize2 } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { getDefaultWorkflowStep, getWorkflowStepConfig, type WorkflowStepCode } from "@/lib/workflow-config";
import { Pip, Title } from "@/components/ui/Display";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import type { StageInfo } from "./CaseStatusBar";

export function CaseHeader({ workspace, activeStep, steps, stage, detailOpen, onToggleDetail, contextOpen, onToggleContext, focusMode, onToggleFocus, onOpenCaseInfo, onStepChange }: {
  workspace: CaseWorkspace;
  activeStep: WorkflowStepCode;
  steps: Array<{ code: WorkflowStepCode; title: string }>;
  stage: StageInfo | null;
  detailOpen: boolean;
  onToggleDetail: () => void;
  contextOpen: boolean;
  onToggleContext: () => void;
  focusMode: boolean;
  onToggleFocus: () => void;
  onOpenCaseInfo: () => void;
  onStepChange: (step: WorkflowStepCode) => void;
}) {
  const item = workspace.case;
  const recommendedStep = getDefaultWorkflowStep(workspace);
  const recommendedLabel = recommendedStep === activeStep
    ? `继续${getWorkflowStepConfig(activeStep).title}`
    : `前往${getWorkflowStepConfig(recommendedStep).title}`;
  const blockers = stage?.blockers.length || 0;
  const versions: Array<[string, number]> = [["材料", item.material_version], ["事实", item.fact_version], ["争点", item.issue_version], ["分析", item.analysis_version], ["意见书", item.report_version]];

  return <header className="case-head">
    <Link href="/cases" className="icon-button case-head-back" title="返回案件列表" aria-label="返回案件列表"><ArrowLeft /></Link>
    <div className="case-head-copy">
      <Title>{item.title}</Title>
      <div className="case-head-meta">
        <EntityCode kind="case" id={item.id} />
        {item.case_no && <span>{item.case_no}</span>}
        <span>{item.case_type || "案件分析"}</span>
        <ul aria-label="正式版本">{versions.map(([label, value]) => <li key={label} data-on={value > 0}><Pip tone={value > 0 ? "ok" : "none"} />{label}{value > 0 ? ` V${value}` : <span className="sr-only">未发布</span>}</li>)}</ul>
        <button type="button" className={`chip ${blockers ? "miss" : "ok"}`} aria-expanded={detailOpen} onClick={onToggleDetail}>
          {blockers ? `${blockers} 项待处理` : "没有阻断"}<ChevronDown />
        </button>
      </div>
    </div>
    <div className="acts case-head-acts">
      <button type="button" className="case-advice" onClick={() => onStepChange(recommendedStep)}>
        <span><small>建议操作</small><strong>{stage?.next_steps[0]?.label || recommendedLabel}</strong></span><ArrowRight />
      </button>
      <button type="button" className="icon-button" aria-pressed={contextOpen} aria-label="案件依据" title="案件依据" onClick={onToggleContext}><BookOpenCheck /></button>
      <button type="button" className="icon-button" aria-label="案件信息" title="案件信息" onClick={onOpenCaseInfo}><BriefcaseBusiness /></button>
      <button type="button" className="icon-button" aria-pressed={focusMode} aria-label={focusMode ? "退出专注模式" : "进入专注模式"} title={focusMode ? "退出专注模式" : "进入专注模式"} onClick={onToggleFocus}>{focusMode ? <Minimize2 /> : <Maximize2 />}</button>
    </div>
    {focusMode && <Seg small label="办理步骤" className="case-head-steps" value={activeStep} onChange={onStepChange} options={steps.map((step) => ({ value: step.code, label: step.title }))} />}
  </header>;
}
