"use client";

import { useMemo } from "react";
import { CalendarClock, Check, Clock3, FileText, Gavel, ShieldCheck } from "lucide-react";
import type { CaseWorkspace, WorkflowEvent, CaseFact } from "@/lib/api";
import { isReviewedIssueStatus } from "@/lib/workflow-config";

interface TimelineEntry {
  date: string;
  type: "fact" | "event" | "version";
  title: string;
  description: string;
  icon: React.ReactNode;
}

function extractDateFromFact(fact: CaseFact): string | null {
  const text = fact.human_fact || fact.ai_fact;
  const patterns = [
    /(\d{4})年(\d{1,2})月(\d{1,2})日/,
    /(\d{4})[\/\-.](\d{1,2})[\/\-.](\d{1,2})/,
  ];
  for (const pat of patterns) {
    const m = text.match(pat);
    if (m) {
      return `${m[1]}-${String(Number(m[2])).padStart(2, "0")}-${String(Number(m[3])).padStart(2, "0")}`;
    }
  }
  return null;
}

export function CaseTimeline({ workspace }: { workspace: CaseWorkspace }) {
  const entries = useMemo<TimelineEntry[]>(() => {
    const result: TimelineEntry[] = [];

    // Extract dates from facts
    const datedFacts = workspace.facts
      .filter((f) => f.status === "已确认")
      .map((f) => ({ date: extractDateFromFact(f), fact: f }))
      .filter((item): item is { date: string; fact: CaseFact } => item.date !== null)
      .sort((a, b) => a.date.localeCompare(b.date));

    for (const { date, fact } of datedFacts) {
      result.push({
        date,
        type: "fact" as const,
        title: fact.category || "关键事实",
        description: fact.human_fact || fact.ai_fact,
        icon: <FileText size={14} />,
      });
    }

    // Add version milestones
    if (workspace.case.fact_version > 0) {
      result.push({
        date: workspace.facts.find((f) => f.status === "已确认")?.updated_at || workspace.facts[0]?.created_at || "",
        type: "version",
        title: "事实版本发布",
        description: `事实 V${workspace.case.fact_version} 已确认发布`,
        icon: <Check size={14} />,
      });
    }
    if (workspace.case.issue_version > 0) {
      result.push({
        date: workspace.issues.find((i) => isReviewedIssueStatus(i.status))?.updated_at || "",
        type: "version",
        title: "争点版本发布",
        description: `争点 V${workspace.case.issue_version} 已确认发布`,
        icon: <Gavel size={14} />,
      });
    }
    if (workspace.case.report_version > 0) {
      result.push({
        date: workspace.ai_outputs.find((o) => o.output_type === "legal_report")?.created_at || "",
        type: "version",
        title: "法律报告发布",
        description: `报告 V${workspace.case.report_version} 已发布`,
        icon: <ShieldCheck size={14} />,
      });
    }

    // Deduplicate and sort
    const seen = new Set<string>();
    const deduped = result.filter((e) => {
      const key = `${e.date}-${e.title}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

    return deduped.sort((a, b) => (a.date || "").localeCompare(b.date || ""));
  }, [workspace]);

  if (!entries.length) {
    return (
      <section className="rounded-lg border border-line bg-white p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-ink">
          <CalendarClock size={16} className="text-[var(--court)]" />
          案件时间线
        </div>
        <p className="mt-3 text-sm text-slate-400">暂无时间线</p>
      </section>
    );
  }

  return (
    <section className="rounded-lg border border-line bg-white">
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <div className="flex items-center gap-2">
          <CalendarClock size={16} className="text-[var(--court)]" />
          <h2 className="text-sm font-semibold text-ink">案件时间线</h2>
        </div>
        <span className="text-xs text-slate-400">{entries.length} 个节点</span>
      </div>
      <div className="px-5 py-4">
        <div className="relative border-l-2 border-[var(--court-border)] pl-5">
          {entries.map((entry, idx) => (
            <div key={idx} className="relative pb-4 last:pb-0">
              <span className="absolute -left-[26px] top-1 flex h-4 w-4 items-center justify-center rounded-full border-2 border-[var(--court)] bg-white text-[var(--court)]">
                {entry.icon}
              </span>
              <span className="text-[11px] font-medium text-slate-400">{entry.date}</span>
              <h4 className="mt-0.5 text-sm font-semibold text-ink">{entry.title}</h4>
              <p className="mt-0.5 text-xs leading-5 text-slate-600 line-clamp-2">{entry.description}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
