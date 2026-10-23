"use client";

import { Search, Upload, FolderOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { CATALOG } from "@/lib/aigc-catalog";
import type { Source } from "@/lib/aigc-analysis";

export function AIGCSourceRail({ source, disabled, onSelect, onUpload }: {
  source: Source; disabled: boolean; onSelect: (source: Source) => void; onUpload: () => void;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const container = list.current;
    const selected = container?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!container || !selected) return;
    const parent = container.getBoundingClientRect(), child = selected.getBoundingClientRect();
    container.scrollTo({ top: container.scrollTop + child.top - parent.top, left: container.scrollLeft + child.left - parent.left, behavior: "instant" });
  }, [source.id]);
  const rows = CATALOG.filter((s) => (filter === "all" || s.label === filter)
    && `${s.title} ${s.family} ${s.scene} ${s.id}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <aside className="forensic-source-rail" aria-label="检验素材目录">
    <header><FolderOpen size={16} /><h2>检验素材</h2><span>{CATALOG.length}</span></header>
    <button className="forensic-upload" onClick={onUpload} disabled={disabled}><Upload size={15} />上传视频或图片</button>
    <label className="forensic-source-search"><Search size={14} /><input aria-label="搜索检验素材" placeholder="搜索素材" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
    <div className="forensic-source-filter" role="group" aria-label="素材来源类别">
      {[["all", "全部"], ["fake", "生成"], ["real", "真实"]].map(([id, name]) => <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{name}</button>)}
    </div>
    <div className="forensic-source-list" ref={list}>
      {source.repository === "本地上传" && <div className="forensic-uploaded"><Upload size={14} /><span>{source.title}</span></div>}
      {rows.map((item) => <button key={item.id} disabled={disabled} aria-label={`检验素材 ${item.title}`} aria-pressed={source.id === item.id} onClick={() => onSelect(item)}>
        <img src={item.poster} alt="" loading="lazy" /><span><strong>{item.title}</strong><small>{item.kind === "image" ? "图片" : "视频"} · {item.scene}</small></span>
      </button>)}
      {!rows.length && <p className="forensic-no-match">未找到匹配素材</p>}
    </div>
    <footer><span>{rows.length} 份素材</span><span>来源标签，非模型结论</span></footer>
  </aside>;
}
