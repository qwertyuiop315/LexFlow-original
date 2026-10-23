"use client";

import {
  BookOpenCheck,
  FileInput,
  FileSearch,
  Files,
  Gavel,
  PanelLeftClose,
  PanelLeftOpen,
  ScanText,
  Scale,
  ScrollText,
  SearchCheck,
} from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import {
  WORKFLOW_STEPS,
  getWorkflowStepState,
  type WorkflowIcon,
  type WorkflowStepCode,
} from "@/lib/workflow-config";
import { visualStateMeta } from "@/components/case-workspace/shared";

export const reasoningIcons: Record<WorkflowIcon, typeof FileInput> = {
  input: FileInput,
  materials: Files,
  facts: FileSearch,
  issues: Gavel,
  analysis: Scale,
  report: ScrollText,
  redaction: ScanText,
  research: BookOpenCheck,
  cases: SearchCheck,
};

export function ReasoningRail({
  workspace,
  activeStep,
  onChange,
  collapsed = false,
  onToggle,
}: {
  workspace: CaseWorkspace;
  activeStep: WorkflowStepCode;
  onChange: (step: WorkflowStepCode) => void;
  collapsed?: boolean;
  onToggle?: () => void;
}) {
  const visibleSteps = WORKFLOW_STEPS.filter(
    (step) => workspace.case.workflow_mode === "ai_case" || !["legal_research", "case_retrieval"].includes(step.code),
  );

  return (
    <nav aria-label="案件办理流程" className={`workflow-rail ${collapsed ? "workflow-rail-collapsed" : ""}`}>
      <div className="workflow-rail-header">
        {!collapsed && <div><h2>办理流程</h2></div>}
        {onToggle && (
          <button
            type="button"
            className="workflow-rail-toggle"
            aria-label={collapsed ? "展开流程栏" : "收起流程栏"}
            title={collapsed ? "展开流程栏" : "收起流程栏"}
            onClick={onToggle}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        )}
      </div>

      <div className="workflow-step-list">
        {visibleSteps.map((step, index) => {
          const Icon = reasoningIcons[step.icon];
          const state = getWorkflowStepState(workspace, step.code);
          const meta = visualStateMeta[state];
          const active = step.code === activeStep;
          return (
            <button
              key={step.code}
              type="button"
              aria-current={active ? "step" : undefined}
              aria-label={collapsed ? `${step.title}：${meta.label}` : undefined}
              title={collapsed ? `${step.title} · ${meta.label}` : undefined}
              onClick={() => onChange(step.code)}
              className={`workflow-step ${active ? "workflow-step-active" : ""}`}
              data-state={state}
            >
              <span className="workflow-step-index">{String(index + 1).padStart(2, "0")}</span>
              <span className="workflow-step-icon"><Icon size={15} strokeWidth={1.8} /></span>
              {!collapsed && (
                <span className="workflow-step-copy">
                  <strong>{step.title}</strong>
                  <small>{meta.label}</small>
                </span>
              )}
              <span className="workflow-step-state" aria-hidden="true" />
            </button>
          );
        })}
      </div>

      {!collapsed && (
        <div className="workflow-rail-footer">
          <span>{visibleSteps.filter((step) => getWorkflowStepState(workspace, step.code) === "human_confirmed").length}</span>
          <p>已完成步骤<br /></p>
        </div>
      )}
    </nav>
  );
}
