"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { ArrowLeft, ArrowRight, ArrowUpRight, Check, Copy, Plus, RefreshCw, Scale, Search, X } from "lucide-react";
import {
  api,
  type AICaseMapCase,
  type AICaseMapCatalog,
  type AICaseMapLiveUpdates,
  type AICaseMapRelation,
  type AICaseMapUpdate,
} from "@/lib/api";
import { RegionalAdminMap, displayAdminName, type CaseMapDisplayMode, type CaseMapRegionScope } from "@/components/RegionalAdminMap";
import { CASE_PROGRESS, progressTone } from "@/components/case-map/geometry";
import { Count, Nil, Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";

const REGION_CONFIG: Record<CaseMapRegionScope, { title: string; regions: Set<string>; unit: string }> = {
  CN: { title: "中国 AI 法律案例地图", regions: new Set(["CN"]), unit: "个省市" },
  US: { title: "美国 AI 法律案例地图", regions: new Set(["US"]), unit: "个州" },
  EUROPE: { title: "欧洲 AI 法律案例地图", regions: new Set(["UK", "DE", "EU"]), unit: "个国家" },
};

const UPDATE_KINDS: Record<AICaseMapUpdate["kind"], string> = { regulatory: "监管", procedure: "程序", analysis: "解析", holding: "裁判", evidence: "取证" };

// Minimum cases to run a meaningful side-by-side; hard cap to keep the table
// readable on a desktop research view.
const MIN_COMPARE = 2;
const MAX_COMPARE = 4;

// Each comparison row is bound to a real catalog field. Dimensions without a
// dedicated source field (支持或不利立场 / 可区分点) are derived transparently and
// fall back to an honest "没有这项记录" placeholder rather than inventing content.
type CompareDimensionKey = "facts" | "status" | "question" | "holding" | "position" | "distinguish";
const COMPARE_DIMENSIONS: Array<{ key: CompareDimensionKey; label: string; source: string }> = [
  { key: "facts", label: "事实", source: "已核事实" },
  { key: "status", label: "程序状态", source: "程序进展" },
  { key: "question", label: "争点", source: "核心问题" },
  { key: "holding", label: "规则", source: "裁判与规则要点" },
  { key: "position", label: "支持或不利立场", source: "实务解析" },
  { key: "distinguish", label: "可区分点", source: "案例对比关系" },
];

// Human-readable labels for the relation types shipped by the catalog, so the
// 可区分点 column reflects the real recorded relationship instead of guessing.
const RELATION_TYPE_LABELS: Record<AICaseMapRelation["type"], string> = {
  contrast: "对比区分",
  same_issue: "同类争点",
  same_technology: "同类技术",
  regulatory: "监管衔接",
  jurisdiction: "跨法域",
};

type CompareCell =
  | { kind: "text"; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "empty" };

// Every value is pulled straight from a catalog field; when the field is empty
// we return `empty` so the UI can show an honest placeholder rather than an
// invented holding, issue or position.
function compareCell(
  dimension: CompareDimensionKey,
  item: AICaseMapCase,
  others: AICaseMapCase[],
  relations: AICaseMapRelation[],
): CompareCell {
  switch (dimension) {
    case "facts":
      return item.facts?.length ? { kind: "list", items: item.facts } : { kind: "empty" };
    case "status":
      return item.status
        ? { kind: "text", text: `${item.status} · ${item.filed_year} 年立案 · ${item.court}` }
        : { kind: "empty" };
    case "question":
      return item.question ? { kind: "text", text: item.question } : { kind: "empty" };
    case "holding":
      return item.holding ? { kind: "text", text: item.holding } : { kind: "empty" };
    case "position":
      return item.analysis ? { kind: "text", text: item.analysis } : { kind: "empty" };
    case "distinguish": {
      const otherIds = new Set(others.map((entry) => entry.id));
      const items = relations
        .filter((relation) =>
          (relation.source === item.id && otherIds.has(relation.target))
          || (relation.target === item.id && otherIds.has(relation.source)))
        .map((relation) => {
          const counterpartId = relation.source === item.id ? relation.target : relation.source;
          const counterpart = others.find((entry) => entry.id === counterpartId);
          if (!counterpart) return "";
          return `与「${counterpart.short_title}」：${relation.label}（${RELATION_TYPE_LABELS[relation.type]}）`;
        })
        .filter(Boolean);
      return items.length ? { kind: "list", items } : { kind: "empty" };
    }
    default:
      return { kind: "empty" };
  }
}

// Selected case ids travel through the URL as a comma-separated list; parsing
// keeps them unique and capped so a hand-edited link cannot exceed the limit.
function parseCompareParam(raw: string | null): string[] {
  if (!raw) return [];
  const seen = new Set<string>();
  for (const token of raw.split(",")) {
    const id = token.trim();
    if (id && !seen.has(id)) seen.add(id);
    if (seen.size >= MAX_COMPARE) break;
  }
  return Array.from(seen);
}

function formatClock(value: string) {
  return value ? new Date(value).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
}

function caseMatches(
  item: AICaseMapCase,
  query: string,
  topic: string,
  status: string,
  adminCode: string,
) {
  const normalized = query.trim().toLowerCase();
  const haystack = `${item.title} ${item.short_title} ${item.court} ${item.city} ${item.admin_name} ${item.technology} ${item.holding}`.toLowerCase();
  return (!normalized || haystack.includes(normalized))
    && (topic === "all" || item.topic === topic)
    && (status === "all" || item.status_code === status)
    && (!adminCode || item.admin_code === adminCode || item.admin_name === adminCode);
}

export function CaseMapExplorer({ scope }: { scope: CaseMapRegionScope }) {
  // useSearchParams needs a Suspense boundary during Next 15 prerendering.
  return (
    <Suspense fallback={<LoadingState label="正在加载地图" />}>
      <CaseMapExplorerInner scope={scope} />
    </Suspense>
  );
}

function CaseMapExplorerInner({ scope }: { scope: CaseMapRegionScope }) {
  const config = REGION_CONFIG[scope];
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const [catalog, setCatalog] = useState<AICaseMapCatalog | null>(null);
  const [live, setLive] = useState<AICaseMapLiveUpdates | null>(null);
  const [liveItems, setLiveItems] = useState<AICaseMapUpdate[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<CaseMapDisplayMode>("geography");
  // Filters + compare selection initialise from the URL so a copied link
  // reproduces the exact research view; local state stays the source of truth
  // for rendering and is mirrored back to the URL on change.
  const [query, setQuery] = useState(() => searchParams.get("q") ?? "");
  const [topic, setTopic] = useState(() => searchParams.get("topic") ?? "all");
  const [status, setStatus] = useState(() => searchParams.get("status") ?? "all");
  const [selectedAdmin, setSelectedAdmin] = useState(() => searchParams.get("admin") ?? "");
  const [selectedAdminName, setSelectedAdminName] = useState(() => searchParams.get("adminName") ?? "");
  const [selectedId, setSelectedId] = useState(() => searchParams.get("case") ?? "");
  const focusDossier = useRef(Boolean(searchParams.get("case")));
  const [compareIds, setCompareIds] = useState<string[]>(() => parseCompareParam(searchParams.get("compare")));
  const [compareOpen, setCompareOpen] = useState(false);
  const [linkCopied, setLinkCopied] = useState(false);
  const compareButtonRef = useRef<HTMLButtonElement | null>(null);
  const modalRef = useRef<HTMLDivElement | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  async function loadCatalog() {
    setLoading(true);
    setError("");
    try {
      const payload = await api<AICaseMapCatalog>("/flagship/ai-case-map");
      const first = payload.cases.find((item) => config.regions.has(item.region));
      setCatalog(payload);
      setSelectedId((current) => current || first?.id || "");
    } catch {
      setError("案例地图资料暂时无法读取，请确认本地服务已启动。");
    } finally {
      setLoading(false);
    }
  }

  async function syncUpdates(force = false, incremental = false) {
    setSyncing(true);
    try {
      const queryString = new URLSearchParams({ region: scope });
      if (force) queryString.set("refresh", "true");
      if (incremental && live?.cursor) queryString.set("after", live.cursor);
      const payload = await api<AICaseMapLiveUpdates>(`/flagship/ai-case-map/updates?${queryString}`);
      if (!Array.isArray(payload.items)) return;
      setLive(payload);
      if (incremental) {
        setLiveItems((current) => {
          const merged = new Map(current.map((item) => [item.id, item]));
          payload.items.forEach((item) => merged.set(item.id, item));
          return Array.from(merged.values()).sort((left, right) => right.date.localeCompare(left.date));
        });
      } else {
        setLiveItems(payload.items);
      }
    } catch {
      setLive((current) => current ? {
        ...current,
        sources: current.sources.map((item) => ({ ...item, status: "degraded" as const })),
      } : null);
    } finally {
      setSyncing(false);
    }
  }

  useEffect(() => {
    void loadCatalog();
    void syncUpdates();
    // The scope is immutable for each route; no cross-route state is reused.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  useEffect(() => {
    if (process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET === "vercel") return;
    const seconds = live?.poll_after_seconds || 15;
    const timer = window.setInterval(() => { void syncUpdates(false, true); }, seconds * 1000);
    return () => window.clearInterval(timer);
    // Cursor changes should not recreate the interval.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live?.poll_after_seconds, scope]);

  const regionCases = useMemo(
    () => catalog?.cases.filter((item) => config.regions.has(item.region)) ?? [],
    [catalog, config.regions],
  );
  const visibleCases = useMemo(
    () => regionCases.filter((item) => caseMatches(item, query, topic, status, selectedAdmin)),
    [regionCases, query, topic, status, selectedAdmin],
  );
  const selectedCase = visibleCases.find((item) => item.id === selectedId)
    ?? visibleCases[0];
  const activeCaseId = selectedCase?.id ?? "";
  useEffect(() => {
    if (!focusDossier.current || !activeCaseId) return;
    const frame = requestAnimationFrame(() => {
      const dossier = document.getElementById("dossier");
      dossier?.focus({ preventScroll: true });
      dossier?.scrollIntoView({ block: "nearest", behavior: "instant" });
      focusDossier.current = false;
    });
    return () => cancelAnimationFrame(frame);
  }, [activeCaseId]);
  const regionIds = useMemo(() => new Set(regionCases.map((item) => item.id)), [regionCases]);
  const regionRelations = useMemo(
    () => catalog?.relations.filter((item) => regionIds.has(item.source) && regionIds.has(item.target)) ?? [],
    [catalog, regionIds],
  );
  const relatedCases = useMemo(() => {
    if (!selectedCase) return [];
    return regionRelations
      .filter((item) => item.source === selectedCase.id || item.target === selectedCase.id)
      .map((relation) => ({
        relation,
        case: regionCases.find((item) => item.id === (
          relation.source === selectedCase.id ? relation.target : relation.source
        )),
      }))
      .filter((item): item is typeof item & { case: AICaseMapCase } => Boolean(item.case));
  }, [regionCases, regionRelations, selectedCase]);
  const activeTopics = useMemo(
    () => catalog?.topics.filter((item) => regionCases.some((caseItem) => caseItem.topic === item.code)) ?? [],
    [catalog, regionCases],
  );
  const displayedUpdates = useMemo(() => {
    const updates = liveItems.length
      ? liveItems
      : catalog?.updates.filter((item) => regionIds.has(item.case_id)) ?? [];
    return selectedId && activeCaseId
      ? updates.filter((item) => item.case_id === activeCaseId)
      : updates;
  }, [activeCaseId, catalog, liveItems, regionIds, selectedId]);
  const liveStatus = live?.sources.some((item) => item.status === "degraded")
    ? "degraded"
    : live?.sources.some((item) => item.status === "online")
      ? "online"
      : "checking";

  // Compare selection is scoped to the current region and preserves the order
  // the user picked. Ids that no longer resolve (stale link) are dropped.
  const compareCases = useMemo(
    () => compareIds
      .map((id) => regionCases.find((item) => item.id === id))
      .filter((item): item is AICaseMapCase => Boolean(item)),
    [compareIds, regionCases],
  );
  const canCompare = compareCases.length >= MIN_COMPARE;

  // Mirror filters + compare selection into the URL query string (replace, not
  // push) so back/forward stays clean and copied links reproduce the view.
  useEffect(() => {
    const params = new URLSearchParams(searchParams.toString());
    const apply = (key: string, value: string, empty: string) => {
      if (!value || value === empty) params.delete(key);
      else params.set(key, value);
    };
    apply("q", query.trim(), "");
    apply("topic", topic, "all");
    apply("status", status, "all");
    apply("admin", selectedAdmin, "");
    apply("adminName", selectedAdmin ? selectedAdminName : "", "");
    apply("compare", compareIds.join(","), "");
    if (catalog) apply("case", selectedId ? activeCaseId : "", "");
    const next = params.toString();
    const current = searchParams.toString();
    if (next !== current) {
      router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
    }
    // searchParams is intentionally excluded: this effect writes the URL from
    // state, it does not react to external URL edits after mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, topic, status, selectedAdmin, selectedAdminName, compareIds, pathname, router, catalog, selectedId, activeCaseId]);

  const compareStale = compareIds.length > compareCases.length;

  const isCompared = useCallback((id: string) => compareIds.includes(id), [compareIds]);

  const toggleCompare = useCallback((id: string) => {
    setCompareIds((current) => {
      if (current.includes(id)) return current.filter((entry) => entry !== id);
      if (current.length >= MAX_COMPARE) return current;
      return [...current, id];
    });
  }, []);

  const clearCompare = useCallback(() => {
    setCompareIds([]);
    setCompareOpen(false);
  }, []);

  const openCompare = useCallback(() => {
    returnFocusRef.current = (document.activeElement as HTMLElement) ?? compareButtonRef.current;
    setCompareOpen(true);
  }, []);

  const closeCompare = useCallback(() => {
    setCompareOpen(false);
    // Return focus to whatever opened the modal for keyboard continuity.
    window.requestAnimationFrame(() => {
      (returnFocusRef.current ?? compareButtonRef.current)?.focus();
    });
  }, []);

  async function copyShareLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setLinkCopied(true);
      window.setTimeout(() => setLinkCopied(false), 2200);
    } catch {
      setLinkCopied(false);
    }
  }

  // Focus the dialog when it opens and trap Tab within it; Escape closes.
  useEffect(() => {
    if (!compareOpen) return;
    const node = modalRef.current;
    if (!node) return;
    const focusables = () => Array.from(
      node.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])',
      ),
    ).filter((element) => element.offsetParent !== null || element === document.activeElement);
    (focusables()[0] ?? node).focus();
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeCompare();
        return;
      }
      if (event.key !== "Tab") return;
      const items = focusables();
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    node.addEventListener("keydown", handleKeyDown);
    return () => node.removeEventListener("keydown", handleKeyDown);
  }, [compareOpen, closeCompare]);

  function clearFilters() {
    setQuery("");
    setTopic("all");
    setStatus("all");
    setSelectedAdmin("");
    setSelectedAdminName("");
  }

  const filtered = !!query.trim() || topic !== "all" || status !== "all" || !!selectedAdmin;
  const selectedIndex = visibleCases.findIndex((item) => item.id === activeCaseId);
  const step = (move: number) => setSelectedId(visibleCases[(selectedIndex + move + visibleCases.length) % visibleCases.length].id);
  // 图例的数字按其余筛选条件统计，点哪个就只看哪个
  const byProgress = regionCases.filter((item) => caseMatches(item, query, topic, "all", selectedAdmin));
  const source = selectedCase && Array.from(new Set([selectedCase.admin_name, selectedCase.city, selectedCase.court].filter(Boolean))).join(" · ");

  return (
    <div className="case-map-page" data-compare={compareIds.length > 0}>
      <header className="page-heading">
        <Title>{config.title}</Title>
        <div className="acts">
          <label className="find case-map-search">
            <Search />
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="案例、城市、法院" aria-label="搜索区域案例地图" />
          </label>
          <select className="pick" aria-label="争点类型" value={topic} onChange={(event) => setTopic(event.target.value)}>
            <option value="all">全部争点</option>
            {activeTopics.map((item) => <option key={item.code} value={item.code}>{item.label}</option>)}
          </select>
          <Seg label="地图视图" value={mode} onChange={setMode} options={[{ value: "geography", label: "行政区划" }, { value: "relations", label: "争点关系" }]} />
        </div>
      </header>

      <div className="case-map-layout">
        <section className="case-map-card card" aria-label="案例地图">
          <div className="case-map-filters">
            <strong><b><Count value={catalog ? visibleCases.length : null} /></b> 个案例</strong>
            <div className="case-map-progress" role="group" aria-label="程序进展">
              {CASE_PROGRESS.map((item) => {
                const count = byProgress.filter((entry) => entry.status_code === item.code).length;
                const on = status === item.code;
                return <button key={item.code} type="button" aria-pressed={on} disabled={!on && !count} onClick={() => setStatus(on ? "all" : item.code)}>
                  <Pip tone={item.tone} />{item.label}<small>{count}</small>
                </button>;
              })}
            </div>
            {selectedAdmin && <button type="button" className="active-admin-filter chip ink" aria-label={`取消只看 ${displayAdminName(selectedAdminName, scope)}`} onClick={() => { setSelectedAdmin(""); setSelectedAdminName(""); }}>{selectedAdminName}<span>×</span></button>}
            {filtered && <button type="button" className="btn quiet sm" onClick={clearFilters}>重置</button>}
          </div>
          <div className="case-map-canvas" data-view={mode}>
            {catalog ? <RegionalAdminMap
              scope={scope}
              mode={mode}
              cases={visibleCases}
              relations={regionRelations}
              selectedId={activeCaseId}
              selectedAdmin={selectedAdmin}
              onSelectCase={setSelectedId}
              onSelectAdmin={(code, name) => { setSelectedAdmin(code); setSelectedAdminName(name); }}
            /> : <div className="map-feedback">{error ? <ErrorState message={error} onRetry={() => void loadCatalog()} /> : <LoadingState label="正在读取案例" />}</div>}
          </div>
        </section>

        <aside className="case-map-detail" id="dossier" tabIndex={-1} aria-live="polite">
          {selectedCase ? <div className="case-sheet" key={selectedCase.id}>
            <div className="case-sheet-bar">
              <span className={`chip ${progressTone(selectedCase.status_code)}`}>{selectedCase.status}</span>
              <button type="button" className="btn sm" aria-pressed={isCompared(selectedCase.id)}
                disabled={!isCompared(selectedCase.id) && compareIds.length >= MAX_COMPARE} onClick={() => toggleCompare(selectedCase.id)}>
                {isCompared(selectedCase.id) ? <Check /> : <Plus />}
                {isCompared(selectedCase.id) ? "已加入对比" : compareIds.length >= MAX_COMPARE ? `最多对比 ${MAX_COMPARE} 个` : "加入对比"}
              </button>
              {visibleCases.length > 1 && <nav aria-label="切换案例">
                <button type="button" className="icon-button" aria-label="上一个案例" onClick={() => step(-1)}><ArrowLeft /></button>
                <span>{selectedIndex + 1} / {visibleCases.length}</span>
                <button type="button" className="icon-button" aria-label="下一个案例" onClick={() => step(1)}><ArrowRight /></button>
              </nav>}
            </div>
            <h2>{selectedCase.title}</h2>
            <p className="case-sheet-court">{source}{selectedCase.case_number && <><br />{selectedCase.case_number}</>}</p>
            <p className="case-sheet-tags"><span className="chip">{selectedCase.topic_label}</span><span className="chip">{selectedCase.technology}</span><span className="chip">{selectedCase.source_count} 项来源</span></p>
            <section className="case-sheet-lead"><h3>裁判与规则要点</h3><p>{selectedCase.holding}</p></section>
            <section><h3>核心问题</h3><p>{selectedCase.question}</p></section>
            <section><h3>公开事实</h3><ol>{selectedCase.facts.map((fact) => <li key={fact}>{fact}</li>)}</ol></section>
            <section className="note"><h3>实务解析</h3><p>{selectedCase.analysis}</p></section>
            {!!relatedCases.length && <section className="case-sheet-related"><h3>有关联的案例</h3>
              {relatedCases.map((item) => <button key={`${item.case.id}-${item.relation.label}`} type="button" onClick={() => setSelectedId(item.case.id)}>
                <Pip tone={progressTone(item.case.status_code)} /><strong>{item.case.short_title}</strong><small>{item.relation.label}</small><ArrowRight />
              </button>)}
            </section>}
            <footer className="acts">
              {selectedCase.legal_reference_id && <>
                <Link className="button-primary" href={`/cases?reference=${selectedCase.legal_reference_id}`}>案件研读与取证</Link>
                <Link className="button-secondary" href={`/legal-docs?reference=${selectedCase.legal_reference_id}`}>起草文书</Link>
              </>}
              <a className="button-secondary" href={selectedCase.source_url} target="_blank" rel="noreferrer">官方来源<ArrowUpRight /></a>
            </footer>
          </div> : catalog ? <Nil title="没有符合条件的案例"><button type="button" className="button-secondary" onClick={clearFilters}>清除筛选</button></Nil> : null}
        </aside>
      </div>

      <section className="case-updates" aria-labelledby="case-updates-title">
        <div className="section-header">
          <h2 id="case-updates-title">{selectedId && selectedCase ? `${selectedCase.short_title}的更新` : "区域全部更新"}</h2>
          <div className="acts">
            <span className="case-sync"><Pip tone={liveStatus === "online" ? "ok" : liveStatus === "degraded" ? "miss" : "none"} />
              {liveStatus === "online" ? "同步正常" : liveStatus === "degraded" ? "部分来源不可用" : live ? "使用内置资料" : "正在连接"}{live && <time>{formatClock(live.checked_at)}</time>}</span>
            <button type="button" className="btn sm" onClick={() => void syncUpdates(true)} disabled={syncing}><RefreshCw className={syncing ? "animate-spin" : ""} />立即同步</button>
            <button type="button" className="btn sm" disabled={!selectedId} onClick={() => setSelectedId("")}>查看区域全部更新</button>
          </div>
        </div>
        {displayedUpdates.length ? <div className="case-update-grid">
          {displayedUpdates.map((item) => {
            const linkedCase = regionCases.find((candidate) => candidate.id === item.case_id);
            return <button type="button" key={item.id} className="card lift" onClick={() => setSelectedId(item.case_id)}>
              <span><time>{item.date.slice(0, 10)}</time><em>{UPDATE_KINDS[item.kind] || item.kind}</em></span>
              <strong>{item.title}</strong>
              <p>{item.detail}</p>
              {linkedCase && <small><Pip tone={progressTone(linkedCase.status_code)} />{linkedCase.short_title}</small>}
            </button>;
          })}
        </div> : <Nil title={loading ? "正在读取更新" : "还没有更新"} />}
      </section>

      {compareIds.length > 0 && <div className="compare-tray" role="region" aria-label="案例对比托盘">
        <Scale />
        <ul>{compareCases.map((item) => <li key={item.id}>
          <span>{item.short_title}</span>
          <button type="button" aria-label={`从对比中移除 ${item.short_title}`} onClick={() => toggleCompare(item.id)}><X /></button>
        </li>)}</ul>
        {compareStale && <small>链接里有案例不在本区域，已忽略</small>}
        <button type="button" className="btn glass sm" onClick={clearCompare}>清空</button>
        <button type="button" className="btn main sm" ref={compareButtonRef} disabled={!canCompare} onClick={openCompare}>
          {canCompare ? `对比 ${compareCases.length} 个` : `再选 ${MIN_COMPARE - compareCases.length} 个`}
        </button>
      </div>}

      {compareOpen && canCompare && <div className="compare-overlay" role="presentation" onClick={(event) => { if (event.target === event.currentTarget) closeCompare(); }}>
        <div className="compare-modal" role="dialog" aria-modal="true" aria-labelledby="case-map-compare-title" tabIndex={-1} ref={modalRef}>
          <header>
            <h2 id="case-map-compare-title">{compareCases.length} 个案例放在一起看</h2>
            <button type="button" className="btn sm" onClick={() => void copyShareLink()}>{linkCopied ? <Check /> : <Copy />}{linkCopied ? "链接已复制" : "复制链接"}</button>
            <button type="button" className="x" aria-label="关闭对比" onClick={closeCompare}><X /></button>
          </header>
          <div className="compare-scroll">
            <table style={{ "--n": compareCases.length } as CSSProperties}>
              <thead><tr>
                <th scope="col"><span className="sr-only">对比维度</span></th>
                {compareCases.map((item) => <th key={item.id} scope="col">
                  <Pip tone={progressTone(item.status_code)} />
                  <a href={item.source_url} target="_blank" rel="noreferrer"><strong>{item.short_title}</strong><small>{item.court} · {item.filed_year}<ArrowUpRight /></small></a>
                </th>)}
              </tr></thead>
              <tbody>{COMPARE_DIMENSIONS.map((dimension) => <tr key={dimension.key}>
                <th scope="row" title={`取自：${dimension.source}`}>{dimension.label}</th>
                {compareCases.map((item) => {
                  const cell = compareCell(dimension.key, item, compareCases.filter((entry) => entry.id !== item.id), regionRelations);
                  return <td key={item.id}>{cell.kind === "empty" ? <span className="compare-empty">没有这项记录</span>
                    : cell.kind === "list" ? <ul>{cell.items.map((entry, index) => <li key={index}>{entry}</li>)}</ul> : <p>{cell.text}</p>}</td>;
                })}
              </tr>)}</tbody>
            </table>
          </div>
        </div>
      </div>}
    </div>
  );
}
