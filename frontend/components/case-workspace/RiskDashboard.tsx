"use client";

import { useMemo } from "react";
import { AlertTriangle, CheckCircle2, Shield, TrendingUp } from "lucide-react";
import type { CaseWorkspace, CaseIssue } from "@/lib/api";

function assessIssueRisk(issue: CaseIssue, workspace: CaseWorkspace) {
  const relatedFactIds = (issue.related_fact_ids || []).map(Number).filter((n) => !isNaN(n));
  const relatedFacts = workspace.facts.filter((f) => relatedFactIds.includes(f.id));
  const confirmedFacts = relatedFacts.filter((f) => f.status === "已确认").length;

  let level: "low" | "medium" | "high" = "medium";
  const factors: string[] = [];

  if (issue.title.includes("违法解除") || issue.title.includes("赔偿金") || issue.title.includes("违约金")) {
    level = "high";
    factors.push("涉及重大法律认定或大额请求");
  }
  if (confirmedFacts === 0 && relatedFacts.length > 0) {
    level = "high";
    factors.push("相关事实尚未确认");
  }
  if (relatedFacts.length === 0) {
    factors.push("暂无关联事实记录");
  }
  if (issue.elements && issue.elements.length > 0) {
    factors.push(`构成要件：${issue.elements.slice(0, 2).join("、")}`);
  }

  const riskMap = {
    low: { level: "low" as const, label: "低风险", color: "text-[var(--mint)]", bg: "bg-[var(--mint-subtle)]" },
    medium: { level: "medium" as const, label: "中风险", color: "text-[var(--warning)]", bg: "bg-[var(--warning-bg)]" },
    high: { level: "high" as const, label: "高风险", color: "text-[var(--danger)]", bg: "bg-[var(--danger-bg)]" },
  };

  return { issue, risk: riskMap[level], factors };
}

export function RiskDashboard({ workspace }: { workspace: CaseWorkspace }) {
  const activeIssues = workspace.issues.filter((i) => i.status !== "已驳回");
  const issueRisks = useMemo(() => activeIssues.map((issue) => assessIssueRisk(issue, workspace)), [activeIssues, workspace.facts]);

  if (!activeIssues.length) return null;

  const highs = issueRisks.filter((r) => r.risk.level === "high").length;
  const mediums = issueRisks.filter((r) => r.risk.level === "medium").length;
  const overall = highs > 0
    ? { level: "high" as const, label: "高风险案件", color: "text-[var(--danger)]", bg: "bg-[var(--danger-bg)]" }
    : mediums > 1
      ? { level: "medium" as const, label: "中等风险", color: "text-[var(--warning)]", bg: "bg-[var(--warning-bg)]" }
      : { level: "low" as const, label: "低风险", color: "text-[var(--mint)]", bg: "bg-[var(--mint-subtle)]" };

  const confirmedFacts = workspace.facts.filter((f) => f.status === "已确认").length;
  const totalFacts = workspace.facts.length;
  const factCoverage = totalFacts > 0 ? Math.round((confirmedFacts / totalFacts) * 100) : 0;
  const approvedAnalysis = workspace.ai_outputs.filter((o) => o.output_type === "legal_analysis" && ["已接受", "已修改"].includes(o.review_status)).length;

  return (
    <section className="rounded-lg border border-line bg-white">
      <div className="flex items-center justify-between px-5 py-3">
        <div className="flex items-center gap-2">
          <Shield size={16} className="text-[var(--court)]" />
          <h2 className="text-sm font-semibold text-ink">案件风险评估</h2>
        </div>
        <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${overall.bg} ${overall.color}`}>
          {overall.level === "high" ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
          {overall.label}
        </span>
      </div>
      <div className="border-t border-line px-5 py-4">
        <div className="mb-4 grid grid-cols-3 gap-3">
          <div className="rounded-md bg-[var(--surface-subtle)] p-2 text-center">
            <div className="text-lg font-bold text-ink">{factCoverage}%</div>
            <div className="text-[11px] text-slate-500">事实确认率</div>
          </div>
          <div className="rounded-md bg-[var(--surface-subtle)] p-2 text-center">
            <div className="text-lg font-bold text-ink">{activeIssues.length}</div>
            <div className="text-[11px] text-slate-500">争议焦点</div>
          </div>
          <div className="rounded-md bg-[var(--surface-subtle)] p-2 text-center">
            <div className="text-lg font-bold text-ink">{approvedAnalysis}</div>
            <div className="text-[11px] text-slate-500">已分析项</div>
          </div>
        </div>
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-500">争点风险拆解</div>
          {issueRisks.map(({ issue, risk, factors }) => (
            <div key={issue.id} className="rounded-md border border-line p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-ink">{issue.title}</p>
                  {factors.length > 0 && (
                    <ul className="mt-1.5 space-y-0.5">
                      {factors.slice(0, 3).map((f: string, i: number) => (
                        <li key={i} className="flex items-start gap-1 text-xs text-slate-500">
                          <TrendingUp size={10} className="mt-0.5 shrink-0" />{f}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${risk.bg} ${risk.color}`}>{risk.label}</span>
              </div>
            </div>
          ))}
        </div>

      </div>
    </section>
  );
}
