"use client";

import { useMemo, useState } from "react";
import { ArrowUpRight, Check, ChevronLeft, ChevronRight, Download, LayoutGrid, List, Plus, Search, X } from "lucide-react";
import { Nil, Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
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
  const mode = curated ? "demo" : realOnly ? "real" : collection === SHOWCASE_COLLECTION ? "new" : [category, family, scene, collection].every((value) => value === "all") && !query ? "all" : null;
  const options = (values: (string | undefined)[]) => Array.from(new Set(values)).map((value) => <option key={value}>{value}</option>);
  return <section className="lab-library" id="aigc-library" aria-label="公开基准样本">
    <header>
      <Seg label="样本快捷筛选" value={mode} onChange={preset} options={[
        { value: "demo", label: <>精选样本<small>{DEMO_IDS.length}</small></>, ariaLabel: `精选样本（${DEMO_IDS.length}）` },
        { value: "new", label: <>官方新增<small>{CATALOG.filter((s) => s.collection === SHOWCASE_COLLECTION).length}</small></>, ariaLabel: `官方新增（${CATALOG.filter((s) => s.collection === SHOWCASE_COLLECTION).length}）` },
        { value: "real", label: <>真实对照<small>{CATALOG.filter((s) => s.label === "real").length}</small></>, ariaLabel: "真实对照" },
        { value: "all", label: <>全部样本<small>{CATALOG.length}</small></>, ariaLabel: "全部样本" },
      ]} />
      <label className="find"><Search /><input aria-label="搜索AI基准" placeholder="生成器、来源、场景、编号" value={query} onChange={(e) => change(setQuery, e.target.value)} /></label>
      <Seg small label="样本视图" value={view} onChange={setView} options={[{ value: "grid", label: <LayoutGrid />, ariaLabel: "缩略图视图" }, { value: "list", label: <List />, ariaLabel: "列表视图" }]} />
    </header>
    <div className="lab-filter-status">
      <span><b>{filtered.length}</b> 份匹配样本</span>
      <select className="pick" aria-label="筛选AI基准" value={category} onChange={(e) => change(setCategory, e.target.value)}><option value="all">全部类别</option>{options(CATALOG.map((s) => s.category))}</select>
      <select className="pick" aria-label="筛选生成器" value={family} onChange={(e) => change(setFamily, e.target.value)}><option value="all">全部生成器</option>{options(CATALOG.map((s) => s.family).sort())}</select>
      <select className="pick" aria-label="筛选应用场景" value={scene} onChange={(e) => change(setScene, e.target.value)}><option value="all">全部场景</option>{options(CATALOG.map((s) => s.scene))}</select>
      <select className="pick" aria-label="筛选样本集合" value={collection} onChange={(e) => change(setCollection, e.target.value)}><option value="all">全部集合</option>{options(CATALOG.map((s) => s.collection))}</select>
      {(curated || realOnly || query || category !== "all" || scene !== "all" || family !== "all" || collection !== "all") && <button type="button" className="btn quiet sm" onClick={() => preset("all")}><X />清除筛选</button>}
      <span className="grow" />
      <a className="btn quiet sm" href="/aigc-showcase/all-tests.csv" download><Download />检测记录</a>
      <a className="btn quiet sm" href="/aigc-showcase/录屏素材指南.md" download><Download />素材指南</a>
    </div>
    {visible.length > 0 ? <div className={`lab-sample-grid ${view === "list" ? "lab-sample-list" : ""}`}>
      {visible.map((sample) => <article className="lab-sample" key={sample.id} data-selected={sample.id === source.id}>
        <button type="button" className="lab-sample-preview" onClick={() => onSelect(sample)} aria-label={`打开样本 ${sample.title}`}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={sample.poster} alt={sample.title} loading="lazy" />
          <span>{sample.kind === "video" ? timestamp(sample.duration) : "图片"}</span>
          {source.id === sample.id && <i><Check />当前</i>}
        </button>
        <label className="lab-sample-check" title={queueIds.includes(sample.id) ? "已在队列" : "批量选择"}><input type="checkbox" aria-label={`选择样本 ${sample.title}`} checked={selected.includes(sample.id) || queueIds.includes(sample.id)} disabled={!selected.includes(sample.id) && (selected.length >= 8 || queueIds.includes(sample.id))} onChange={(e) => setSelected((ids) => e.target.checked ? [...ids, sample.id] : ids.filter((id) => id !== sample.id))} /></label>
        <div className="lab-sample-copy">
          <button type="button" onClick={() => onSelect(sample)}><Pip tone={sample.label === "real" ? "ok" : "miss"} label={sample.label === "real" ? "真实来源对照" : "生成 / 篡改"} />{sample.title}</button>
          <small>{sample.scene} · {sample.width} × {sample.height} · {(sample.bytes / 1024 / 1024).toFixed(1)} MB</small>
          <small>{sample.repository}{DEMO_IDS.includes(sample.id) && " · 双模型实测"}</small>
        </div>
        <div className="lab-sample-footer"><button type="button" className="btn sm" onClick={() => onAnalyze(sample)} aria-label={`直接检测 ${sample.title}`}>检测</button><a className="icon-button" href={sample.source_repository || sample.source} target="_blank" rel="noreferrer" title="查看来源" aria-label={`查看来源 ${sample.title}`}><ArrowUpRight /></a></div>
      </article>)}
    </div> : <Nil title="没有匹配的样本" />}
    <footer className="ev-pager"><button type="button" className="icon-button" aria-label="上一页样本" title="上一页" disabled={pageIndex === 0} onClick={() => setPage(pageIndex - 1)}><ChevronLeft /></button><span>第 {pageIndex + 1} / {Math.max(1, Math.ceil(filtered.length / perPage))} 页</span><button type="button" className="icon-button" aria-label="下一页样本" title="下一页" disabled={(pageIndex + 1) * perPage >= filtered.length} onClick={() => setPage(pageIndex + 1)}><ChevronRight /></button></footer>
    {selected.length > 0 && <div className="lab-basket"><span>已选 {selected.length} 份</span><button type="button" className="btn glass sm" onClick={() => setSelected([])}>取消</button><button type="button" className="button-primary" onClick={() => { onQueue(CATALOG.filter((s) => selected.includes(s.id))); setSelected([]); }}><Plus />加入队列（{selected.length}）</button></div>}
  </section>;
}
