"use client";

import { useMemo } from "react";
import type { CaseWorkspace, CaseFact } from "@/lib/api";
import { Nil, Pip } from "@/components/ui/Display";
import { isReviewedIssueStatus } from "@/lib/workflow-config";

interface TimelineEntry {
  date: string;
  type: "fact" | "version";
  title: string;
  description: string;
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
      });
    }

    // Add version milestones
    if (workspace.case.fact_version > 0) {
      result.push({
        date: workspace.facts.find((f) => f.status === "已确认")?.updated_at || workspace.facts[0]?.created_at || "",
        type: "version",
        title: "事实版本发布",
        description: `事实 V${workspace.case.fact_version} 已确认发布`,
      });
    }
    if (workspace.case.issue_version > 0) {
      result.push({
        date: workspace.issues.find((i) => isReviewedIssueStatus(i.status))?.updated_at || "",
        type: "version",
        title: "争点版本发布",
        description: `争点 V${workspace.case.issue_version} 已确认发布`,
      });
    }
    if (workspace.case.report_version > 0) {
      result.push({
        date: workspace.ai_outputs.find((o) => o.output_type === "legal_report")?.created_at || "",
        type: "version",
        title: "法律报告发布",
        description: `报告 V${workspace.case.report_version} 已发布`,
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

  if (!entries.length) return <Nil title="暂无时间线" />;
  return <ol className="line">{entries.map((entry, index) => <li key={index}>
    <Pip tone={entry.type === "version" ? "ok" : "draft"} />
    {entry.date && <time>{entry.date.length > 10 ? new Date(entry.date).toLocaleString("zh-CN") : entry.date}</time>}
    <h4>{entry.title}</h4>
    <p>{entry.description}</p>
  </li>)}</ol>;
}
