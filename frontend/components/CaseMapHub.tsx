"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { ArrowRight, RefreshCw, Search, X } from "lucide-react";
import { api, type AICaseMapCase, type AICaseMapCatalog, type AICaseMapLiveUpdates } from "@/lib/api";
import { geographyLayout, progressTone, ringPath, type CaseMapRegionScope, type Position } from "@/components/case-map/geometry";
import { Nil, Pip, Title } from "@/components/ui/Display";

type Outlines = Record<CaseMapRegionScope, { land: Position[][]; line: Position[][] }>;

// view 是轮廓在 1000×620 画布上的取景框；中国那块往下留出南海
const REGIONS: Array<{ scope: CaseMapRegionScope; route: string; title: string; codes: string[]; unit: string; block: string; view: string }> = [
  { scope: "CN", route: "/ai-case-map/china", title: "中国", codes: ["CN"], unit: "个省市", block: "block-ok", view: "84 14 832 860" },
  { scope: "US", route: "/ai-case-map/united-states", title: "美国", codes: ["US"], unit: "个州", block: "block-near", view: "34 80 932 520" },
  { scope: "EUROPE", route: "/ai-case-map/europe", title: "欧洲", codes: ["UK", "DE", "EU"], unit: "个国家", block: "block-miss", view: "170 60 660 560" },
];

function regionFor(item: AICaseMapCase) {
  return REGIONS.find((region) => region.codes.includes(item.region));
}

function caseLink(item: AICaseMapCase) {
  return `${regionFor(item)!.route}?case=${encodeURIComponent(item.id)}`;
}

/** 色块里的地图剪影，案例点落在真实位置上。 */
function Silhouette({ scope, view, outlines, cases }: { scope: CaseMapRegionScope; view: string; outlines: Outlines | null; cases: AICaseMapCase[] }) {
  const land = useMemo(() => outlines?.[scope].land.map((ring) => ringPath(ring, scope)).join("") || "", [outlines, scope]);
  const line = useMemo(() => outlines?.[scope].line.map((ring) => ringPath(ring, scope)).join("") || "", [outlines, scope]);
  const points = useMemo(() => geographyLayout(scope, cases).points, [cases, scope]);
  return <svg viewBox={view} aria-hidden="true">
    {land && <g className="atlas-land"><path d={land} />{line && <path d={line} />}</g>}
    {points.map((point, index) => <circle key={cases[index].id} cx={point.x} cy={point.y} r="9" style={{ "--i": index } as CSSProperties} />)}
  </svg>;
}

export function CaseMapHub() {
  const [catalog, setCatalog] = useState<AICaseMapCatalog | null>(null);
  const [live, setLive] = useState<AICaseMapLiveUpdates | null>(null);
  const [outlines, setOutlines] = useState<Outlines | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    // 剪影只是陪衬，取不到就留纯色块
    fetch("/maps/outlines.json").then((response) => response.ok ? response.json() : null).then((data) => { if (active) setOutlines(data); }).catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    const sources = api<AICaseMapCatalog>("/flagship/ai-case-map", { signal })
      .then((data) => { if (!signal.aborted) setCatalog(data); });
    const updates = api<AICaseMapLiveUpdates>("/flagship/ai-case-map/updates", { signal })
      .then((data) => { if (!signal.aborted) setLive(data); });
    Promise.allSettled([sources, updates]).then(([base, feed]) => {
      if (signal.aborted) return;
      if (base.status === "rejected") setError("案例目录读取失败");
      else if (feed.status === "rejected") { setLive(null); setError("同步失败，当前为内置资料"); }
      setLoading(false);
    });
    return () => controller.abort();
  }, [reload]);

  const cases = useMemo(() => (catalog?.cases ?? []).filter(regionFor), [catalog]);
  const byRegion = useMemo(() => REGIONS.map((region) => cases.filter((item) => region.codes.includes(item.region))), [cases]);
  const updates = (live?.items?.length ? live.items : catalog?.updates ?? [])
    .flatMap((update) => {
      const item = cases.find((entry) => entry.id === update.case_id);
      return item ? [{ item, update }] : [];
    }).sort((a, b) => b.update.date.localeCompare(a.update.date));
  const keywords = query.normalize("NFKC").trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = keywords.length ? cases.filter((item) => {
    const text = [item.title, item.short_title, item.case_number, item.court, item.city, item.admin_name, item.jurisdiction,
      regionFor(item)?.title, item.topic_label, item.technology, item.question, item.holding].join(" ").normalize("NFKC").toLowerCase();
    return keywords.every((word) => text.includes(word));
  }) : [];
  const rows = keywords.length ? matches.map((item) => ({ item, title: item.title, date: item.updated_at }))
    : updates.slice(0, 8).map(({ item, update }) => ({ item, title: update.title, date: update.date }));

  return <div className="atlas">
    <header className="page-heading">
      <Title>AI 法律案例地图</Title>
      <div className="acts">
        <span className="atlas-status" role="status">{error ? <><Pip tone="miss" />{error}</> : catalog ? `${catalog.summary.case_count} 个案例，${catalog.summary.source_count} 项来源` : "正在读取案例"}</span>
        <button type="button" disabled={loading} className="btn quiet" onClick={() => setReload((value) => value + 1)}>
          <RefreshCw className={loading ? "animate-spin" : ""} />{loading ? "同步中" : "同步资料"}
        </button>
      </div>
    </header>

    <div className="find atlas-search">
      <Search />
      <input type="search" value={query} aria-label="检索全部司法区域" placeholder="搜案名、案号、法院或争点" onChange={(event) => setQuery(event.target.value)} />
      {query && <button type="button" className="icon-button" aria-label="清空搜索" onClick={() => setQuery("")}><X /></button>}
    </div>

    {!keywords.length && <section className="atlas-regions" aria-label="选择案例地图区域">
      {REGIONS.map((region, index) => {
        const items = byRegion[index];
        return <Link key={region.route} href={region.route} className={region.block} data-scope={region.scope} style={{ "--i": index } as CSSProperties}>
          <Silhouette scope={region.scope} view={region.view} outlines={outlines} cases={items} />
          <h2>{region.title}</h2>
          <p><b>{catalog ? items.length : "—"}</b> 个案例</p>
          <small>{catalog && `分布在 ${new Set(items.map((item) => item.admin_code)).size} ${region.unit}`}</small>
          <span aria-hidden="true"><ArrowRight /></span>
        </Link>;
      })}
    </section>}

    <section className="atlas-results" aria-label="案例列表">
      <h2 aria-live="polite">{keywords.length ? (matches.length ? `找到 ${matches.length} 个案例` : "没找到") : "近期更新"}</h2>
      {rows.length ? <div className="card">{rows.map(({ item, title, date }, index) => <Link key={`${item.id}-${index}`} href={caseLink(item)}>
        <Pip tone={progressTone(item.status_code)} />
        <div><strong>{title}</strong><small>{item.city} · {item.court}</small></div>
        <span className="chip">{item.topic_label}</span>
        <time>{date.slice(0, 10)}</time><ArrowRight />
      </Link>)}</div>
        : <Nil title={loading ? "正在读取案例" : keywords.length ? "没有匹配的案例" : "还没有更新"}>
          {keywords.length > 0 && <button type="button" className="button-secondary" onClick={() => setQuery("")}>清空搜索</button>}
        </Nil>}
    </section>
  </div>;
}
