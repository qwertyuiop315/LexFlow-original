"use client";

import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { api, type CaseWorkspace } from "@/lib/api";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { WORKFLOW_STEPS, getDefaultWorkflowStep, getWorkflowStepConfig, isReviewedIssueStatus } from "@/lib/workflow-config";
import { Count } from "@/components/ui/Display";

export interface StageInfo {
  case_id: number; stage: string; stage_label: string; progress_percent: number;
  progress_detail: { current_stage: string; completed_stages: number; total_stages: number; remaining_stages: string[] };
  blockers: Array<{ code: string; message: string; severity: string }>;
  next_steps: Array<{ action: string; label: string }>;
}

// Display-only enrichment for the real backend blocker codes. Source of truth:
// backend/app/services/workflow/constants.py (BlockerCode + BLOCKER_ACTION_LABELS).
// The /cases/{id}/stage contract only forwards {code, message, severity}, so we
// mirror the fix action here and derive downstream steps from the workflow order.
// Only real emitted codes are mapped; unknown codes use a safe generic fallback.
const BLOCKER_FIX: Record<string, { targetStep: WorkflowStepCode; fixAction: string }> = {
  CASE_INPUT_MISSING: { targetStep: "case_input", fixAction: "补充案件事实" },
  MATERIALS_MISSING: { targetStep: "materials", fixAction: "上传或录入案件材料" },
  REDACTION_REQUIRED: { targetStep: "materials", fixAction: "复核并确认全部材料的脱敏版本" },
  FACTS_MISSING: { targetStep: "fact_review", fixAction: "运行事实提取" },
  FACTS_PENDING_REVIEW: { targetStep: "fact_review", fixAction: "复核案件事实" },
  FACTS_STALE: { targetStep: "fact_review", fixAction: "基于当前材料重新提取事实" },
  ISSUES_MISSING: { targetStep: "issue_review", fixAction: "运行争点识别" },
  ISSUES_PENDING_REVIEW: { targetStep: "issue_review", fixAction: "复核案件争点" },
  ISSUES_STALE: { targetStep: "issue_review", fixAction: "基于当前事实重新识别争点" },
  LEGAL_RESEARCH_REQUIRED: { targetStep: "legal_research", fixAction: "生成、复核并发布法律研究版本" },
  LEGAL_RESEARCH_STALE: { targetStep: "legal_research", fixAction: "基于当前事实和争点重新完成法律研究" },
  ANALYSIS_MISSING: { targetStep: "legal_analysis", fixAction: "运行法律分析" },
  ANALYSIS_INCOMPLETE: { targetStep: "legal_analysis", fixAction: "完成并复核法律分析" },
  ANALYSIS_READY_TO_PUBLISH: { targetStep: "legal_analysis", fixAction: "确认并发布分析意见" },
  ANALYSIS_STALE: { targetStep: "legal_analysis", fixAction: "基于当前输入重新运行法律分析" },
  REPORT_MISSING: { targetStep: "report", fixAction: "生成法律分析报告" },
  REPORT_PENDING_REVIEW: { targetStep: "report", fixAction: "复核法律意见书草稿" },
  REPORT_READY_TO_PUBLISH: { targetStep: "report", fixAction: "发布法律意见书" },
  REPORT_STALE: { targetStep: "report", fixAction: "基于当前分析重新生成报告" },
};

const SEVERITY_LABEL: Record<string, string> = { blocking: "阻断", warning: "警告", info: "提示" };

// Steps that sit after `targetStep` in the visible workflow order — i.e. the
// downstream work this blocker holds up. Never returns undefined/blank.
function downstreamStepTitles(targetStep: WorkflowStepCode): string[] {
  const idx = WORKFLOW_STEPS.findIndex((s) => s.code === targetStep);
  if (idx < 0) return [];
  return WORKFLOW_STEPS.slice(idx + 1).map((s) => s.title);
}

