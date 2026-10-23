"use client";

import { useMemo, useState } from "react";
import { ArrowDownToLine, ArrowUpRight, Check, ChevronLeft, ChevronRight, LayoutGrid, List, Plus, Search, ShieldCheck, X } from "lucide-react";
import { CATALOG, GENERATED_FAMILIES, SHOWCASE_COLLECTION, DEMO_CURATED_IDS, DEMO_REAL_IDS } from "@/lib/aigc-catalog";
import type { Source } from "@/lib/aigc-analysis";
import { timestamp } from "@/lib/local-vision";

const DEMO_IDS = [...DEMO_CURATED_IDS, ...DEMO_REAL_IDS];
export function AIGCSampleLibrary({ source, onSelect, onAnalyze, onQueue, queueIds }: {
  source: Source; onSelect: (source: Source) => void; onAnalyze: (source: Source) => void; onQueue: (sources: Source[]) => void; queueIds: string[];
}) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [family, setFamily] = useState("all");
  const [scene, setScene] = useState("all");
  const [collection, setCollection] = useState("all");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [curated, setCurated] = useState(true);
  const [realOnly, setRealOnly] = useState(false);
  const perPage = view === "grid" ? 12 : 18;
  const filtered = useMemo(() => CATALOG.filter((s) =>
    (!curated || DEMO_IDS.includes(s.id)) && (!realOnly || s.label === "real") && (category === "all" || s.category === category) && (family === "all" || s.family === family)
    && (scene === "all" || s.scene === scene) && (collection === "all" || s.collection === collection)
    && query.trim().toLowerCase().split(/\s+/).every((q) => `${s.title} ${s.id} ${s.repository} ${s.scene} ${s.family}`.toLowerCase().includes(q)),
  ).sort((a, b) => curated ? DEMO_IDS.indexOf(a.id) - DEMO_IDS.indexOf(b.id) : 0), [query, category, family, scene, collection, curated, realOnly]);
  const pageIndex = Math.min(page, Math.max(0, Math.ceil(filtered.length / perPage) - 1));
  const visible = filtered.slice(pageIndex * perPage, (pageIndex + 1) * perPage);
  const change = (setter: (s: string) => void, value: string) => { setter(value); setPage(0); };
  function preset(mode: "all" | "demo" | "new" | "real") {
    setQuery(""); setCategory("all"); setFamily("all"); setScene("all"); setRealOnly(mode === "real");
    setCollection(mode === "new" ? SHOWCASE_COLLECTION : "all"); setCurated(mode === "demo"); setPage(0);
  }
  return <section className="lab-library" id="aigc-library">
    <div className="lab-section-heading"><div><h2>公开基准样本</h2></div><span>{CATALOG.length} 份 · {GENERATED_FAMILIES.length} 组生成来源 · {CATALOG.filter((s) => s.label === "real").length} 份真实对照</span></div>
    <div className="lab-library-presets" role="group" aria-label="样本快捷筛选">
      <button aria-pressed={curated} onClick={() => preset("demo")}><ShieldCheck size={15} />精选样本（{DEMO_IDS.length}）</button>
      <button aria-pressed={!curated && collection === SHOWCASE_COLLECTION} onClick={() => preset("new")}>官方新增（{CATALOG.filter((s) => s.collection === SHOWCASE_COLLECTION).length}）</button>
      <button aria-pressed={realOnly} onClick={() => preset("real")}>真实对照</button>
      <button onClick={() => preset("all")}>全部样本</button>
      <a href="/aigc-showcase/all-tests.csv" download><ArrowDownToLine size={14} />检测记录</a>
      <a href="/aigc-showcase/录屏素材指南.md" download><ArrowDownToLine size={14} />素材指南</a>
    </div>
    <div className="lab-library-controls">
      <label className="lab-search"><Search size={16} /><input aria-label="搜索AI基准" placeholder="生成器、来源、场景、编号" value={query} onChange={(e) => change(setQuery, e.target.value)} /></label>
      <select aria-label="筛选AI基准" value={category} onChange={(e) => change(setCategory, e.target.value)}><option value="all">全部类别</option>{Array.from(new Set(CATALOG.map((s) => s.category))).map((s) => <option key={s}>{s}</option>)}</select>
      <select aria-label="筛选生成器" value={family} onChange={(e) => change(setFamily, e.target.value)}><option value="all">全部生成器</option>{Array.from(new Set(CATALOG.map((s) => s.family))).sort().map((s) => <option key={s}>{s}</option>)}</select>
      <select aria-label="筛选应用场景" value={scene} onChange={(e) => change(setScene, e.target.value)}><option value="all">全部场景</option>{Array.from(new Set(CATALOG.map((s) => s.scene))).map((s) => <option key={s}>{s}</option>)}</select>
      <select aria-label="筛选样本集合" value={collection} onChange={(e) => change(setCollection, e.target.value)}><option value="all">全部集合</option>{Array.from(new Set(CATALOG.map((s) => s.collection))).map((s) => <option key={s}>{s}</option>)}</select>
      <div className="lab-view-switch" role="group" aria-label="样本视图"><button aria-label="缩略图视图" title="缩略图视图" aria-pressed={view === "grid"} onClick={() => setView("grid")}><LayoutGrid size={16} /></button><button aria-label="列表视图" title="列表视图" aria-pressed={view === "list"} onClick={() => setView("list")}><List size={16} /></button></div>
    </div>
    <div className="lab-filter-status"><span>{filtered.length} 份匹配样本</span>
      {(curated || realOnly || query || category !== "all" || scene !== "all" || family !== "all" || collection !== "all") && <button onClick={() => preset("all")}><X size={12} />清除筛选</button>}
      {selected.length > 0 && <button className="lab-add-selection" onClick={() => { onQueue(CATALOG.filter((s) => selected.includes(s.id))); setSelected([]); }}><Plus size={14} />加入队列（{selected.length}）</button>}
    </div>
    <div className={`lab-sample-grid ${view === "list" ? "lab-sample-list" : ""}`}>
      {visible.map((sample) => <article className="lab-sample" key={sample.id} data-selected={sample.id === source.id}>
        <button className="lab-sample-preview" onClick={() => onSelect(sample)} aria-label={`打开样本 ${sample.title}`}>
          <img src={sample.poster} alt={sample.title} loading="lazy" />
          <span>{sample.kind === "video" ? timestamp(sample.duration) : "IMAGE"}</span>
          {source.id === sample.id && <i><Check size={13} />当前</i>}
        </button>
        <div className="lab-sample-copy"><button className="lab-sample-title" onClick={() => onSelect(sample)}>{sample.title}</button><span>{sample.scene} · {sample.width} × {sample.height}</span><small>{sample.repository} · {sample.label === "real" ? "真实来源对照" : "生成 / 篡改"} · {(sample.bytes / 1024 / 1024).toFixed(1)} MB</small>{DEMO_IDS.includes(sample.id) && <span className="lab-demo-tag"><Check size={12} />精选样本 · 双模型实测</span>}</div>
        <div className="lab-sample-footer"><label><input type="checkbox" aria-label={`选择样本 ${sample.title}`} checked={selected.includes(sample.id)} disabled={!selected.includes(sample.id) && (selected.length >= 8 || queueIds.includes(sample.id))} onChange={(e) => setSelected((ids) => e.target.checked ? [...ids, sample.id] : ids.filter((id) => id !== sample.id))} /><span>{queueIds.includes(sample.id) ? "已在队列" : "批量选择"}</span></label>
          <button className="lab-sample-run" onClick={() => onAnalyze(sample)} aria-label={`直接检测 ${sample.title}`}>检测</button><a href={sample.source_repository || sample.source} target="_blank" rel="noreferrer" title="查看来源" aria-label={`查看来源 ${sample.title}`}><ArrowUpRight size={14} /></a>
        </div>
      </article>)}
    </div>
    {!filtered.length && <div className="lab-empty"><Search size={25} /><strong>没有匹配的样本</strong></div>}
    <div className="lab-pagination"><span>第 {pageIndex + 1} / {Math.max(1, Math.ceil(filtered.length / perPage))} 页</span><button className="icon-button" aria-label="上一页样本" title="上一页" disabled={pageIndex === 0} onClick={() => setPage(pageIndex - 1)}><ChevronLeft size={16} /></button><button className="icon-button" aria-label="下一页样本" title="下一页" disabled={(pageIndex + 1) * perPage >= filtered.length} onClick={() => setPage(pageIndex + 1)}><ChevronRight size={16} /></button></div>
  </section>;
}
