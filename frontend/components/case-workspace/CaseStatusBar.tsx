"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, ChevronUp, Clock3 } from "lucide-react";
import { api, type CaseWorkspace } from "@/lib/api";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { WORKFLOW_STEPS, getDefaultWorkflowStep, getWorkflowStepConfig, isReviewedIssueStatus } from "@/lib/workflow-config";

interface StageInfo {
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

export function CaseStatusBar({ caseId, workspace, activeStep, onStepChange }: {
  caseId: number; workspace: CaseWorkspace; activeStep: WorkflowStepCode; onStepChange: (step: WorkflowStepCode) => void;
}) {
  const [stageInfo, setStageInfo] = useState<StageInfo | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    api<StageInfo>(`/cases/${caseId}/stage`).then(setStageInfo).catch(() => {});
  }, [caseId, workspace.case.material_version, workspace.case.fact_version, workspace.case.issue_version, workspace.case.analysis_version]);

  const progress = stageInfo?.progress_percent ?? 5;
  const blockers = stageInfo?.blockers || [];
  const nextSteps = stageInfo?.next_steps || [];
  const confirmedFacts = workspace.facts.filter((f) => f.status === "已确认").length;
  const confirmedIssues = workspace.issues.filter((i) => isReviewedIssueStatus(i.status)).length;
  const currentStep = getWorkflowStepConfig(activeStep);
  const recommendedStep = getDefaultWorkflowStep(workspace);
  const recommendedConfig = getWorkflowStepConfig(recommendedStep);
  const recommendedLabel = recommendedStep === activeStep ? `继续${currentStep.title}` : `前往${recommendedConfig.title}`;

  return (
    <div className="case-status-bar">
      <div className="case-status-compact">
        <button type="button" className="case-status-summary" aria-expanded={expanded} onClick={() => setExpanded((v) => !v)}>
          <span className="case-progress-number">{progress}%</span>
          <span className="case-status-progress"><span style={{ width: `${progress}%` }} /></span>
          <span className="case-status-copy">
            <strong>{currentStep.title}</strong>
            <small>事实{workspace.facts_adopted ? "已确认" : "未确认"}（{confirmedFacts} 项）· 争点{workspace.issues_adopted ? "已确认" : "未确认"}（{confirmedIssues} 项）· F{workspace.case.fact_version}/I{workspace.case.issue_version}</small>
          </span>
          {blockers.length > 0 ? (
            <span className="case-blocker-count"><AlertTriangle size={12} />{blockers.length} 项阻断</span>
          ) : (
            <span className="case-clear-state"><CheckCircle2 size={12} />状态正常</span>
          )}
          {expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </button>
        <button type="button" className="case-status-next" onClick={() => onStepChange(recommendedStep)}>
          <span><small>建议操作</small><strong>{nextSteps[0]?.label || recommendedLabel}</strong></span>
          <ArrowRight size={15} />
        </button>
      </div>

      {expanded && (
        <div className="case-status-detail">
          <div>
            <div className="case-stage-list">
              {(stageInfo?.progress_detail?.remaining_stages || []).slice(0, 4).map((s, i) => (
                <span key={s} className={i === 0 ? "current" : ""}>
                  {i === 0 ? <Clock3 size={9} /> : <CheckCircle2 size={9} />}{s}
                </span>
              ))}
            </div>
          </div>

          {blockers.length > 0 && (
            <div className="case-blocker-list" role="list" aria-label="阻断清单">
              {blockers.map((b) => {
                const { targetStep, fixAction } = resolveBlocker(b.code, stageInfo?.stage, recommendedStep);
                const downstream = downstreamStepTitles(targetStep);
                const targetTitle = getWorkflowStepConfig(targetStep).title;
                const isDanger = b.severity === "blocking";
                return (
                  <details key={b.code} className="case-blocker-item" role="listitem">
                    <summary className="case-blocker-summary">
                      <span className={`case-blocker-chip ${isDanger ? "is-blocking" : "is-warning"}`}>
                        <AlertTriangle size={10} />{SEVERITY_LABEL[b.severity] || b.severity}
                      </span>
                      <code className="case-blocker-code">{b.code}</code>
                      <span className="case-blocker-message">{b.message}</span>
                      <ChevronDown size={13} className="case-blocker-caret" aria-hidden />
                    </summary>
                    <div className="case-blocker-body">
                      <div className="case-blocker-field">
                        <span className="case-blocker-field-label">影响的下游步骤</span>
                        <span className="case-blocker-field-value">
                          {downstream.length > 0 ? downstream.join(" › ") : "无（该步骤为流程末端）"}
                        </span>
                      </div>
                      <div className="case-blocker-field">
                        <span className="case-blocker-field-label">修复动作</span>
                        <span className="case-blocker-field-value">{fixAction}</span>
                      </div>
                      <button
                        type="button"
                        className="case-blocker-goto"
                        onClick={() => onStepChange(targetStep)}
                      >
                        前往{targetTitle}<ArrowRight size={12} />
                      </button>
                    </div>
                  </details>
                );
              })}
            </div>
          )}

          {stageInfo && (
            <div className="case-status-insights">
              <div className="text-xs font-semibold text-slate-500">办理状态</div>
              <div className="grid gap-1.5">
                {stageInfo.progress_detail.completed_stages > 0 && (
                  <InsightRow icon={<CheckCircle2 size={11} />} color="text-[var(--mint)]" text={`已完成 ${stageInfo.progress_detail.completed_stages} 个阶段`} />
                )}
                {stageInfo.blockers.length > 0 && (
                  <InsightRow icon={<AlertTriangle size={11} />} color="text-[var(--warning)]" text={`${stageInfo.blockers.length} 项待处理：${stageInfo.blockers[0].message}`} />
                )}
                {stageInfo.next_steps.length > 0 && (
                  <InsightRow icon={<ArrowRight size={11} />} color="text-[var(--ai-600)]" text={`建议下一步：${stageInfo.next_steps[0].label}`} />
                )}
                {workspace.facts_adopted && workspace.issues_adopted && (
                  <InsightRow icon={<CheckCircle2 size={11} />} color="text-[var(--mint)]" text="事实和争点版本已确认，可以进入分析阶段" />
                )}
                {workspace.case.fact_version > 0 && workspace.case.issue_version === 0 && (
                  <InsightRow icon={<AlertTriangle size={11} />} color="text-[var(--warning)]" text="事实已确认，请继续确认争议焦点" />
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function InsightRow({ icon, color, text }: { icon: React.ReactNode; color: string; text: string }) {
  return (
    <div className="flex items-start gap-2 text-xs">
      <span className={`mt-0.5 shrink-0 ${color}`}>{icon}</span>
      <span className="text-slate-600">{text}</span>
    </div>
  );
}
