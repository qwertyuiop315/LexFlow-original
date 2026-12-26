"use client";

import { useState } from "react";
import { X } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { Seg } from "@/components/ui/Slide";
import { EvidenceManager } from "./EvidenceManager";
import { CaseTimeline } from "./CaseTimeline";
import { RiskDashboard } from "./RiskDashboard";
import { LitigationChecklist } from "./LitigationChecklist";
import { ReasoningVisualization } from "./ReasoningVisualization";
import { ModificationComparison } from "./ModificationComparison";

type View = "evidence" | "timeline" | "risk" | "checklist" | "reasoning" | "modifications";

const VIEWS: Array<{ value: View; label: string }> = [
  { value: "evidence", label: "证据链" },
  { value: "timeline", label: "时间线" },
  { value: "risk", label: "风险" },
  { value: "checklist", label: "清单" },
  { value: "reasoning", label: "分析过程" },
  { value: "modifications", label: "修改记录" },
];

/** 案件资料与记录：任何步骤下都能翻开看，默认收着。 */
export function WorkspaceAssistant({ caseId, workspace }: { caseId: number; workspace: CaseWorkspace }) {
  const [view, setView] = useState<View | null>(null);
  return <section className="dossier" data-open={view !== null} aria-label="案件资料与记录">
    <header>
      <h2>案件资料与记录</h2>
      <Seg label="选择资料" options={VIEWS} value={view} onChange={(next) => setView(next === view ? null : next)} />
      {view && <button type="button" className="x" aria-label="收起案件资料与记录" onClick={() => setView(null)}><X /></button>}
    </header>
    {view && <div className="dossier-body" key={view}>
      {view === "evidence" && <EvidenceManager caseId={caseId} />}
      {view === "timeline" && <CaseTimeline workspace={workspace} />}
      {view === "risk" && <RiskDashboard workspace={workspace} />}
      {view === "checklist" && <LitigationChecklist workspace={workspace} />}
      {view === "reasoning" && <ReasoningVisualization workspace={workspace} />}
      {view === "modifications" && <ModificationComparison traces={workspace.traces.slice(0, 20)} />}
    </div>}
  </section>;
}
