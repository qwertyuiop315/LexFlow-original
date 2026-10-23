"use client";

import { useState } from "react";
import {
  ChevronDown, ChevronUp, ClipboardList, FileSearch, Gavel,
  History, ListChecks, ShieldCheck, UserCheck, X,
} from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { EvidenceManager } from "./EvidenceManager";
import { CaseTimeline } from "./CaseTimeline";
import { RiskDashboard } from "./RiskDashboard";
import { LitigationChecklist } from "./LitigationChecklist";
import { ReasoningVisualization } from "./ReasoningVisualization";
import { ModificationComparison } from "./ModificationComparison";

type AssistantTab =
  | { kind: "review"; view: "evidence" | "timeline" | "risk" | "checklist" }
  | { kind: "audit"; view: "reasoning" | "modifications" | "versions" };

type ReviewView = "evidence" | "timeline" | "risk" | "checklist";
type AuditView = "reasoning" | "modifications" | "versions";

const REVIEW_TABS: Array<{ id: ReviewView; label: string; icon: React.ReactNode }> = [
  { id: "evidence", label: "证据链", icon: <ClipboardList size={13} /> },
  { id: "timeline", label: "时间线", icon: <FileSearch size={13} /> },
  { id: "risk", label: "风险", icon: <Gavel size={13} /> },
  { id: "checklist", label: "清单", icon: <ListChecks size={13} /> },
];

const AUDIT_TABS: Array<{ id: AuditView; label: string; icon: React.ReactNode }> = [
  { id: "reasoning", label: "分析过程", icon: <History size={13} /> },
  { id: "modifications", label: "修改记录", icon: <UserCheck size={13} /> },
  { id: "versions", label: "版本", icon: <History size={13} /> },
];

export function WorkspaceAssistant({ caseId, workspace }: { caseId: number; workspace: CaseWorkspace }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<AssistantTab>({ kind: "review", view: "evidence" });

  if (!open) {
    return (
      <button type="button" className="flex w-full items-center gap-2 rounded-lg border border-dashed border-line px-4 py-2.5 text-left text-sm text-slate-500 hover:border-slate-400"
        onClick={() => setOpen(true)}>
        <ShieldCheck size={16} className="text-[var(--court)]" />
        案件资料与记录
        <ChevronDown size={14} className="ml-auto" />
      </button>
    );
  }

  const switchTab = (t: AssistantTab) => { setTab(t); };
  const reviewViews: Record<ReviewView, React.ReactNode> = {
    evidence: <EvidenceManager caseId={caseId} workspace={workspace} />,
    timeline: <CaseTimeline workspace={workspace} />,
    risk: <RiskDashboard workspace={workspace} />,
    checklist: <LitigationChecklist workspace={workspace} />,
  };
  const auditViews: Record<AuditView, React.ReactNode> = {
    reasoning: <ReasoningVisualization workspace={workspace} />,
    modifications: <ModificationComparison traces={workspace.traces.slice(0, 20)} emptyLabel="" />,
    versions: (
      <div className="space-y-2 text-xs">
        {[
          ["材料", workspace.case.material_version],
          ["事实", workspace.case.fact_version],
          ["争点", workspace.case.issue_version],
          ["分析", workspace.case.analysis_version],
          ["报告", workspace.case.report_version],
        ].map(([label, value]) => (
          <div key={String(label)} className="flex items-center justify-between rounded border border-line bg-white px-3 py-2">
            <span className="text-slate-500">{label}</span>
            <span className="font-semibold text-ink">V{value}</span>
          </div>
        ))}
      </div>
    ),
  };

  return (
    <div className="rounded-lg border border-line bg-[var(--surface-subtle)] shadow-sm">
      {/* Header with tabs */}
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 flex items-center gap-1.5 text-xs font-semibold text-[var(--court)]">
            <ShieldCheck size={14} />案件资料
          </span>
          <button type="button" onClick={() => switchTab({ kind: "review", view: "evidence" })}
            className={`rounded px-2 py-1 text-xs ${tab.kind === "review" ? "bg-[var(--court-subtle)] font-medium text-[var(--court-strong)]" : "text-slate-500 hover:bg-slate-100"}`}>
            审查
          </button>
          <button type="button" onClick={() => switchTab({ kind: "audit", view: "reasoning" })}
            className={`rounded px-2 py-1 text-xs ${tab.kind === "audit" ? "bg-[var(--ai-100)] font-medium text-[var(--ai-700)]" : "text-slate-500 hover:bg-slate-100"}`}>
            审计
          </button>
        </div>
        <button className="text-slate-400" onClick={() => setOpen(false)} title="收起"><ChevronUp size={16} /></button>
      </div>

      {/* Sub-tabs */}
      <div className="border-b border-line px-3 py-1.5">
        {tab.kind === "review" ? (
          <div className="flex flex-wrap gap-1">
            {REVIEW_TABS.map((t) => (
              <button key={t.id} type="button" onClick={() => switchTab({ kind: "review", view: t.id })}
                className={`flex items-center gap-1 rounded px-2 py-1 text-xs ${tab.view === t.id ? "bg-[var(--court-subtle)] text-[var(--court-strong)] font-medium" : "text-slate-500 hover:bg-slate-100"}`}>
                {t.icon}{t.label}
              </button>
            ))}
          </div>
        ) : (
          <div className="flex flex-wrap gap-1">
            {AUDIT_TABS.map((t) => (
              <button key={t.id} type="button" onClick={() => switchTab({ kind: "audit", view: t.id })}
                className={`flex items-center gap-1 rounded px-2 py-1 text-xs ${tab.view === t.id ? "bg-[var(--ai-100)] text-[var(--ai-700)] font-medium" : "text-slate-500 hover:bg-slate-100"}`}>
                {t.icon}{t.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Tab content */}
      <div className="max-h-[70vh] overflow-y-auto p-4">
        {tab.kind === "review" ? reviewViews[tab.view] : auditViews[tab.view]}
      </div>
    </div>
  );
}
