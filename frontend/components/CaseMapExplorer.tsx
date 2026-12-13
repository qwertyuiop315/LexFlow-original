"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowUpRight,
  BookOpenCheck,
  Check,
  ChevronRight,
  CircleDot,
  Copy,
  ExternalLink,
  Filter,
  GitBranch,
  Globe2,
  Plus,
  Radio,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  api,
  type AICaseMapCase,
  type AICaseMapCatalog,
  type AICaseMapLiveUpdates,
  type AICaseMapRelation,
  type AICaseMapUpdate,
} from "@/lib/api";
import {
  RegionalAdminMap,
  type CaseMapDisplayMode,
  type CaseMapRegionScope,
} from "@/components/RegionalAdminMap";

const REGION_CONFIG: Record<CaseMapRegionScope, {
  route: string;
  eyebrow: string;
  title: string;
  description: string;
  regions: Set<string>;
  administration: string;
}> = {
  CN: {
    route: "/ai-case-map/china",
    eyebrow: "CHINA / PROVINCIAL JURISDICTIONS",
    title: "中国 AI 法律案例地图",
    description: "版权、人格权、合成媒体与平台责任。",
    regions: new Set(["CN"]),
    administration: "35 个省级行政区",
  },
  US: {
    route: "/ai-case-map/united-states",
    eyebrow: "UNITED STATES / FEDERAL DISTRICTS",
    title: "美国 AI 法律案例地图",
    description: "训练数据、新闻、图像、代码与音乐。",
    regions: new Set(["US"]),
    administration: "50 州、特区与属地",
  },
  EUROPE: {
    route: "/ai-case-map/europe",
    eyebrow: "EUROPE / NATIONAL & EU LAYER",
    title: "欧洲 AI 法律案例地图",
    description: "欧洲裁判、监管与跨境训练。",
    regions: new Set(["UK", "DE", "EU"]),
    administration: "欧洲国家与欧盟层级",
  },
};

const STATUS_LABELS: Record<string, string> = {
  all: "全部进展",
  decided: "已有裁判",
  ongoing: "程序推进",
  regulatory: "规则实施",
};

// Minimum cases to run a meaningful side-by-side; hard cap to keep the table
// readable on a desktop research view.
const MIN_COMPARE = 2;
const MAX_COMPARE = 4;

// Each comparison row is bound to a real catalog field. Dimensions without a
// dedicated source field (支持或不利立场 / 可区分点) are derived transparently and
// fall back to an honest "暂无此项记录" placeholder rather than inventing content.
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

function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(new Date(`${value.slice(0, 10)}T00:00:00`));
}

