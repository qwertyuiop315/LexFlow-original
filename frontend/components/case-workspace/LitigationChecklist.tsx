"use client";

import { useMemo } from "react";
import type { CaseWorkspace } from "@/lib/api";
import { Pip } from "@/components/ui/Display";
import { isReviewedIssueStatus } from "@/lib/workflow-config";

interface ChecklistItem { id: string; category: string; label: string; done: boolean; detail: string; }

function generateChecklist(workspace: CaseWorkspace): ChecklistItem[] {
  const items: ChecklistItem[] = [
    { id: "facts", category: "事实确认", label: "核心事实已确认", done: workspace.facts_adopted, detail: workspace.facts_adopted ? `${workspace.facts.filter((f) => f.status === "已确认").length} 条已确认` : "需审核事实草稿" },
    { id: "issues", category: "争点确认", label: "争议焦点已明确", done: workspace.issues_adopted, detail: workspace.issues_adopted ? `${workspace.issues.filter((i) => isReviewedIssueStatus(i.status)).length} 个争点已确认` : "需审核争点草稿" },
    { id: "redaction", category: "材料脱敏", label: "材料已登记", done: workspace.documents.length > 0, detail: workspace.documents.length > 0 ? `${workspace.documents.length} 份材料，请逐项确认脱敏状态` : "需检测并确认脱敏" },
    { id: "legal_basis", category: "法律依据", label: "核心法律依据已收集", done: workspace.legal_research?.current_published_run?.status === "published", detail: workspace.legal_research?.current_published_run ? "法律研究版本已发布" : "需检索并采用法律来源" },
    { id: "analysis", category: "分析意见", label: "逐争点分析已完成", done: workspace.case.analysis_version > 0, detail: workspace.case.analysis_version > 0 ? `分析 V${workspace.case.analysis_version} 已发布` : "需形成并复核分析意见" },
    { id: "report", category: "法律意见", label: "法律意见书已形成", done: workspace.case.report_version > 0, detail: workspace.case.report_version > 0 ? `意见书 V${workspace.case.report_version} 已发布` : "需形成并发布法律意见书" },
  ];

  function checkNames(id:string,category:string,terms:string[]) {
    const missing=terms.filter(term=>!workspace.evidences?.some(e=>e.name.includes(term)));
    items.push({id,category,label:"清单中有相关名称的材料",done:!missing.length,
      detail:missing.length?"未在名称中找到 "+missing.join("、"):"仅按名称提示，请复核原件及其证明范围"});
  }
  if (workspace.case.case_type?.includes("劳动")) {
    checkNames("labor_evidence","劳动争议",["工资","考勤","解除"]);
  }
  if (workspace.case.case_type?.includes("合同")) {
    checkNames("contract_evidence","合同纠纷",["合同","履约","变更"]);
  }

  items.push(
    { id: "amount", category: "仲裁/诉讼", label: "请求金额已计算", done: Boolean(workspace.case.claim_amount), detail: workspace.case.claim_amount ? `主张金额：${workspace.case.claim_amount}` : "需填写请求金额" },
    { id: "claims", category: "仲裁/诉讼", label: "诉讼请求已明确", done: Boolean(workspace.case.claims), detail: workspace.case.claims ? "已填写" : "需在案件信息中填写诉讼请求" },
  );

  return items;
}

export function LitigationChecklist({ workspace }: { workspace: CaseWorkspace }) {
  const items = useMemo(() => generateChecklist(workspace), [workspace]);
  const doneCount = items.filter((i) => i.done).length;
  return <>
    <div><p className="big"><b>{doneCount}</b><span>/{items.length} 项已备齐</span></p><span className="mixbar" aria-hidden="true">{items.map((item) => <i key={item.id} className={item.done ? "ok" : ""} />)}</span></div>
    <div className="dossier-grid">{Array.from(new Set(items.map((item) => item.category))).map((category) => {
      const group = items.filter((item) => item.category === category);
      return <section key={category} className="dossier-tile"><header><strong>{category}</strong><small>{group.filter((item) => item.done).length}/{group.length}</small></header>
        {group.map((item) => <div key={item.id}><p><Pip tone={item.done ? "ok" : "near"} label={item.done ? "已完成" : "未完成"} /> {item.label}</p><small>{item.detail}</small></div>)}
      </section>;
    })}</div>
  </>;
}
