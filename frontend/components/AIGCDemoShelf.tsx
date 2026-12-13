"use client";

import { ChevronLeft, ChevronRight, Play, Check, LoaderCircle } from "lucide-react";
import { useState } from "react";
import { CATALOG_BY_ID, DEMO_CURATED_IDS, DEMO_REAL_IDS } from "@/lib/aigc-catalog";
import type { Source } from "@/lib/aigc-analysis";

export function AIGCDemoShelf({ active, running, completed, disabled, onAnalyze }: {
  active: string; running: boolean; completed: boolean; disabled: boolean; onAnalyze: (source: Source) => void;
}) {
  const [group, setGroup] = useState<"generated" | "real">("generated");
  const [page, setPage] = useState(0);
  const ids = group === "generated" ? DEMO_CURATED_IDS : DEMO_REAL_IDS;
  const pages = Math.ceil(ids.length / 3);
  return <section className="demo-shelf" aria-label="公开样本">
    <header className="demo-shelf-heading"><h2>公开样本 <small>{DEMO_CURATED_IDS.length + DEMO_REAL_IDS.length}</small></h2>
      <div className="demo-shelf-filters" role="group" aria-label="公开样本分组">
        <button aria-pressed={group === "generated"} onClick={() => { setGroup("generated"); setPage(0); }}>AI 生成</button>
        <button aria-pressed={group === "real"} onClick={() => { setGroup("real"); setPage(0); }}>真实对照</button>
      </div>
      <span className="demo-shelf-method">双模型 · 12 帧</span>
      <div className="demo-shelf-pager"><button aria-label="上一组公开样本" disabled={!page} onClick={() => setPage(page - 1)}><ChevronLeft size={15} /></button><span>{page + 1} / {pages}</span><button aria-label="下一组公开样本" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}><ChevronRight size={15} /></button></div>
    </header>
    <div className="demo-shelf-grid">{ids.slice(page * 3, page * 3 + 3).map(id => {
      const source = CATALOG_BY_ID.get(id);
      if (!source) return null;
      return <button key={id} className="demo-shelf-card" disabled={disabled} data-selected={active === id} onClick={() => onAnalyze(source)} aria-label={`检测公开样本 ${source.title}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={source.poster} alt="" loading="lazy" />
        <span><strong>{source.title}</strong><small>{source.scene} · {group === "generated" ? source.family : "真实来源"}</small></span>
        <i>{active === id && running ? <LoaderCircle size={16} className="animate-spin" /> : active === id && completed ? <Check size={16} /> : <Play size={16} />}</i>
      </button>;
    })}</div>
  </section>;
}
