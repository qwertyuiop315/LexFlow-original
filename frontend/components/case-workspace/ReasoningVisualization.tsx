"use client";

import { useState } from "react";
import {
  Check, Clock3, Eye, EyeOff, FileSearch, Gavel,
  Scale, ShieldCheck, Sparkles, UserCheck,
} from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";

type ReasoningStep = {
  id: string;
  icon: React.ReactNode;
  title: string;
  description: string;
  finished: boolean;
  active: boolean;
  meta: string;
  detail: string;
};

function buildReasoningSteps(workspace: CaseWorkspace): ReasoningStep[] {
  const factOutput = workspace.ai_outputs.find((o) => o.output_type === "fact_extraction");
  const issueOutput = workspace.ai_outputs.find((o) => o.output_type === "issue_identification");
  const analysisOutputs = workspace.ai_outputs.filter((o) => o.output_type === "legal_analysis");
  const reportOutput = workspace.ai_outputs.find((o) => o.output_type === "legal_report" && o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version);
  const reportPublished = workspace.workflow_state?.report_status === "REPORT_PUBLISHED" || (reportOutput?.report_version ?? 0) > 0;

  return [
    { id: "input", icon: <FileSearch size={16} />, title: "案件材料输入", description: "输入案情或上传文件", finished: Boolean(workspace.documents.length || workspace.case.raw_facts), active: true, meta: `${workspace.documents.length} 份材料`, detail: workspace.case.raw_facts ? `已输入案件事实` : "等待输入" },
    { id: "redaction", icon: <ShieldCheck size={16} />, title: "敏感信息处理", description: "识别并替换敏感信息", finished: workspace.documents.length > 0, active: workspace.documents.length > 0, meta: "系统检测", detail: "检测姓名、证件号、联系方式等" },
    { id: "fact_extraction", icon: <FileSearch size={16} />, title: "事实整理", description: "从材料形成结构化事实", finished: workspace.facts.length > 0, active: workspace.facts.length > 0 || Boolean(factOutput), meta: workspace.facts.length ? `${workspace.facts.length} 条事实` : "待处理", detail: factOutput ? `草稿 V${factOutput.version}${factOutput.execution_mode === "fallback" ? " · 备用模式" : ""}` : "等待形成事实草稿" },
    { id: "fact_review", icon: <UserCheck size={16} />, title: "事实审核", description: "核验事实草稿", finished: workspace.facts_adopted, active: workspace.facts.length > 0, meta: workspace.facts_adopted ? `已采用 V${workspace.case.fact_version}` : `${workspace.facts.filter((f) => f.status === "待确认").length} 条待确认`, detail: workspace.facts_adopted ? "已发布事实版本" : "请核验事实及其材料来源" },
    { id: "issue_extraction", icon: <Gavel size={16} />, title: "争点梳理", description: "基于事实形成争点草稿", finished: workspace.issues.length > 0, active: workspace.facts_adopted || workspace.issues.length > 0, meta: workspace.issues.length ? `${workspace.issues.length} 个争点` : "待处理", detail: issueOutput ? `草稿 V${issueOutput.version}${issueOutput.execution_mode === "fallback" ? " · 备用模式" : ""}` : "等待形成争点草稿" },
    { id: "issue_review", icon: <UserCheck size={16} />, title: "争点审核", description: "核验争点草稿", finished: workspace.issues_adopted, active: workspace.issues.length > 0, meta: workspace.issues_adopted ? `已采用 V${workspace.case.issue_version}` : "待确认", detail: workspace.issues_adopted ? "已发布争点版本" : "请确认争议焦点" },
    { id: "analysis", icon: <Scale size={16} />, title: "分析意见", description: "逐争点形成法律分析草稿", finished: analysisOutputs.some((o) => ["已接受", "已修改"].includes(o.review_status)), active: workspace.issues_adopted || analysisOutputs.length > 0, meta: analysisOutputs.length ? `${analysisOutputs.filter((o) => ["已接受", "已修改"].includes(o.review_status)).length}/${analysisOutputs.length} 项通过` : "待处理", detail: "逐争点形成结构化分析意见" },
    { id: "report", icon: <Sparkles size={16} />, title: "意见书形成", description: "汇总形成法律意见书", finished: reportPublished, active: analysisOutputs.some((o) => ["已接受", "已修改"].includes(o.review_status)), meta: reportPublished ? "已发布" : reportOutput ? "待审核" : "待形成", detail: reportPublished ? "法律意见书已正式发布" : reportOutput ? "法律意见书草稿已形成，待律师审核" : "分析意见通过后可形成" },
    { id: "deliver", icon: <Check size={16} />, title: "最终交付", description: "律师确认后输出", finished: reportPublished, active: Boolean(reportOutput), meta: reportPublished ? "已完成" : "待确认", detail: "律师最终确认后发布" },
  ];
}


