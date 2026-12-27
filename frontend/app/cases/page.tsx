"use client";

import "./register.css";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { FilePenLine, LayoutGrid, MoreHorizontal, Plus, Search, TableProperties, Trash2, Undo2, X } from "lucide-react";
import { api, apiErrorMessage, type CaseItem, type CaseOverview } from "@/lib/api";
import { caseActivityTime, hasPendingReview, loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { CASE_STAGES, hasDocuments, needsAttention, stageIndex, toneMix } from "@/lib/case-stages";
import type { Tone } from "@/lib/tone";
import { formatEntityCode } from "@/lib/ui-config";
import { AILegalLibrary } from "@/components/AILegalLibrary";
import { CaseTile } from "@/components/CaseTile";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Rail } from "@/components/shell/Rail";
import { Nil, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";

const VIEWS = [
  { key: "all", label: "全部", match: () => true },
  { key: "pending", label: "待确认", match: hasPendingReview },
  { key: "documents", label: "已有文书", match: hasDocuments },
];
const DEFAULTS = { q: "", view: "all", stage: "all", handler: "all", blocked: "all", sort: "recent", layout: "tiles" };
/** 每个阶段先摆这么多，其余点开再看。 */
const PANEL_LIMIT = 12;

// Update local filters without fetching the page or adding a browser entry per keystroke.
function updateParams(patch: Partial<typeof DEFAULTS> & { reference?: string }) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(patch)) {
    if (!value || value === DEFAULTS[key as keyof typeof DEFAULTS]) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  window.history.replaceState(null, "", url);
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
  const layout = params.get("layout") === "table" ? "table" : "tiles";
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
      const attention = needsAttention(row);
      if (blocked === "yes" && !attention || blocked === "no" && attention) return false;
      return terms.every((term) => text.includes(term));
    }).map(({ row }) => row);
  }, [blocked, handler, query, searchIndex]);
  const inView = useMemo(() => matches.filter(active.match), [active, matches]);
  const filtered = useMemo(() => inView.filter((row) => stage === "all" || row.stage_code === stage).sort((a, b) => {
    const diff = sort === "pending" ? b.pending_count - a.pending_count || Number(hasPendingReview(b)) - Number(hasPendingReview(a))
      : sort === "stage" ? stageIndex(a.stage_code) - stageIndex(b.stage_code) : 0;
    return diff || recentFirst(a, b);
  }), [inView, sort, stage]);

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

  const library = view === "library";
  const attention = rows.filter(needsAttention).length;
  const pending = rows.filter(hasPendingReview).length;
  const headline = loading || error || !rows.length ? "案件管理"
    : `${rows.length} 件案件，${attention ? `${attention} 件需要处理` : pending ? `${pending} 件待确认` : "都在推进"}`;
  const menu = (row: CaseOverview) => <RowActionsMenu item={row.case} disabled={busy} onArchive={() => void archiveCase(row)} />;
  const groups = CASE_STAGES.map((item) => ({ ...item, rows: filtered.filter((row) => row.stage_code === item.code) })).filter((group) => group.rows.length);

  return (
    <div className="case-register">
      <header className="page-heading">
        <Title>{headline}</Title>
        <div className="acts">
          <Seg className="register-views" label="案件视图" value={library ? "library" : active.key}
            onChange={(key) => updateParams(key === "library" ? { view: key, blocked } : { view: key, reference: "", blocked })}
            options={[...VIEWS.map(({ key, label, match }) => ({ value: key, label: <>{label}{!loading && !error && <small>{matches.filter(match).length}</small>}</> })), { value: "library", label: "AI 案件实务" }]} />
          <Link href="/cases/trash" className="btn quiet"><Trash2 />回收站</Link>
        </div>
      </header>

      {library ? <AILegalLibrary key={reference} /> : (
        <section aria-label="案件目录">
          <div className="register-toolbar">
            <div className="find">
              <Search />
              <input ref={searchRef} aria-label="搜索案件" placeholder="案名、案号、当事人、承办人"
                value={query} onChange={(event) => {
                  setQuery(event.target.value);
                  updateParams({ q: event.target.value });
                }} />
              {query && <button type="button" className="icon-button" aria-label="清空搜索" onClick={() => {
                setQuery(""); updateParams({ q: "" }); searchRef.current?.focus();
              }}><X /></button>}
            </div>
            <select className="pick" aria-label="按承办人筛选" value={handler} onChange={(event) => updateParams({ handler: event.target.value })}>
              <option value="all">全部承办人</option>
              {handler !== "all" && !handlers.includes(handler) && <option value={handler}>{handler}</option>}
              {handlers.map((name) => <option key={name}>{name}</option>)}
            </select>
            <select className="pick" aria-label="案件排序" value={sort} onChange={(event) => updateParams({ sort: event.target.value })}>
              <option value="recent">最近更新</option>
              <option value="pending">待确认数</option>
              <option value="stage">办理阶段</option>
            </select>
            <label className="register-switch"><input type="checkbox" className="sw" checked={blocked === "yes"}
              onChange={(event) => updateParams({ blocked: event.target.checked ? "yes" : "all", view: active.key })} />只看需处理的</label>
            {(hasFilters || sort !== "recent") && <div className="register-summary">
              <span role="status">{filtered.length} / {rows.length} 件</span>
              <button type="button" className="btn quiet sm" onClick={reset}>{hasFilters ? "清除筛选" : "恢复默认排序"}</button>
            </div>}
            <Seg small className="register-layout" label="显示方式" value={layout} onChange={(value) => updateParams({ layout: value })}
              options={[{ value: "tiles", label: <><LayoutGrid />色块</> }, { value: "table", label: <><TableProperties />表格</> }]} />
          </div>
          {actionError && <div className="ban bad" role="alert">{actionError}</div>}
          {archived && <div className="ban ok" role="status">
            <span className="min-w-0 truncate">已移入回收站：{archived.case.title}</span>
            <button type="button" className="btn sm" disabled={busy} onClick={() => void restore()}><Undo2 />撤销</button>
            <button type="button" className="x ml-auto" disabled={busy} aria-label="关闭提示" onClick={() => setArchived(null)}><X /></button>
          </div>}
          {loading ? <LoadingState label="正在读取案件办理进度" />
            : error ? <ErrorState message={error} onRetry={() => void load()} />
            : !filtered.length ? <Nil title={rows.length ? "没有匹配的案件" : "还没有案件"}>
              {rows.length ? <button type="button" className="button-secondary" onClick={reset}>查看全部案件</button>
                : <Link href="/cases/new" className="button-primary"><Plus />新建案件</Link>}
            </Nil>
            : layout === "tiles" ? <div className="stage-panels">{groups.map((group, index) => <StagePanel key={group.code} label={group.label} rows={group.rows} order={index} menu={menu} />)}</div>
            : (
              <div className="sheetbox">
                <table className="register-table" aria-label="案件列表">
                  <thead><tr>
                    <th scope="col">案件</th>
                    <th scope="col">阶段</th>
                    <th scope="col">状态</th>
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
                            {row.pending_count > 0 && `待确认 ${row.pending_count} · `}
                            {row.legal_document_count ? `文书 ${row.legal_document_count}` : item.report_version ? `报告 V${item.report_version}` : "暂无文书"}
                          </small>
                        </td>
                        <td>
                          <span title={row.latest_action}>{row.latest_action || "—"}</span>
                          <small>{formatUpdated(row)} · F{item.fact_version} / I{item.issue_version}</small>
                        </td>
                        <td>{menu(row)}</td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
            )}
        </section>
      )}
      <Rail label="按办理阶段筛选" items={library ? [] : [
        { key: "all", label: "全部阶段", current: stage === "all", onSelect: () => updateParams({ stage: "all" }), mix: toneMix(inView) },
        ...CASE_STAGES.map((item) => {
          const inStage = inView.filter((row) => row.stage_code === item.code);
          return { key: item.code, label: item.label, title: `${item.label}：${inStage.length} 件`, current: stage === item.code, onSelect: () => updateParams({ stage: item.code }), mix: toneMix(inStage) };
        }),
      ]} next={{ label: "新建案件", href: "/cases/new" }} />
    </div>
  );
}

