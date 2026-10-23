"use client";

import { useEffect, useState } from "react";
import { BookOpen, Layers3, Scale, Search } from "lucide-react";
import { api, MemoryItem } from "@/lib/api";
import { EmptyReasoningState, EntityCode, ErrorState, LoadingState, PageHeading, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

export default function MemoryPage() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("全部");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setItems(await api<MemoryItem[]>("/memory"));
    } catch {
      setError("暂时无法读取法律记忆，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setQuery(new URLSearchParams(window.location.search).get("q") || "");
    void load();
  }, []);
  const categories = ["全部", ...Array.from(new Set(items.map((item) => item.category)))];
  const filtered = items.filter((item) => (category === "全部" || item.category === category)
    && query.toLowerCase().trim().split(/\s+/).every((part) => `${item.title} ${item.rule_summary} ${item.legal_issue} ${item.tags.join(" ")}`.toLowerCase().includes(part)));

  return (
    <div className="space-y-6">
      <PageHeading

        title="法律记忆"

        action={<div className="flex items-center gap-2 text-sm text-slate-500"><Layers3 size={16} />{items.length} 条</div>}
      />

      {loading && <LoadingState label="正在读取法律记忆" />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}
      {!loading && !error && !items.length && (
        <EmptyReasoningState title="暂无法律记忆"  />
      )}

      <div className="knowledge-filterbar">
        <label><Search size={16} /><input aria-label="检索法律记忆" placeholder="检索标题、规则、争点、标签" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <select aria-label="筛选记忆类别" value={category} onChange={(event) => setCategory(event.target.value)}>{categories.map((value) => <option key={value}>{value}</option>)}</select>
        <span>{filtered.length} / {items.length} 条</span>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {filtered.map((item) => (
          <article key={item.id} className="reasoning-card p-5">
            <div className="flex items-start gap-3">
              <EntityCode kind="report" id={item.id} />
              <BookOpen size={19} className="mt-1 text-court" />
              <div className="min-w-0 flex-1">
                <h2 className="font-semibold text-ink">{item.title}</h2>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-court">
                  <span>{item.category}</span>
                  {item.legal_issue && <><span className="text-slate-300">·</span><span className="text-slate-500">{item.legal_issue}</span></>}
                </div>
              </div>
              <ReasoningStatusBadge status={item.status === "已沉淀" && Boolean(item.source_work_unit_id || item.source_trace_id) && Boolean(item.review_reason.trim()) ? "human_confirmed" : item.status === "已沉淀" ? "ai_generated" : "pending_review"} label={item.status === "已沉淀" && !(Boolean(item.source_work_unit_id || item.source_trace_id) && Boolean(item.review_reason.trim())) ? "已保存" : undefined} />
            </div>

            <p className="mt-4 text-sm leading-6 text-slate-600">{item.scenario}</p>

            {item.rule_summary && (
              <div className="mt-3">
                <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">规则摘要</div>
                <p className="mt-1 text-sm leading-6 text-slate-700">{item.rule_summary}</p>
              </div>
            )}

            {item.decision_pattern && (
              <div className="mt-3 rounded-md border border-[var(--mint-border)] bg-[var(--mint-subtle)] p-3 text-sm leading-6 text-slate-700">
                <div className="mb-1 flex items-center gap-1 text-[11px] font-medium text-[var(--mint)]"><Scale size={12} />论证模式</div>
                {item.decision_pattern}
              </div>
            )}

            {item.tags?.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-2">
                {item.tags.map((tag) => <span key={tag} className="badge bg-[var(--mint-subtle)] text-mint">{tag}</span>)}
              </div>
            )}
          </article>
        ))}
      </div>
      {!loading && !error && items.length > 0 && !filtered.length && <div className="queue-empty-filter">没有匹配的法律记忆。<button onClick={() => { setQuery(""); setCategory("全部"); }}>清除筛选</button></div>}
    </div>
  );
}