// Map from workflow state to the Skill capabilities that were (or should be) invoked.
// This is read-only audit metadata; it does not claim facts the system didn't use.
function buildUsedSkills(workspace: CaseWorkspace): Array<{ name: string; version: string; model: string; prompt: string; purpose: string }> {
  const used: Array<{ name: string; version: string; model: string; prompt: string; purpose: string }> = [];
  const modelRecord = "见执行日志";
  if (workspace.facts?.length || workspace.ai_outputs?.some((o) => o.output_type === "fact_extraction")) {
    used.push({ name: "Fact Analysis", version: "v1", model: modelRecord, prompt: "fact-extraction.v1", purpose: "事实整理" });
  }
  if (workspace.issues?.length || workspace.ai_outputs?.some((o) => o.output_type === "issue_identification")) {
    used.push({ name: "Issue Identification", version: "v1", model: modelRecord, prompt: "issue-identification.v1", purpose: "争点梳理" });
  }
  if (workspace.ai_outputs?.some((o) => o.output_type === "legal_analysis")) {
    used.push({ name: "Claim Decision Skill", version: "v1", model: modelRecord, prompt: "claim-decision.v1", purpose: "请求权分析" });
  }
  if (workspace.evidences?.length || workspace.ai_outputs?.some((o) => o.output_type === "evidence")) {
    used.push({ name: "Evidence Analysis Skill", version: "v1", model: modelRecord, prompt: "evidence-matrix.v1", purpose: "证据梳理" });
  }
  if (workspace.case_comparison?.current_output) {
    used.push({ name: "Case Comparison Skill", version: "v1", model: modelRecord, prompt: "case-comparison.v1", purpose: "类案比较" });
  }
  return used;
}
export function ReasoningVisualization({ workspace }: { workspace: CaseWorkspace }) {
  const steps = buildReasoningSteps(workspace);
  const finishedCount = steps.filter((s) => s.finished).length;
  const [expanded, setExpanded] = useState(finishedCount > 1);
  const currentIndex = steps.findIndex((s) => !s.finished);
  const activeIndex = currentIndex === -1 ? steps.length - 1 : currentIndex;

  return (
    <section className="rounded-lg border border-[var(--court-border)] bg-white shadow-sm">
      <button type="button" className="flex w-full items-center justify-between px-5 py-4 text-left" onClick={() => setExpanded((v) => !v)}>
        <div className="flex items-center gap-2">
          <Sparkles size={18} className="text-[var(--ai-600)]" />
          <h2 className="text-sm font-semibold text-ink">案件分析过程</h2>
          <span className="text-xs text-slate-500">{finishedCount}/{steps.length} 步完成</span>
        </div>
        <span className="text-xs text-slate-400">{expanded ? <EyeOff size={16} /> : <Eye size={16} />}</span>
      </button>
      {expanded && (
        <div className="border-t border-line px-5 py-4">
          <div className="relative">
            {steps.map((step, index) => (
              <div key={step.id} className="flex gap-3 pb-4 last:pb-0">
                <div className="flex flex-col items-center">
                  <div className={`flex h-8 w-8 items-center justify-center rounded-full border-2 ${step.finished ? "border-[var(--mint)] bg-[var(--mint-subtle)] text-[var(--mint)]" : index === activeIndex ? "border-[var(--ai-600)] bg-[var(--ai-100)] text-[var(--ai-600)]" : "border-slate-200 bg-slate-50 text-slate-400"}`}>
                    {step.finished ? <Check size={14} /> : step.icon}
                  </div>
                  {index < steps.length - 1 && <div className={`mt-1 w-0.5 flex-1 ${step.finished ? "bg-[var(--mint)]" : "bg-slate-200"}`} />}
                </div>
                <div className="min-w-0 flex-1 pt-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-ink">{step.title}</h3>
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">{step.detail}</p>
                  <div className="mt-1 flex flex-wrap items-center gap-2">
                    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] ${step.finished ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : index === activeIndex && step.active ? "bg-[var(--ai-100)] text-[var(--ai-600)]" : "bg-slate-100 text-slate-400"}`}>
                      {step.finished ? <Check size={11} /> : index === activeIndex ? <Clock3 size={11} /> : null}
                      {step.meta}
                    </span>
                    {index === activeIndex && !step.finished && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--ai-100)] px-2 py-0.5 text-[11px] text-[var(--ai-600)]"><Sparkles size={11} />当前步骤</span>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
          {/* Technical audit data is intentionally kept inside the expanded audit view. */}
          <div className="mt-4 rounded-md border border-[var(--ai-border)] bg-[var(--ai-50)] p-3">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-[var(--ai-600)]">
              <Sparkles size={12} /> 技术审计信息
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[420px] text-left text-[11px]">
                <thead className="text-slate-400">
                  <tr>
                    <th className="pr-3 py-1 font-medium">Skill</th>
                    <th className="pr-3 py-1 font-medium">用途</th>
                    <th className="pr-3 py-1 font-medium">模型</th>
                    <th className="pr-3 py-1 font-medium">Prompt</th>
                    <th className="py-1 font-medium">结果</th>
                  </tr>
                </thead>
                <tbody>
                  {buildUsedSkills(workspace).map((skill) => (
                    <tr key={skill.name} className="border-t border-[var(--ai-border)]">
                      <td className="pr-3 py-1.5 text-ink">{skill.name} <span className="text-slate-400">{skill.version}</span></td>
                      <td className="pr-3 py-1.5 text-slate-500">{skill.purpose}</td>
                      <td className="pr-3 py-1.5 text-slate-500">{skill.model}</td>
                      <td className="pr-3 py-1.5 text-slate-500">{skill.prompt}</td>
                      <td className="py-1.5"><span className="inline-flex items-center gap-1 text-[var(--mint)]"><Check size={10} />已记录</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {buildUsedSkills(workspace).length === 0 && (
              <p className="mt-1 text-[11px] text-slate-400">暂无执行记录</p>
            )}

          </div>

          <div className="mt-4 flex flex-wrap gap-4 border-t border-line pt-3 text-xs text-slate-500">
            <span className="flex items-center gap-1"><Sparkles size={12} className="text-[var(--ai-600)]" /> 系统辅助</span>
            <span className="flex items-center gap-1"><UserCheck size={12} className="text-[var(--court)]" /> 律师审核</span>
            <span className="flex items-center gap-1"><Check size={12} className="text-[var(--mint)]" /> 已完成</span>
          </div>
        </div>
      )}
    </section>
  );
}
