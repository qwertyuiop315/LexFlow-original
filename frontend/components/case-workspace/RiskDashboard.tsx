"use client";

import { useMemo } from "react";
import type { CaseWorkspace, CaseIssue } from "@/lib/api";
import type { Tone } from "@/lib/tone";
import { Nil } from "@/components/ui/Display";

type Level = "low" | "medium" | "high";
const RISK: Record<Level, { label: string; short: string; tone: Tone }> = {
  low: { label: "低风险", short: "低", tone: "ok" },
  medium: { label: "中风险", short: "中", tone: "near" },
  high: { label: "高风险", short: "高", tone: "miss" },
};

function assessIssueRisk(issue: CaseIssue, workspace: CaseWorkspace) {
  const relatedFactIds = (issue.related_fact_ids || []).map(Number).filter((n) => !isNaN(n));
  const relatedFacts = workspace.facts.filter((f) => relatedFactIds.includes(f.id));
  const confirmedFacts = relatedFacts.filter((f) => f.status === "已确认").length;

  let level: Level = "medium";
  const factors: string[] = [];

  if (issue.title.includes("违法解除") || issue.title.includes("赔偿金") || issue.title.includes("违约金")) {
    level = "high";
    factors.push("涉及重大法律认定或大额请求");
  }
  if (confirmedFacts === 0 && relatedFacts.length > 0) {
    level = "high";
    factors.push("相关事实尚未确认");
  }
  if (relatedFacts.length === 0) factors.push("暂无关联事实记录");
  if (issue.elements && issue.elements.length > 0) factors.push(`构成要件：${issue.elements.slice(0, 2).join("、")}`);

  return { issue, level: level as Level, factors };
}

export function RiskDashboard({ workspace }: { workspace: CaseWorkspace }) {
  const activeIssues = workspace.issues.filter((i) => i.status !== "已驳回");
  const issueRisks = useMemo(() => activeIssues.map((issue) => assessIssueRisk(issue, workspace)), [activeIssues, workspace.facts]);

  if (!activeIssues.length) return <Nil title="确认争点后可看风险拆解" />;

  const highs = issueRisks.filter((r) => r.level === "high").length;
  const mediums = issueRisks.filter((r) => r.level === "medium").length;
  const overall: Level = highs > 0 ? "high" : mediums > 1 ? "medium" : "low";

  const confirmedFacts = workspace.facts.filter((f) => f.status === "已确认").length;
  const totalFacts = workspace.facts.length;
  const factCoverage = totalFacts > 0 ? Math.round((confirmedFacts / totalFacts) * 100) : 0;
  const approvedAnalysis = workspace.ai_outputs.filter((o) => o.output_type === "legal_analysis" && ["已接受", "已修改"].includes(o.review_status)).length;

  return <>
    <dl className="dossier-figs">
      <div data-tone={RISK[overall].tone}><dd>{RISK[overall].short}</dd><dt>整体风险</dt></div>
      <div><dd>{factCoverage}%</dd><dt>事实确认率</dt></div>
      <div><dd>{activeIssues.length}</dd><dt>争议焦点</dt></div>
      <div><dd>{approvedAnalysis}</dd><dt>已分析项</dt></div>
    </dl>
    <ul className="dossier-grid">{issueRisks.map(({ issue, level, factors }) => <li key={issue.id} className={`dossier-tile s-${RISK[level].tone}`}>
      <header><strong>{issue.title}</strong><span className={`chip ${RISK[level].tone}`}>{RISK[level].label}</span></header>
      {factors.length > 0 && <ul className="sub">{factors.slice(0, 3).map((factor, index) => <li key={index}>{factor}</li>)}</ul>}
    </li>)}</ul>
  </>;
}