// Map a blocker code to its fix action + navigation target, falling back to the
// current stage (or the recommended step) for any code we do not know — so the
// checklist never renders a blank action.
function resolveBlocker(
  code: string,
  stage: string | undefined,
  recommendedStep: WorkflowStepCode,
): { targetStep: WorkflowStepCode; fixAction: string } {
  const known = BLOCKER_FIX[code];
  if (known) return known;
  const stageStep = WORKFLOW_STEPS.find((s) => s.code === stage)?.code;
  return { targetStep: stageStep ?? recommendedStep, fixAction: "前往对应步骤完成待确认项" };
}

/** 读取案件所处阶段、阻断项和建议的下一步；正式版本变化时重新读取。 */
export function useStageInfo(caseId: number, workspace: CaseWorkspace) {
  const [stageInfo, setStageInfo] = useState<StageInfo | null>(null);
  useEffect(() => {
    api<StageInfo>(`/cases/${caseId}/stage`).then(setStageInfo).catch(() => {});
  }, [caseId, workspace.case.material_version, workspace.case.fact_version, workspace.case.issue_version, workspace.case.analysis_version, workspace.case.report_version]);
  return stageInfo;
}

const staleReasonLabels: Record<string, string> = {
  material_version_changed: "材料正式版本已变化",
  fact_version_changed: "事实正式版本已变化",
  issue_version_changed: "争点正式版本已变化",
};

/** 页头里「待处理」展开后的内容：办到哪一步、卡在哪里、去哪里处理。 */
export function CaseStatusBar({ workspace, stage, activeStep, onStepChange }: {
  workspace: CaseWorkspace; stage: StageInfo | null; activeStep: WorkflowStepCode; onStepChange: (step: WorkflowStepCode) => void;
}) {
  const blockers = stage?.blockers || [];
  const remaining = stage?.progress_detail.remaining_stages || [];
  const stale = workspace.workflow_state?.stale_outputs || [];
  const confirmedFacts = workspace.facts.filter((f) => f.status === "已确认").length;
  const confirmedIssues = workspace.issues.filter((i) => isReviewedIssueStatus(i.status)).length;
  const recommendedStep = getDefaultWorkflowStep(workspace);

  return <section className="case-detail" aria-label="办理状态">
    <div className="case-detail-sum">
      <p className="big"><b><Count value={stage?.progress_percent} /></b><span>%</span></p>
      <p>{stage ? `已完成 ${stage.progress_detail.completed_stages}/${stage.progress_detail.total_stages} 个阶段` : "正在读取办理状态"}</p>
      <p>事实{workspace.facts_adopted ? "已确认" : "未确认"}（{confirmedFacts} 项），争点{workspace.issues_adopted ? "已确认" : "未确认"}（{confirmedIssues} 项）</p>
      {remaining.length > 0 && <p>还剩：{remaining.join("、")}</p>}
    </div>
    <div className="case-blockers">
      {blockers.length > 0 ? <ul aria-label="阻断清单">
        {blockers.map((blocker) => {
          const { targetStep, fixAction } = resolveBlocker(blocker.code, stage?.stage, recommendedStep);
          const downstream = downstreamStepTitles(targetStep);
          return <li key={blocker.code}>
            <span className={`chip ${blocker.severity === "blocking" ? "miss" : "near"}`} title={blocker.code}>{SEVERITY_LABEL[blocker.severity] || blocker.severity}</span>
            <div><strong>{fixAction}</strong><p>{blocker.message}</p>
              <small>{downstream.length > 0 ? `影响后面的 ${downstream.join("、")}` : "不影响其他步骤"}</small></div>
            <button type="button" className="btn sm" disabled={targetStep === activeStep} onClick={() => onStepChange(targetStep)}>前往{getWorkflowStepConfig(targetStep).title}<ArrowRight /></button>
          </li>;
        })}
      </ul> : <p className="case-blockers-none">当前没有阻断项。</p>}
      {stale.length > 0 && <details className="fold"><summary>{stale.length} 项产物需更新</summary>
        <ul className="case-stale">{stale.map((item) => <li key={`${item.entity_type}:${item.entity_id}`}><strong>{item.title}</strong><span>{staleReasonLabels[item.stale_reason || ""] || "上游内容已变化"}</span></li>)}</ul>
      </details>}
    </div>
  </section>;
}
