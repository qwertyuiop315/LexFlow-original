"use client";

import "./cases.css";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  type KeyboardEvent as ReactKeyboardEvent,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Clock3, MoreHorizontal, Plus, Search, Trash2 } from "lucide-react";
import { api, type CaseItem, type CaseOverview } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { EntityCode, ErrorState, LoadingState, PageHeading, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";
import { AILegalLibrary } from "@/components/AILegalLibrary";

type CaseSnapshot = {
  stage: string;
  stageCode: string;
  status: "ai_generated" | "pending_review" | "human_confirmed" | "rerun_required" | "failed";
  pending: number;
  latestAction: string;
  latestActionAt: string | null;
};

// Ordered stages mirror the backend workflow so "按阶段" sorts by progression.
const STAGE_ORDER = [
  "case_input",
  "materials",
  "fact_review",
  "issue_review",
  "legal_research",
  "case_retrieval",
  "legal_analysis",
  "report",
];

const BLOCKED_STATUSES = ["rerun_required", "failed"];

// Only non-default values are written to the URL, keeping shared links tidy.
const DEFAULTS: Record<string, string> = { q: "", handler: "all", blocked: "all", sort: "recent" };

function stageOrder(code?: string) {
  const index = code ? STAGE_ORDER.indexOf(code) : -1;
  return index === -1 ? STAGE_ORDER.length : index;
}

function recencyValue(item: CaseItem, snapshot?: CaseSnapshot) {
  const raw = snapshot?.latestActionAt || item.created_at;
  const ts = raw ? Date.parse(raw) : Number.NaN;
  return Number.isNaN(ts) ? item.id : ts;
}

function formatUpdatedAt(item: CaseItem, snapshot?: CaseSnapshot) {
  const raw = snapshot?.latestActionAt || item.created_at;
  if (!raw) return "—";
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("zh-CN", { dateStyle: "short", timeStyle: "short" });
}

function CasesView() {
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [snapshots, setSnapshots] = useState<Record<number, CaseSnapshot>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const confirmAction = useConfirmation();

  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  // The URL query string is the single source of truth for filters and sorting,
  // so a copied link reproduces the exact view (and back/forward stays in sync).
  const query = searchParams.get("q") ?? DEFAULTS.q;
  const handler = searchParams.get("handler") ?? DEFAULTS.handler;
  const blocked = searchParams.get("blocked") ?? DEFAULTS.blocked;
  const sort = searchParams.get("sort") ?? DEFAULTS.sort;

  const updateParams = useCallback((patch: Record<string, string>) => {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (!value || value === DEFAULTS[key]) params.delete(key);
      else params.set(key, value);
    }
    const nextQuery = params.toString();
    router.replace(nextQuery ? `${pathname}?${nextQuery}` : pathname, { scroll: false });
  }, [pathname, router, searchParams]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const overviews = await api<CaseOverview[]>("/cases/overview");
      setCases(overviews.map((item) => item.case));
      setSnapshots(Object.fromEntries(overviews.map((item) => [item.case.id, {
        stage: item.stage_label,
        stageCode: item.stage_code,
        status: item.status,
        pending: item.pending_count,
        latestAction: item.latest_action,
        latestActionAt: item.latest_action_at,
      }])));
    } catch {
      setError("暂时无法读取案件分析工作区，请等待后端服务唤醒后重试。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handlerOptions = useMemo(
    () => Array.from(new Set(cases.map((item) => item.handler).filter(Boolean))).sort((a, b) => a.localeCompare(b, "zh-CN")),
    [cases],
  );

  const filtered = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return cases
      .filter((item) => {
        const snapshot = snapshots[item.id];
        if (handler !== "all" && item.handler !== handler) return false;
        if (blocked !== "all") {
          const isBlocked = snapshot ? BLOCKED_STATUSES.includes(snapshot.status) : false;
          if (blocked === "yes" && !isBlocked) return false;
          if (blocked === "no" && isBlocked) return false;
        }
        if (terms.length) {
          const haystack = `${item.title} ${item.case_no} ${item.case_type} ${item.handler} ${item.claimant} ${item.employer} ${item.summary}`.toLowerCase();
          if (!terms.every((term) => haystack.includes(term))) return false;
        }
        return true;
      })
      .sort((a, b) => {
        const snapA = snapshots[a.id];
        const snapB = snapshots[b.id];
        if (sort === "pending") {
          const diff = (snapB?.pending ?? 0) - (snapA?.pending ?? 0);
          if (diff) return diff;
        } else if (sort === "stage") {
          const diff = stageOrder(snapA?.stageCode) - stageOrder(snapB?.stageCode);
          if (diff) return diff;
        }
        return recencyValue(b, snapB) - recencyValue(a, snapA);
      });
  }, [blocked, cases, handler, query, snapshots, sort]);

  const hasActiveFilter = query !== DEFAULTS.q || handler !== DEFAULTS.handler || blocked !== DEFAULTS.blocked;

  const archiveCase = useCallback(async (item: CaseItem) => {
    const confirmed = await confirmAction({
      title: "将案件移入回收站？",
      description: `“${item.title}”将从当前工作区移除，但版本、材料和审计记录仍会保留，可从回收站恢复。`,
      confirmLabel: "移入回收站",
      tone: "destructive",
    });
    if (!confirmed) return;
    try {
      await api(`/cases/${item.id}`, { method: "DELETE" });
      await load();
    } catch {
      setError("案件未能移入回收站，请检查后端服务状态后重试。");
    }
  }, [confirmAction, load]);

  return (
    <div className="space-y-6">
      <PageHeading
        title="案件管理"
        action={<div className="flex flex-wrap gap-2"><Link href="/cases/trash" className="button-secondary">回收站</Link><Link href="/cases/new" className="button-primary"><Plus size={16} />新建案件</Link></div>}
      />

      <AILegalLibrary />
      <div className="cases-toolbar">
        <label className="cases-search">
          <Search size={16} className="shrink-0 text-slate-400" />
          <input
            aria-label="搜索案件"
            value={query}
            onChange={(event) => updateParams({ q: event.target.value })}
            placeholder="案名、案号、类型、当事人、承办人"
          />
        </label>
        <div className="cases-controls">
          <label className="cases-field">
            <span>承办人</span>
            <select aria-label="按承办人筛选" value={handler} onChange={(event) => updateParams({ handler: event.target.value })}>
              <option value="all">全部承办人</option>
              {handlerOptions.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label className="cases-field">
            <span>是否阻断</span>
            <select aria-label="按是否阻断筛选" value={blocked} onChange={(event) => updateParams({ blocked: event.target.value })}>
              <option value="all">全部</option>
              <option value="yes">仅阻断（需更新/失败）</option>
              <option value="no">未阻断</option>
            </select>
          </label>
          <label className="cases-field">
            <span>排序</span>
            <select aria-label="案件排序" value={sort} onChange={(event) => updateParams({ sort: event.target.value })}>
              <option value="recent">最近更新</option>
              <option value="pending">待处理数</option>
              <option value="stage">阶段</option>
            </select>
          </label>
          {hasActiveFilter && (
            <button type="button" className="button-ghost" onClick={() => updateParams({ q: "", handler: "all", blocked: "all" })}>清除筛选</button>
          )}
        </div>
        {!loading && !error && <span className="cases-result-count">{filtered.length} 个案件</span>}
      </div>

      {loading && <LoadingState label="正在读取案件办理进度" />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}

      {!loading && !error && !filtered.length && (
        <div className="empty-state">
          <div>
            <div className="font-medium text-ink">{cases.length ? "没有匹配的案件" : "尚无案件"}</div>
          </div>
          {cases.length
            ? hasActiveFilter && <button type="button" className="button-secondary" onClick={() => updateParams({ q: "", handler: "all", blocked: "all" })}>清除筛选</button>
            : <Link href="/cases/new" className="button-primary">新建案件</Link>}
        </div>
      )}

      {!loading && !error && filtered.length > 0 && (
        <div className="work-queue">
          <table className="w-full table-fixed">
            <thead>
              <tr>
                <th className="w-[30%]">案件</th>
                <th className="hidden md:table-cell">类型</th>
                <th className="hidden lg:table-cell">阶段</th>
                <th>状态</th>
                <th className="hidden sm:table-cell">待处理</th>
                <th className="hidden xl:table-cell">版本</th>
                <th className="hidden lg:table-cell">更新时间</th>
                <th className="hidden xl:table-cell">最近处理记录</th>
                <th className="w-12" />
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => {
                const snapshot = snapshots[item.id];
                return (
                  <tr key={item.id} className="work-queue-row-link" onClick={() => { window.location.href = `/cases/${item.id}`; }}>
                    <td>
                      <div className="flex items-center gap-2">
                        <EntityCode kind="case" id={item.id} />
                        <div className="min-w-0">
                          <Link href={`/cases/${item.id}`} className="block truncate font-medium text-ink" onClick={(event) => event.stopPropagation()}>{item.title}</Link>
                          <div className="truncate text-xs text-slate-500">{item.summary || item.raw_facts || "暂无摘要"}</div>
                        </div>
                      </div>
                    </td>
                    <td className="hidden md:table-cell text-sm text-slate-600">{item.case_type || "案件分析"}</td>
                    <td className="hidden lg:table-cell text-sm text-slate-600">{snapshot?.stage || "读取中"}</td>
                    <td><ReasoningStatusBadge status={snapshot?.status || "ai_generated"} label={snapshot ? undefined : "读取中"} /></td>
                    <td className="hidden sm:table-cell">
                      <span className={snapshot?.pending ? "font-semibold text-[var(--warning)]" : "text-slate-400"}>{snapshot?.pending ?? "—"}</span>
                    </td>
                    <td className="hidden xl:table-cell text-xs text-slate-500">F{item.fact_version} / I{item.issue_version}</td>
                    <td className="hidden lg:table-cell text-xs text-slate-500">{formatUpdatedAt(item, snapshot)}</td>
                    <td className="hidden xl:table-cell">
                      <span className="flex items-center gap-1 text-xs text-slate-500"><Clock3 size={12} /><span className="truncate max-w-[180px]">{snapshot?.latestAction || "—"}</span></span>
                    </td>
                    <td>
                      <RowActionsMenu label={item.title} onArchive={() => void archiveCase(item)} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function RowActionsMenu({ label, onArchive }: { label: string; onArchive: () => void }) {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }, []);

  const openMenu = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (rect) {
      const menuWidth = 184;
      setCoords({ top: rect.bottom + 6, left: Math.max(8, rect.right - menuWidth) });
    }
    setOpen(true);
  }, []);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node;
      if (menuRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      close(false);
    }
    function dismiss() { close(false); }
    document.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("resize", dismiss);
    window.addEventListener("scroll", dismiss, true);
    // Move keyboard focus into the menu when it opens.
    const timer = window.setTimeout(() => {
      menuRef.current?.querySelector<HTMLButtonElement>("[role='menuitem']")?.focus();
    }, 0);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("resize", dismiss);
      window.removeEventListener("scroll", dismiss, true);
      window.clearTimeout(timer);
    };
  }, [close, open]);

  function onTriggerKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openMenu();
    }
  }

  function onMenuKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>("[role='menuitem']") ?? []);
    if (!items.length) return;
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Escape") { event.preventDefault(); close(true); }
    else if (event.key === "Tab") { close(false); }
    else if (event.key === "ArrowDown") { event.preventDefault(); items[(index + 1) % items.length]?.focus(); }
    else if (event.key === "ArrowUp") { event.preventDefault(); items[(index - 1 + items.length) % items.length]?.focus(); }
    else if (event.key === "Home") { event.preventDefault(); items[0]?.focus(); }
    else if (event.key === "End") { event.preventDefault(); items[items.length - 1]?.focus(); }
  }

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className="button-ghost row-menu-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${label} 的更多操作`}
        title="更多操作"
        onClick={(event) => { event.stopPropagation(); if (open) close(false); else openMenu(); }}
        onKeyDown={onTriggerKeyDown}
      >
        <MoreHorizontal size={16} />
      </button>
      {open && createPortal(
        <div
          ref={menuRef}
          className="row-menu"
          role="menu"
          aria-label={`${label} 操作菜单`}
          style={{ top: coords.top, left: coords.left }}
          onClick={(event) => event.stopPropagation()}
          onKeyDown={onMenuKeyDown}
        >
          <button
            type="button"
            role="menuitem"
            className="row-menu-item row-menu-item-danger"
            onClick={() => { close(false); onArchive(); }}
          >
            <Trash2 size={15} />移入回收站
          </button>
        </div>,
        document.body,
      )}
    </>
  );
}

export default function CasesPage() {
  return (
    <Suspense fallback={<LoadingState label="正在读取案件办理进度" />}>
      <CasesView />
    </Suspense>
  );
}
