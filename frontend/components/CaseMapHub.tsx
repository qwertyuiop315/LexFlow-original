"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Globe2, RefreshCw, Search, X } from "lucide-react";
import { api, type AICaseMapCase, type AICaseMapCatalog, type AICaseMapLiveUpdates } from "@/lib/api";

const REGIONS = [
  { route: "/ai-case-map/china", title: "中国", english: "CHINA", codes: ["CN"] },
  { route: "/ai-case-map/united-states", title: "美国", english: "UNITED STATES", codes: ["US"] },
  { route: "/ai-case-map/europe", title: "欧洲", english: "EUROPE", codes: ["UK", "DE", "EU"] },
];

function regionFor(item: AICaseMapCase) {
  return REGIONS.find(region => region.codes.includes(item.region));
}

function caseLink(item: AICaseMapCase) {
  return regionFor(item)!.route + "?case=" + encodeURIComponent(item.id);
}

export function CaseMapHub() {
  const [catalog, setCatalog] = useState<AICaseMapCatalog | null>(null);
  const [live, setLive] = useState<AICaseMapLiveUpdates | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [query, setQuery] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    const sources = api<AICaseMapCatalog>("/flagship/ai-case-map", { signal })
      .then(data => { if (!signal.aborted) setCatalog(data); });
    const updates = api<AICaseMapLiveUpdates>("/flagship/ai-case-map/updates", { signal })
      .then(data => { if (!signal.aborted) setLive(data); });
    Promise.allSettled([sources, updates]).then(([base, feed]) => {
      if (signal.aborted) return;
      if (base.status === "rejected") setError("案例目录读取失败");
      else if (feed.status === "rejected") { setLive(null); setError("同步失败，当前为内置资料"); }
      setLoading(false);
    });
    return () => controller.abort();
  }, [reload]);

  const cases = (catalog?.cases ?? []).filter(regionFor);
  const updates = (live?.items?.length ? live.items : catalog?.updates ?? [])
    .flatMap(update => {
      const item = cases.find(entry => entry.id === update.case_id);
      return item ? [{ item, update }] : [];
    }).sort((a,b) => b.update.date.localeCompare(a.update.date));
  const keywords = query.normalize("NFKC").trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = keywords.length ? cases.filter(item => {
    const text = [item.title, item.short_title, item.case_number, item.court, item.city, item.admin_name, item.jurisdiction,
      regionFor(item)?.title, item.topic_label, item.technology, item.question, item.holding].join(" ").normalize("NFKC").toLowerCase();
    return keywords.every(word => text.includes(word));
  }) : [];
  return <div className="case-map-hub atlas">
    <header className="atlas-top">
      <div><h1>AI 法律案例地图</h1><span role="status">{error || (catalog ? `${catalog.summary.case_count} 个案例 · ${catalog.summary.source_count} 项来源` : "正在读取案例")}</span></div>
      <button type="button" disabled={loading} className="button-secondary" onClick={() => setReload(n => n + 1)}>
        <RefreshCw size={15} className={loading ? "animate-spin" : ""}/>{loading ? "同步中" : "同步资料"}
      </button>
    </header>
    <div className="atlas-search">
      <Search size={18} />
      <input type="search" value={query} aria-label="检索全部司法区域" placeholder="搜索案名、案号、法院或争点" onChange={event => setQuery(event.target.value)} />
      {query && <button type="button" aria-label="清空搜索" onClick={() => setQuery("")}><X size={17} /></button>}
    </div>
    {!keywords.length && <section className="atlas-regions" aria-label="选择案例地图区域">
      {REGIONS.map(region => {
        const items = cases.filter(item => region.codes.includes(item.region));
        return <Link key={region.route} href={region.route}>
          <Globe2 size={134} strokeWidth={.47} aria-hidden="true"/>
          <small>{region.english}</small><h2>{region.title}</h2>
          <span>{catalog ? `${items.length} 个案例 · ${new Set(items.map(item => item.admin_code)).size} 个区域` : "—"}<ArrowRight size={18} /></span>
        </Link>;
      })}
    </section>}
    <section className="atlas-results" aria-label="案例列表">
      <h2 aria-live="polite">{keywords.length ? `检索结果 · ${matches.length}` : "近期更新"}</h2>
      {(keywords.length ? matches.map(item => ({ item, title: item.title, date: item.updated_at }))
        : updates.slice(0, 8).map(({item,update}) => ({item,title:update.title,date:update.date})))
        .map(({ item, title, date }, index) => <Link key={`${item.id}-${index}`} href={caseLink(item)}>
          <time>{date.slice(0,10)}</time>
          <div><strong>{title}</strong><small>{item.city} · {item.court}</small></div>
          <span>{item.topic_label}</span><ArrowRight size={16}/>
        </Link>)}
      {!(keywords.length ? matches : updates).length && <p role="status">{loading ? "正在读取…" : keywords.length ? "没有匹配的案例" : "暂无更新"}</p>}
    </section>
  </div>;
}
