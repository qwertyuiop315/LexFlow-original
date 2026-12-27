"use client";

import type { Trace } from "@/lib/api";
import { Nil } from "@/components/ui/Display";

/** 系统建议和律师修改左右对照。 */
export function ModificationComparison({ traces }: { traces: Trace[] }) {
  if (!traces.length) return <Nil title="暂无修改记录" />;
  return <ol className="diff">{traces.map((trace) => <li key={trace.id}>
    <div className="diff-head"><strong>{trace.action || trace.object_type}</strong>{trace.tags?.map((tag) => <span key={tag} className="chip">{tag}</span>)}<time>{new Date(trace.created_at).toLocaleString("zh-CN")}</time></div>
    {(trace.ai_suggestion || trace.human_revision) && <div className="diff-pair">
      {trace.ai_suggestion && <div><small>系统建议</small>{trace.ai_suggestion}</div>}
      {trace.human_revision && <div className="mine"><small>{trace.ai_suggestion ? "律师修改" : "律师操作"}</small>{trace.human_revision}</div>}
    </div>}
    {trace.revision_reason && <p>原因：{trace.revision_reason}</p>}
  </li>)}</ol>;
}