const MIX_ORDER: Tone[] = ["miss", "near", "ok", "draft"];

/** 一个阶段一张白卡片，宽度跟着案件数量走。 */
function StagePanel({ label, rows, order, menu }: { label: string; rows: CaseOverview[]; order: number; menu: (row: CaseOverview) => ReactNode }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, PANEL_LIMIT);
  const mix = toneMix(rows);
  return <section className="stage-panel card rv" style={{ "--cols": Math.min(rows.length, 6), "--i": order } as CSSProperties} aria-label={`${label}，${rows.length} 件`}>
    <h2>{label}<small>{rows.length}</small><span className="mixbar" aria-hidden="true">{MIX_ORDER.filter((tone) => mix[tone]).map((tone) => <i key={tone} className={tone} style={{ "--g": mix[tone] } as CSSProperties} />)}</span></h2>
    <ul className="tiles">{shown.map((row, index) => <li key={row.case.id} style={{ "--i": Math.min(index, 16) } as CSSProperties}><CaseTile staged row={row} action={menu(row)} /></li>)}</ul>
    {rows.length > PANEL_LIMIT && <button type="button" className="btn quiet sm" onClick={() => setAll(!all)}>{all ? "收起" : `展开其余 ${rows.length - PANEL_LIMIT} 件`}</button>}
  </section>;
}

function RowActionsMenu({ item, onArchive, disabled }: { item: CaseItem; onArchive: () => void; disabled: boolean }) {
  const label = item.title;
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const openedAt = useRef(0);
  const menuRef = useRef<HTMLDivElement>(null);

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }, []);

  const openMenu = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (rect) {
      openedAt.current = rect.top;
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
    // 打开前的滚动事件可能晚一拍才到，按钮真的移开了才收起
    function onScroll() {
      const top = triggerRef.current?.getBoundingClientRect().top ?? 0;
      if (Math.abs(top - openedAt.current) > 4) close(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("resize", dismiss);
    window.addEventListener("scroll", onScroll, true);
    // Move keyboard focus into the menu when it opens.
    const timer = window.setTimeout(() => {
      menuRef.current?.querySelector<HTMLElement>("[role='menuitem']")?.focus();
    }, 0);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("resize", dismiss);
      window.removeEventListener("scroll", onScroll, true);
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
        <MoreHorizontal />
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
          <Link role="menuitem" className="row-menu-item" href={`/legal-docs?matter=${item.id}`}>
            <FilePenLine />起草文书
          </Link>
          <button
            type="button"
            role="menuitem"
            className="row-menu-item row-menu-item-danger"
            onClick={() => { close(true); onArchive(); }}
          >
            <Trash2 />移入回收站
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