function formatClock(value: string) {
  if (!value) return "等待首次同步";
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(value));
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
    <Suspense fallback={<div className="case-map-page regional-case-map-page"><div className="case-map-loading"><span /><strong>正在加载地图</strong></div></div>}>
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
      dossier?.scrollIntoView({ block: "start", behavior: "instant" });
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
  const topicColors = useMemo(
    () => Object.fromEntries((catalog?.topics ?? []).map((item) => [item.code, item.color])),
    [catalog],
  );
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

  return (
    <div className="case-map-page regional-case-map-page">
      <header className="flagship-heading regional-flagship-heading">
        <div className="flagship-heading-copy">
          <Link href="/ai-case-map" className="regional-map-back"><ArrowLeft size={13} />区域总览</Link>
          <h1>{config.title}</h1>

        </div>
        <div className="regional-live-state" data-status={liveStatus}>
          <span><Radio size={14} />{liveStatus === "online" ? "同步正常" : liveStatus === "degraded" ? "部分来源不可用" : "正在连接"}</span>
          <strong>{formatClock(live?.checked_at || "")}</strong>
          <button type="button" onClick={() => void syncUpdates(true)} disabled={syncing}>
            <RefreshCw className={syncing ? "spin" : ""} size={13} />立即同步
          </button>
        </div>
      </header>

      <nav className="case-map-region-tabs" aria-label="案例地图区域">
        {(Object.entries(REGION_CONFIG) as Array<[CaseMapRegionScope, typeof config]>).map(([key, item]) => (
          <Link key={key} href={item.route} aria-current={key === scope ? "page" : undefined}>
            <span>{key === "CN" ? "01" : key === "US" ? "02" : "03"}</span>
            <strong>{key === "CN" ? "中国" : key === "US" ? "美国" : "欧洲"}</strong>
            <small>{item.administration}</small>
          </Link>
        ))}
      </nav>

      <section className="flagship-metric-strip" aria-label={`${config.title}资料概览`}>
        <div><span>区域案例</span><strong>{regionCases.length}</strong></div>
        <div><span>覆盖行政区</span><strong>{new Set(regionCases.map((item) => item.admin_code)).size}</strong><small>{config.administration}</small></div>
        <div><span>争点关系</span><strong>{regionRelations.length}</strong></div>
        <div><span>实时更新</span><strong>{liveItems.length}</strong><small>{live?.external_feed_count ? `${live.external_feed_count} 个外部源` : "本地已核目录"}</small></div>
      </section>

      {error && (
        <div className="flagship-error" role="alert">
          <span>{error}</span>
          <button type="button" onClick={loadCatalog}><RefreshCw size={14} />重新读取</button>
        </div>
      )}

      <section className="case-map-workbench regional-map-workbench">
        <div className="case-map-toolbar">
          <label className="flagship-search">
            <Search size={16} />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索案例、城市、法院或裁判要点"
              aria-label="搜索区域案例地图"
            />
          </label>
          <div className="segmented-control" aria-label="地图视图">
            <button type="button" aria-pressed={mode === "geography"} onClick={() => setMode("geography")}>
              <Globe2 size={14} />行政区划
            </button>
            <button type="button" aria-pressed={mode === "relations"} onClick={() => setMode("relations")}>
              <GitBranch size={14} />争点关系
            </button>
          </div>
        </div>

        <div className="case-map-filters">
          <span><Filter size={14} />筛选</span>
          <label>
            <span className="sr-only">争点类型</span>
            <select value={topic} onChange={(event) => setTopic(event.target.value)}>
              <option value="all">全部争点</option>
              {activeTopics.map((item) => <option key={item.code} value={item.code}>{item.label}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">程序进展</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          {selectedAdmin && <button type="button" className="active-admin-filter" onClick={() => { setSelectedAdmin(""); setSelectedAdminName(""); }}>{selectedAdminName}<span>×</span></button>}
          <button type="button" className="filter-reset" onClick={clearFilters}>重置</button>
          <strong>{visibleCases.length} 个案例</strong>
        </div>

        <div className="case-map-layout">
          <div className="case-map-canvas regional-map-canvas" data-view={mode}>
            {loading || !catalog ? (
              <div className="case-map-loading"><span /><strong>正在加载地图</strong></div>
            ) : (
              <>
                <RegionalAdminMap
                  scope={scope}
                  mode={mode}
                  cases={visibleCases}
                  relations={regionRelations}
                  selectedId={selectedCase?.id || ""}
                  selectedAdmin={selectedAdmin}
                  topicColors={topicColors}
                  onSelectCase={setSelectedId}
                  onSelectAdmin={(code, name) => {
                    setSelectedAdmin(code);
                    setSelectedAdminName(name);
                  }}
                />
                <div className="case-map-legend">
                  {activeTopics.map((item) => (
                    <button key={item.code} type="button" aria-pressed={topic === item.code} onClick={() => setTopic(topic === item.code ? "all" : item.code)}>
                      <span style={{ background: item.color }} />{item.label}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>

          <aside className="case-map-detail" id="dossier" tabIndex={-1} aria-live="polite">
            {selectedCase ? (
              <>
                <div className="case-map-dossier-label">
                  <code>{selectedCase.id.toUpperCase()}</code>
                </div>
                <button
                  type="button"
                  className="case-map-compare-toggle"
                  aria-pressed={isCompared(selectedCase.id)}
                  disabled={!isCompared(selectedCase.id) && compareIds.length >= MAX_COMPARE}
                  onClick={() => toggleCompare(selectedCase.id)}
                >
                  {isCompared(selectedCase.id) ? <Check size={14} /> : <Plus size={14} />}
                  {isCompared(selectedCase.id)
                    ? "已加入对比"
                    : compareIds.length >= MAX_COMPARE
                      ? `对比已满（最多 ${MAX_COMPARE} 个）`
                      : "加入对比"}
                </button>
                <div className="case-map-detail-head">
                  <div>
                    <span>{Array.from(new Set([selectedCase.admin_name, selectedCase.city, selectedCase.court].filter(Boolean))).join(" · ")}</span>
                    <h2>{selectedCase.title}</h2>
                    {selectedCase.case_number && <p>{selectedCase.case_number}</p>}
                  </div>
                  <span className={`map-status map-status-${selectedCase.status_code}`}>{selectedCase.status}</span>
                </div>
                <div className="case-map-coordinate">
                  <span><CircleDot size={13} />{selectedCase.coordinates[1].toFixed(4)}°N</span>
                  <span>{Math.abs(selectedCase.coordinates[0]).toFixed(4)}°{selectedCase.coordinates[0] < 0 ? "W" : "E"}</span>
                  <span>{selectedCase.admin_code}</span>
                </div>
                <div className="case-map-detail-meta">
                  <span>{selectedCase.topic_label}</span>
                  <span>{selectedCase.technology}</span>
                  <span>{selectedCase.source_count} 项来源</span>
                </div>
                <section className="case-map-holding">
                  <span>裁判与规则要点</span>
                  <p>{selectedCase.holding}</p>
                </section>
                <section className="case-map-question">
                  <h3>核心问题</h3>
                  <p>{selectedCase.question}</p>
                </section>
                <section className="case-map-facts">
                  <h3>公开事实</h3>
                  <ol>{selectedCase.facts.map((fact, index) => <li key={fact}><span>F{index + 1}</span>{fact}</li>)}</ol>
                </section>
                <section className="case-map-analysis">
                  <h3><BookOpenCheck size={14} />实务解析</h3>
                  <p>{selectedCase.analysis}</p>
                </section>
                {!!relatedCases.length && (
                  <section className="case-map-related">
                    <h3><GitBranch size={14} />区域关系案例</h3>
                    {relatedCases.map((item) => (
                      <button key={item.case.id} type="button" onClick={() => setSelectedId(item.case.id)}>
                        <span><strong>{item.case.short_title}</strong><small>{item.relation.label}</small></span>
                        <ChevronRight size={14} />
                      </button>
                    ))}
                  </section>
                )}
                <a className="case-map-source-link" href={selectedCase.source_url} target="_blank" rel="noreferrer">
                  查看官方来源<ArrowUpRight size={14} />
                </a>
                {selectedCase.legal_reference_id && <div className="case-map-business-links"><Link className="case-map-source-link" href={`/cases?reference=${selectedCase.legal_reference_id}`}>案件研读与取证<ArrowUpRight size={14} /></Link><Link className="case-map-source-link" href={`/legal-docs?reference=${selectedCase.legal_reference_id}`}>起草文书<ArrowUpRight size={14} /></Link></div>}
              </>
            ) : (
              <div className="case-map-no-selection"><Search size={22} /><span>当前筛选下没有案例</span><button onClick={clearFilters}>清除筛选</button></div>
            )}
          </aside>
        </div>
      </section>

      <section className="case-update-section regional-update-section">
        <div className="case-update-heading">
          <div>
            <h2>{selectedId && selectedCase ? `${selectedCase.short_title}更新` : `${config.title}更新`}</h2>

          </div>
          <button type="button" onClick={() => setSelectedId("")}>查看区域全部更新</button>
        </div>
        <div className="case-update-timeline">
          {displayedUpdates.map((item) => {
            const linkedCase = regionCases.find((candidate) => candidate.id === item.case_id);
            return (
              <button type="button" key={item.id} onClick={() => setSelectedId(item.case_id)}>
                <time>{formatDate(item.date)}</time>
                <span className={`update-kind update-kind-${item.kind}`}>{item.kind}</span>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
                <small>{linkedCase?.short_title}<ChevronRight size={12} /></small>
              </button>
            );
          })}
          {!displayedUpdates.length && (
            <div className="case-update-empty"><Activity size={18} /><span>暂无更新</span></div>
          )}
        </div>
      </section>



      {compareIds.length > 0 && (
        <div className="case-map-compare-tray" role="region" aria-label="案例对比托盘">
          <div className="compare-tray-lead">
            <Scale size={16} />
            <div>
              <strong>跨法域案例对比</strong>
              <small>已选 {compareCases.length} / {MAX_COMPARE}（至少 {MIN_COMPARE} 个）</small>
            </div>
          </div>
          <div className="compare-tray-chips">
            {compareCases.map((item) => (
              <span key={item.id} className="compare-tray-chip">
                <em>{item.short_title}</em>
                <button type="button" aria-label={`从对比中移除 ${item.short_title}`} onClick={() => toggleCompare(item.id)}>
                  <X size={12} />
                </button>
              </span>
            ))}
            {compareStale && <span className="compare-tray-note">部分链接中的案例不在当前区域，已忽略。</span>}
          </div>
          <div className="compare-tray-actions">
            <button type="button" className="compare-tray-clear" onClick={clearCompare}>清空</button>
            <button
              type="button"
              className="compare-tray-open"
              ref={compareButtonRef}
              disabled={!canCompare}
              onClick={openCompare}
            >
              <Scale size={14} />对比{canCompare ? `（${compareCases.length}）` : `（需 ≥ ${MIN_COMPARE}）`}
            </button>
          </div>
        </div>
      )}

      {compareOpen && canCompare && (
        <div
          className="case-map-compare-overlay"
          role="presentation"
          onClick={(event) => { if (event.target === event.currentTarget) closeCompare(); }}
        >
          <div
            className="case-map-compare-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="case-map-compare-title"
            tabIndex={-1}
            ref={modalRef}
          >
            <header className="compare-modal-head">
              <div>
                <h2 id="case-map-compare-title">跨法域案例比较</h2>
              </div>
              <button type="button" className="compare-modal-close" aria-label="关闭对比" onClick={closeCompare}>
                <X size={18} />
              </button>
            </header>

            <div className="compare-modal-scroll">
              <table className="compare-modal-table">
                <thead>
                  <tr>
                    <th scope="col" className="compare-dimension-col">对比维度</th>
                    {compareCases.map((item) => (
                      <th key={item.id} scope="col">
                        <a href={item.source_url} target="_blank" rel="noreferrer">
                          <strong>{item.short_title}</strong>
                          <small>{item.jurisdiction} · {item.court} · {item.filed_year}</small>
                          <span className="compare-col-source">官方来源<ExternalLink size={11} /></span>
                        </a>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {COMPARE_DIMENSIONS.map((dimension) => (
                    <tr key={dimension.key}>
                      <th scope="row">
                        <strong>{dimension.label}</strong>
                        <small>源自：{dimension.source}</small>
                      </th>
                      {compareCases.map((item) => {
                        const others = compareCases.filter((entry) => entry.id !== item.id);
                        const cell = compareCell(dimension.key, item, others, regionRelations);
                        return (
                          <td key={item.id}>
                            {cell.kind === "empty" ? (
                              <span className="compare-cell-empty">该案暂无此项记录</span>
                            ) : cell.kind === "list" ? (
                              <ul className="compare-cell-list">
                                {cell.items.map((entry, index) => <li key={`${item.id}-${index}`}>{entry}</li>)}
                              </ul>
                            ) : (
                              <p>{cell.text}</p>
                            )}
                            <a className="compare-cell-source" href={item.source_url} target="_blank" rel="noreferrer">
                              来源：{item.short_title}<ExternalLink size={10} />
                            </a>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <footer className="compare-modal-foot">
              <button type="button" className="compare-modal-copy" onClick={() => void copyShareLink()}>
                {linkCopied ? <Check size={14} /> : <Copy size={14} />}
                {linkCopied ? "链接已复制" : "复制链接"}
              </button>

            </footer>
          </div>
        </div>
      )}
    </div>
  );
}
