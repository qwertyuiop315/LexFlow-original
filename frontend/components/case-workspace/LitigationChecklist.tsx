"use client";

import { useMemo } from "react";
import { Check, CheckCircle2, Clock3, FileText, Gavel, ListChecks } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { isReviewedIssueStatus } from "@/lib/workflow-config";

interface ChecklistItem { id: string; category: string; label: string; done: boolean; detail: string; }

function generateChecklist(workspace: CaseWorkspace): ChecklistItem[] {
  const items: ChecklistItem[] = [
    { id: "facts", category: "事实确认", label: "核心事实已确认", done: workspace.facts_adopted, detail: workspace.facts_adopted ? `${workspace.facts.filter((f) => f.status === "已确认").length} 条已确认` : "需审核事实草稿" },
    { id: "issues", category: "争点确认", label: "争议焦点已明确", done: workspace.issues_adopted, detail: workspace.issues_adopted ? `${workspace.issues.filter((i) => isReviewedIssueStatus(i.status)).length} 个争点已确认` : "需审核争点草稿" },
    { id: "redaction", category: "材料脱敏", label: "材料脱敏已完成", done: workspace.documents.length > 0, detail: workspace.documents.length > 0 ? `${workspace.documents.length} 份材料已处理` : "需检测并确认脱敏" },
    { id: "legal_basis", category: "法律依据", label: "核心法律依据已收集", done: workspace.legal_research?.current_published_run?.status === "published", detail: workspace.legal_research?.current_published_run ? "法律研究版本已发布" : "需检索并采用法律来源" },
    { id: "analysis", category: "分析意见", label: "逐争点分析已完成", done: workspace.case.analysis_version > 0, detail: workspace.case.analysis_version > 0 ? `分析 V${workspace.case.analysis_version} 已发布` : "需形成并复核分析意见" },
    { id: "report", category: "法律意见", label: "法律意见书已形成", done: workspace.case.report_version > 0, detail: workspace.case.report_version > 0 ? `意见书 V${workspace.case.report_version} 已发布` : "需形成并发布法律意见书" },
  ];

  if (workspace.case.case_type?.includes("劳动")) {
    items.push({ id: "labor_evidence", category: "劳动争议", label: "工资流水/考勤/解除通知已收集", done: workspace.evidences?.length >= 3, detail: workspace.evidences?.length >= 3 ? "基本证据已收集" : "建议补充：工资流水、考勤记录、解除通知" });
  }
  if (workspace.case.case_type?.includes("合同")) {
    items.push({ id: "contract_evidence", category: "合同纠纷", label: "合同原件/履约记录/变更记录已收集", done: workspace.evidences?.length >= 3, detail: workspace.evidences?.length >= 3 ? "基本证据已收集" : "建议补充：合同原件、付款凭证、履约沟通记录" });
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
  const percent = Math.round((doneCount / items.length) * 100);

  return (
    <section className="rounded-lg border border-line bg-white">
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <div className="flex items-center gap-2">
          <ListChecks size={16} className="text-[var(--court)]" />
          <h2 className="text-sm font-semibold text-ink">诉讼准备清单</h2>
        </div>
        <span className="text-xs text-slate-400">{doneCount}/{items.length} 项 · {percent}%</span>
      </div>
      <div className="px-5 py-4 max-h-[400px] overflow-y-auto">
        {/* Category groups */}
        {Array.from(new Set(items.map((i) => i.category))).map((cat) => {
          const catItems = items.filter((i) => i.category === cat);
          const catDone = catItems.filter((i) => i.done).length;
          return (
            <div key={cat} className="mb-4 last:mb-0">
              <div className="mb-2 flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-500">{cat}</span>
                <span className="text-slate-400">{catDone}/{catItems.length}</span>
              </div>
              {catItems.map((item) => (
                <div key={item.id} className={`flex items-start gap-3 rounded-md p-2.5 ${item.done ? "bg-[var(--mint-subtle)]" : "bg-[var(--surface-subtle)]"}`}>
                  {item.done ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-[var(--mint)]" /> : <Clock3 size={16} className="mt-0.5 shrink-0 text-slate-400" />}
                  <div className="min-w-0">
                    <p className={`text-sm ${item.done ? "text-slate-600" : "text-ink"}`}>{item.label}</p>
                    <p className="mt-0.5 text-xs text-slate-400">{item.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </section>
  );
}
