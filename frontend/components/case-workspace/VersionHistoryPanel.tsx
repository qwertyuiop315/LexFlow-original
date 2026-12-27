"use client";

import { useEffect, useState } from "react";
import { api, type VersionHistoryPage } from "@/lib/api";
import { Pip } from "@/components/ui/Display";

const labels: Record<string, string> = { material: "材料", fact: "事实", issue: "争点", analysis: "分析", report: "报告" };

export function VersionHistoryPanel({ caseId, refreshKey = "" }: { caseId: number; refreshKey?: string }) {
  const [history, setHistory] = useState<VersionHistoryPage | null>(null);
  useEffect(() => {
    let active = true;
    api<VersionHistoryPage>(`/cases/${caseId}/version-history?page=1&page_size=100`).then((result) => { if (active) setHistory(result); }).catch(() => { if (active) setHistory(null); });
    return () => { active = false; };
  }, [caseId, refreshKey]);
  if (!history) return null;
  const publications = history.items.filter((item) => item.entry_type === "publication");
  return <section>
    <details className="fold"><summary>正式版本历史，{publications.length} 次发布</summary>
      {!publications.length ? <p>暂无发布记录。</p> : <ol className="line">{publications.map((item) => <li key={item.event_id}>
        <Pip tone={item.is_current ? "ok" : "none"} />
        <strong>{labels[item.object_type] || item.object_type} {item.published_version ? `V${item.published_version}` : "未发布"}</strong>
        <p>{item.is_current ? "当前正式版本" : "已被后续版本取代"}{item.reason ? `，${item.reason}` : ""}</p>
        <time>{new Date(item.created_at).toLocaleString("zh-CN")}</time>
      </li>)}</ol>}
    </details>
  </section>;
}
