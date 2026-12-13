"use client";

import "./cases.css";
import "./case-register.css";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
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
import { BookOpen, FilePenLine, Inbox, MoreHorizontal, Plus, Search, Trash2, Undo2, X } from "lucide-react";
import { api, apiErrorMessage, type CaseItem, type CaseOverview } from "@/lib/api";
import { caseActivityTime, hasPendingReview, loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { formatEntityCode } from "@/lib/ui-config";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { ErrorState, LoadingState, PageHeading, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";
import { AILegalLibrary } from "@/components/AILegalLibrary";

const STAGE_ORDER = [
  "case_input", "materials", "fact_review", "issue_review",
  "legal_research", "case_retrieval", "legal_analysis", "report",
];

const VIEWS = [
  { key: "all", label: "全部案件", match: () => true },
  { key: "pending", label: "待确认", match: hasPendingReview },
  { key: "documents", label: "已有文书", match: (row: CaseOverview) => row.legal_document_count > 0 || row.case.report_version > 0 },
];
const DEFAULTS = { q: "", view: "all", stage: "all", handler: "all", blocked: "all", sort: "recent" };

// Update local filters without fetching the page or adding a browser entry per keystroke.
function updateParams(patch: Partial<typeof DEFAULTS> & { reference?: string }) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(patch)) {
    if (!value || value === DEFAULTS[key as keyof typeof DEFAULTS]) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  window.history.replaceState(null, "", url);
}

function stageOrder(code: string) {
  const index = STAGE_ORDER.indexOf(code);
  return index < 0 ? STAGE_ORDER.length : index;
}

function formatUpdated(row: CaseOverview) {
  const timestamp = caseActivityTime(row);
  if (!timestamp) return "—";
  const date = new Date(timestamp);
  return date.toLocaleString("zh-CN", { dateStyle: "short", timeStyle: "short" });
}

function normalize(text: string) {
  return text.normalize("NFKC").toLowerCase();
}

function CasesView() {
  const [rows, setRows] = useState<CaseOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [archived, setArchived] = useState<CaseOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const confirmAction = useConfirmation();
  const router = useRouter();
  const params = useSearchParams();
  const reference = params.get("reference");
  const view = reference ? "library" : params.get("view");
  const active = VIEWS.find(({ key }) => key === view) || VIEWS[0];
  const stage = params.get("stage") || DEFAULTS.stage;
  const handler = params.get("handler") || DEFAULTS.handler;
  const blocked = view === "attention" ? "yes" : params.get("blocked") || DEFAULTS.blocked;
  const sort = params.get("sort") || DEFAULTS.sort;
  const urlQuery = params.get("q") || "";
  const [query, setQuery] = useState(urlQuery);
  const searchRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    // A navigation may settle after newer input, especially with a Chinese IME.
    if ((new URLSearchParams(window.location.search).get("q") || "") === urlQuery) setQuery(urlQuery);
  }, [urlQuery]);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError("");
    try {
      const overviews = await loadCaseOverviews(signal);
      if (!signal?.aborted) setRows(overviews);
    } catch (cause) {
      if (!signal?.aborted) setError(apiErrorMessage(cause, "暂时无法读取案件，请稍后重试。"));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const handlers = useMemo(() => Array.from(new Set(rows.map((row) => row.case.handler).filter(Boolean)))
    .sort((a, b) => a.localeCompare(b, "zh-CN")), [rows]);
  const stages = useMemo(() => Array.from(new Map(rows.map((row) => [row.stage_code, row.stage_label])))
    .sort(([a], [b]) => stageOrder(a) - stageOrder(b)), [rows]);
  const searchIndex = useMemo(() => rows.map((row) => {
    const item = row.case;
    return { row, text: normalize([
      formatEntityCode("case", item.id), `LF-${item.id}`, item.title, item.case_no, item.case_type,
      item.handler, item.claimant, item.employer, item.summary, row.stage_label,
    ].join(" ")) };
  }), [rows]);
  const matches = useMemo(() => {
    const terms = normalize(query).trim().split(/\s+/).filter(Boolean);
    return searchIndex.filter(({ row, text }) => {
      if (handler !== "all" && row.case.handler !== handler) return false;
      if (stage !== "all" && row.stage_code !== stage) return false;
      const needsAttention = row.status === "failed" || row.status === "rerun_required";
      if (blocked === "yes" && !needsAttention || blocked === "no" && needsAttention) return false;
      return terms.every((term) => text.includes(term));
    }).map(({ row }) => row);
  }, [blocked, handler, query, searchIndex, stage]);
  const filtered = useMemo(() => matches.filter(active.match).sort((a, b) => {
    const diff = sort === "pending" ? b.pending_count - a.pending_count || Number(hasPendingReview(b)) - Number(hasPendingReview(a))
      : sort === "stage" ? stageOrder(a.stage_code) - stageOrder(b.stage_code) : 0;
    return diff || recentFirst(a, b);
  }), [active, matches, sort]);

  const hasFilters = !!query || stage !== "all" || handler !== "all" || blocked !== "all" || active.key !== "all";
  function reset() {
    setQuery("");
    updateParams(DEFAULTS);
    searchRef.current?.focus();
  }

  async function archiveCase(row: CaseOverview) {
    const item = row.case;
    const confirmed = await confirmAction({
      title: "将案件移入回收站？",
      description: `“${item.title}”将从当前工作区移除，版本、材料和审计记录仍会保留，可从回收站恢复。`,
      confirmLabel: "移入回收站",
      tone: "destructive",
    });
    if (!confirmed) return;
    setBusy(true);
    setActionError("");
    try {
      await api(`/cases/${item.id}`, { method: "DELETE" });
      setRows((current) => current.filter((entry) => entry.case.id !== item.id));
      setArchived(row);
    } catch (cause) {
      setActionError(apiErrorMessage(cause, "未能移入回收站，请重试。"));
    } finally {
      setBusy(false);
    }
  }

  async function restore() {
    if (!archived || busy) return;
    setBusy(true);
    setActionError("");
    try {
      await api(`/cases/${archived.case.id}/restore`, { method: "POST" });
      setRows((current) => [...current, archived]);
      setArchived(null);
    } catch (cause) {
      setActionError(apiErrorMessage(cause, "恢复失败，请稍后重试。"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="case-register">
      <PageHeading title="案件管理" action={
        <div className="flex flex-wrap gap-2">
          <Link href="/cases/trash" className="button-secondary"><Trash2 size={15} />回收站</Link>
          <Link href="/cases/new" className="button-primary"><Plus size={16} />新建案件</Link>
        </div>
      } />
      <div className="register-views" role="group" aria-label="案件视图">
        {VIEWS.map(({ key, label, match }) => (
          <button key={key} type="button" aria-pressed={view !== "library" && active.key === key}
            onClick={() => updateParams({ view: key, reference: "", blocked })}>
            {label}{!loading && !error && <span>{matches.filter(match).length}</span>}
          </button>
        ))}
        <button type="button" aria-pressed={view === "library"} onClick={() => updateParams({ view: "library", blocked })}>
          <BookOpen size={16} />AI 案件实务
        </button>
      </div>

      {view === "library" ? <AILegalLibrary key={reference} /> : (
        <section className="register-panel" aria-label="案件目录">
          <div className="register-toolbar">
            <div className="register-query">
              <Search size={16} />
              <input ref={searchRef} aria-label="搜索案件" placeholder="案名、案号、当事人、承办人"
                value={query} onChange={(event) => {
                  setQuery(event.target.value);
                  updateParams({ q: event.target.value });
                }} />
              {query && <button type="button" aria-label="清空搜索" onClick={() => {
                setQuery(""); updateParams({ q: "" }); searchRef.current?.focus();
              }}><X size={15} /></button>}
            </div>
            <select aria-label="按承办人筛选" value={handler} onChange={(event) => updateParams({ handler: event.target.value })}>
              <option value="all">全部承办人</option>
              {handler !== "all" && !handlers.includes(handler) && <option value={handler}>{handler}</option>}
              {handlers.map((name) => <option key={name}>{name}</option>)}
            </select>
            <select aria-label="按阶段筛选" value={stage} onChange={(event) => updateParams({ stage: event.target.value })}>
              <option value="all">全部阶段</option>
              {stage !== "all" && !stages.some(([code]) => code === stage) && <option value={stage}>原选阶段</option>}
              {stages.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
            </select>
            <select aria-label="按是否阻断筛选" value={blocked} onChange={(event) => updateParams({ blocked: event.target.value, view: active.key })}>
              <option value="all">全部状态</option>
              <option value="yes">需更新或失败</option>
              <option value="no">未阻断</option>
            </select>
            <select aria-label="案件排序" value={sort} onChange={(event) => updateParams({ sort: event.target.value })}>
              <option value="recent">最近更新</option>
              <option value="pending">待确认数</option>
              <option value="stage">办理阶段</option>
            </select>
          </div>
          {(hasFilters || sort !== "recent") && <div className="register-summary">
            <span role="status">显示 {filtered.length} / {rows.length} 件</span>
            <button type="button" onClick={reset}>{hasFilters ? "清除筛选" : "恢复默认排序"}</button>
          </div>}
          {actionError && <div className="register-feedback" role="alert">{actionError}</div>}
          {archived && <div className="register-feedback" role="status">
            <span className="truncate">已移入回收站 · {archived.case.title}</span>
            <button type="button" disabled={busy} onClick={() => void restore()}><Undo2 size={14} />撤销</button>
            <button type="button" disabled={busy} aria-label="关闭提示" onClick={() => setArchived(null)}><X size={15} /></button>
          </div>}
          {loading ? <LoadingState label="正在读取案件办理进度" />
            : error ? <ErrorState message={error} onRetry={() => void load()} />
            : !filtered.length ? <div className="register-empty">
              <Inbox size={30} />
              <strong>{rows.length ? "没有匹配的案件" : "尚无案件"}</strong>
              {rows.length ? <button type="button" className="button-secondary" onClick={reset}>查看全部案件</button>
                : <Link href="/cases/new" className="button-primary"><Plus size={15} />新建案件</Link>}
            </div> : (
              <table className="register-table" aria-label="案件列表">
                <thead><tr>
                  <th scope="col">案件 / 案号</th>
                  <th scope="col">阶段 / 类型</th>
                  <th scope="col">办理状态</th>
                  <th scope="col">最近处理</th>
                  <th scope="col"><span className="sr-only">操作</span></th>
                </tr></thead>
                <tbody>{filtered.map((row) => {
                  const item = row.case;
                  const details = [formatEntityCode("case", item.id), item.case_no, item.handler].filter(Boolean).join(" · ");
                  return (
                    <tr key={item.id} onClick={() => router.push(`/cases/${item.id}`)}>
                      <td>
                        <Link href={`/cases/${item.id}`} title={item.title} onClick={(event) => event.stopPropagation()}>{item.title}</Link>
                        <small title={details}>{details}</small>
                      </td>
                      <td>
                        <span title={row.stage_label}>{row.stage_label}</span>
                        <small title={item.case_type}>{item.case_type || "案件分析"}</small>
                      </td>
                      <td>
                        <ReasoningStatusBadge status={row.status} />
                        <small>
                          {row.pending_count > 0 && <span className="register-pending">待确认 {row.pending_count} · </span>}
                          {row.legal_document_count ? `文书 ${row.legal_document_count}` : item.report_version ? `报告 V${item.report_version}` : "暂无文书"}
                        </small>
                      </td>
                      <td>
                        <span title={row.latest_action}>{row.latest_action || "—"}</span>
                        <small>{formatUpdated(row)} · F{item.fact_version} / I{item.issue_version}</small>
                      </td>
                      <td>
                        <RowActionsMenu item={item} disabled={busy} onArchive={() => void archiveCase(row)} />
                      </td>
                    </tr>
                  );
                })}</tbody>
              </table>
            )}
        </section>
      )}
    </div>
  );
}

function RowActionsMenu({ item, onArchive, disabled }: { item: CaseItem; onArchive: () => void; disabled: boolean }) {
  const label = item.title;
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
      const top = window.innerHeight - rect.bottom > 108 ? rect.bottom + 6 : Math.max(8, rect.top - 106);
      setCoords({ top, left: Math.max(8, rect.right - menuWidth) });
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
      menuRef.current?.querySelector<HTMLElement>("[role='menuitem']")?.focus();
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
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>("[role='menuitem']") ?? []);
    if (!items.length) return;
    const index = items.indexOf(document.activeElement as HTMLElement);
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
        className="row-menu-trigger"
        disabled={disabled}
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
          className="row-menu case-register-menu"
          role="menu"
          aria-label={`${label} 操作菜单`}
          style={{ top: coords.top, left: coords.left }}
          onClick={(event) => event.stopPropagation()}
          onKeyDown={onMenuKeyDown}
        >
          <Link role="menuitem" className="row-menu-item" href={`/legal-docs?matter=${item.id}`}>
            <FilePenLine size={15} />起草文书
          </Link>
          <button
            type="button"
            role="menuitem"
            className="row-menu-item row-menu-item-danger"
            onClick={() => { close(true); onArchive(); }}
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
