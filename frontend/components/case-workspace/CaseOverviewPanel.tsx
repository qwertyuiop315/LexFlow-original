"use client";

import { ChevronRight } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { getWorkflowStepConfig, type WorkflowStepCode } from "@/lib/workflow-config";
import { Facts, StageHead, StepBoard } from "./StepBoard";

export function CaseOverviewPanel({ workspace, onNext }: { workspace: CaseWorkspace; onNext: (step: WorkflowStepCode) => void }) {
  const item = workspace.case;
  const confirmed = workspace.facts.filter((fact) => fact.status === "已确认").length;
  const nextStep = getWorkflowStepConfig("materials");
  const known = Boolean(item.raw_facts || item.summary);
  const tallies: Array<[string, number]> = [["案件材料", workspace.documents.length], ["已确认事实", confirmed], ["争点", workspace.issues.length], ["决策记录", workspace.traces.length]];
  return <StepBoard tone={known ? "ok" : "miss"} unit={known ? "案件信息" : "缺少案件事实"}
    top={<dl className="case-tallies">{tallies.map(([label, value]) => <div key={label}><dd>{value}</dd><dt>{label}</dt></div>)}</dl>}
    foot={<button className="btn step-go" type="button" onClick={() => onNext(nextStep.code)}>进入{nextStep.title}<ChevronRight /></button>}>
    <StageHead title="案件概况" />
    <div className="stage-cols">
      <div className="stage-sec">
        <p className="stage-lead">{item.summary || item.raw_facts || "尚未补充案件摘要。"}</p>
        {item.raw_facts && item.summary && item.raw_facts !== item.summary && <details className="fold"><summary>查看原始案件事实</summary><p className="quote">{item.raw_facts}</p></details>}
      </div>
      <aside className="note"><Facts items={[["申请人", item.claimant], ["被申请人", item.employer], ["争议金额", item.claim_amount], ["承办人", item.handler], ["案件阶段", item.stage], ["下一步行动", item.next_action]]} /></aside>
    </div>
  </StepBoard>;
}
