"use client";

import { useEffect, useState } from "react";
import { api, type ReasoningTraceEntry, type ReasoningTracePage } from "@/lib/api";
import { Nil, Pip } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import "./step-board.css";
import "./workspace.css";

function versionSummary(value: Record<string, number> | null) {
  if (!value) return "";
  const labels: Record<string, string> = { material_version: "材料", fact_version: "事实", issue_version: "争点", legal_research_version: "法律依据", case_retrieval_version: "类案参考", analysis_version: "分析", report_version: "报告" };
  return Object.entries(value).map(([key, version]) => `${labels[key] || key} ${version > 0 ? `V${version}` : "未发布"}`).join(" · ");
}

// 版本事件存的是英文代号，人工记录存的是中文
const NAMES: Record<string, string> = {
  publish: "发布正式版本", invalidate: "版本失效", regenerate: "重新形成",
  material: "材料", fact: "事实", issue: "争点", legal_research: "法律依据", case_retrieval: "类案参考", analysis: "分析意见", report: "意见书", workflow: "工作流", WorkUnit: "工作任务", LegalMemory: "法律记忆",
};
const named = (value: string) => NAMES[value] || value;

export function DecisionTracePanel({ caseId, refreshKey = "" }: { caseId: number; refreshKey?: string }) {
  const [entries, setEntries] = useState<ReasoningTraceEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    api<ReasoningTracePage>(`/cases/${caseId}/reasoning-trace?page=1&page_size=100`)
      .then((result) => { if (active) { setEntries(result.items); setError(""); } })
      .catch(() => { if (active) setError("暂时无法读取分析与决策记录。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [caseId, refreshKey]);

  if (loading) return <LoadingState label="正在读取分析记录" />;
  if (error) return <ErrorState message={error} />;
  if (!entries.length) return <section className="card"><Nil title="暂无分析与决策记录" /></section>;
  return <ol className="line trace">{entries.map((entry) => {
    const human = entry.event_source === "decision_trace";
    const versions = [["发布前", entry.before_versions], ["发布后", entry.after_versions], ["输入版本", entry.input_versions]] as const;
    return <li key={entry.event_id}>
      <Pip tone={human ? "ok" : "draft"} />
      <div className="diff-head"><h3>{named(entry.action || entry.event_type)}</h3><span className="chip">{named(entry.object_type || "工作流")}</span><span className={`chip ${human ? "ok" : ""}`}>{human ? "人工决策" : "版本事件"}</span>{entry.tags?.map((tag) => <span key={tag} className="chip">{tag}</span>)}<time>{new Date(entry.created_at).toLocaleString("zh-CN")}</time></div>
      {entry.revision_reason && <p>原因：{entry.revision_reason}</p>}
      {versions.some(([, value]) => value) && <dl className="trace-versions">{versions.map(([label, value]) => value && <div key={label}><dt>{label}</dt><dd>{versionSummary(value)}</dd></div>)}</dl>}
      {(entry.ai_suggestion || entry.human_revision) && <details className="fold"><summary>查看版本差异</summary>
        <div className="diff-pair"><div><small>系统建议原文</small>{entry.ai_suggestion || "（无系统建议原文记录）"}</div><div className="mine"><small>人工修订</small>{entry.human_revision || "（未作人工修订）"}</div></div>
      </details>}
    </li>;
  })}</ol>;
}
