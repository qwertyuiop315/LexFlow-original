"use client";

import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import { api, MemoryItem } from "@/lib/api";
import { ReadingDesk } from "@/components/ReadingDesk";
import { Nil, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import type { Tone } from "@/lib/tone";
import "./memory.css";

/** 有来源、写了复核理由的才算人工确认过；其余已沉淀的只是存下来了。 */
function standing(item: MemoryItem): { label: string; tone: Tone } {
  if (item.status !== "已沉淀") return { label: "待确认", tone: "near" };
  const reviewed = Boolean(item.source_work_unit_id || item.source_trace_id) && Boolean(item.review_reason.trim());
  return reviewed ? { label: "已确认", tone: "ok" } : { label: "已保存", tone: "none" };
}

export default function MemoryPage() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("全部");
  const [selected, setSelected] = useState(0);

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
  const current = filtered.find((item) => item.id === selected) || filtered[0];
  const state = current && standing(current);

  return <div>
    <header className="page-heading">
      <Title>法律记忆</Title>
      <div className="acts">
        <label className="find memory-search"><Search /><input aria-label="检索法律记忆" placeholder="标题、规则、争点、标签" value={query} onChange={(event) => setQuery(event.target.value)} />
          {query && <button type="button" className="icon-button" aria-label="清空检索" onClick={() => setQuery("")}><X /></button>}</label>
        <select className="pick" aria-label="筛选记忆类别" value={category} onChange={(event) => setCategory(event.target.value)}>{categories.map((value) => <option key={value}>{value}</option>)}</select>
      </div>
    </header>

    {loading ? <LoadingState label="正在读取法律记忆" />
      : error ? <ErrorState message={error} onRetry={() => void load()} />
        : !items.length ? <Nil title="还没有法律记忆" />
          : !current ? <Nil title="没有匹配的法律记忆。"><button type="button" className="button-secondary" onClick={() => { setQuery(""); setCategory("全部"); }}>清除筛选</button></Nil>
            : <ReadingDesk block={filtered.some((item) => standing(item).tone === "near") ? "block-near" : "block-ok"} count={filtered.length} unit="条记忆" label="记忆清单" itemClass="reasoning-card" selected={String(current.id)} onSelect={(id) => setSelected(Number(id))}
              groups={[{ items: filtered.map((item) => ({ id: String(item.id), title: item.title, sub: item.category, foot: item.tags.join(" · "), mark: standing(item).tone })) }]}>
              <header className="desk-head"><p className="desk-title">{current.title}</p><span className={`chip ${state!.tone}`}>{state!.label}</span></header>
              <p className="desk-meta"><span>{current.category}</span>{current.legal_issue && <span>{current.legal_issue}</span>}</p>
              <div className={`desk-body ${current.decision_pattern ? "" : "wide"}`}>
                <div className="desk-text">
                  {current.rule_summary && <section><h2>规则</h2><p className="desk-lead">{current.rule_summary}</p></section>}
                  {current.scenario && <section><h2>当时的情况</h2><p>{current.scenario}</p></section>}
                  {current.review_reason.trim() && <section><h2>复核理由</h2><p>{current.review_reason}</p></section>}
                  {current.tags?.length > 0 && <p className="memory-tags">{current.tags.map((tag) => <button key={tag} type="button" className="chip" aria-label={`检索 ${tag}`} onClick={() => setQuery(tag)}>{tag}</button>)}</p>}
                </div>
                {current.decision_pattern && <aside className="note"><h3>怎么论证</h3><p>{current.decision_pattern}</p></aside>}
              </div>
            </ReadingDesk>}
  </div>;
}
