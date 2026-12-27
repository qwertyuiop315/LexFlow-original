"use client";

import type { CaseWorkspace } from "@/lib/api";
import { Pip } from "@/components/ui/Display";

type ReasoningStep = {
  id: string;
  title: string;
  finished: boolean;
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
    { id: "input", title: "案件材料输入", finished: Boolean(workspace.documents.length || workspace.case.raw_facts), meta: `${workspace.documents.length} 份材料`, detail: workspace.case.raw_facts ? `已输入案件事实` : "等待输入" },
    { id: "redaction", title: "敏感信息处理", finished: workspace.documents.length > 0, meta: "系统检测", detail: "检测姓名、证件号、联系方式等" },
    { id: "fact_extraction", title: "事实整理", finished: workspace.facts.length > 0, meta: workspace.facts.length ? `${workspace.facts.length} 条事实` : "待处理", detail: factOutput ? `草稿 V${factOutput.version}${factOutput.execution_mode === "fallback" ? " · 备用模式" : ""}` : "等待形成事实草稿" },
    { id: "fact_review", title: "事实审核", finished: workspace.facts_adopted, meta: workspace.facts_adopted ? `已采用 V${workspace.case.fact_version}` : `${workspace.facts.filter((f) => f.status === "待确认").length} 条待确认`, detail: workspace.facts_adopted ? "已发布事实版本" : "请核验事实及其材料来源" },
    { id: "issue_extraction", title: "争点梳理", finished: workspace.issues.length > 0, meta: workspace.issues.length ? `${workspace.issues.length} 个争点` : "待处理", detail: issueOutput ? `草稿 V${issueOutput.version}${issueOutput.execution_mode === "fallback" ? " · 备用模式" : ""}` : "等待形成争点草稿" },
    { id: "issue_review", title: "争点审核", finished: workspace.issues_adopted, meta: workspace.issues_adopted ? `已采用 V${workspace.case.issue_version}` : "待确认", detail: workspace.issues_adopted ? "已发布争点版本" : "请确认争议焦点" },
    { id: "analysis", title: "分析意见", finished: analysisOutputs.some((o) => ["已接受", "已修改"].includes(o.review_status)), meta: analysisOutputs.length ? `${analysisOutputs.filter((o) => ["已接受", "已修改"].includes(o.review_status)).length}/${analysisOutputs.length} 项通过` : "待处理", detail: "逐争点形成结构化分析意见" },
    { id: "report", title: "意见书形成", finished: reportPublished, meta: reportPublished ? "已发布" : reportOutput ? "待审核" : "待形成", detail: reportPublished ? "法律意见书已正式发布" : reportOutput ? "法律意见书草稿已形成，待律师审核" : "分析意见通过后可形成" },
    { id: "deliver", title: "最终交付", finished: reportPublished, meta: reportPublished ? "已完成" : "待确认", detail: "律师最终确认后发布" },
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
  const finishedCount = steps.filter((step) => step.finished).length;
  const activeIndex = steps.findIndex((step) => !step.finished);
  const skills = buildUsedSkills(workspace);

  return <>
    <p className="big"><b>{finishedCount}</b><span>/{steps.length} 步完成</span></p>
    <ol className="line">{steps.map((step, index) => <li key={step.id}>
      <Pip tone={step.finished ? "ok" : index === activeIndex ? "near" : "none"} label={step.finished ? "已完成" : index === activeIndex ? "当前步骤" : "未开始"} />
      <h4>{step.title} <span className={`chip ${step.finished ? "ok" : index === activeIndex ? "near" : ""}`}>{step.meta}</span></h4>
      <p>{step.detail}</p>
    </li>)}</ol>
    <details className="fold"><summary>技术审计信息</summary>
      {skills.length ? <div className="overflow-x-auto"><table className="skill-table"><thead><tr><th>Skill</th><th>用途</th><th>模型</th><th>Prompt</th></tr></thead>
        <tbody>{skills.map((skill) => <tr key={skill.name}><td>{skill.name} {skill.version}</td><td>{skill.purpose}</td><td>{skill.model}</td><td>{skill.prompt}</td></tr>)}</tbody></table></div> : <p>暂无执行记录。</p>}
    </details>
  </>;
}
