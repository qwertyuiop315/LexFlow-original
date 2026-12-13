"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, ArrowUpRight, BriefcaseBusiness, CalendarDays, ChevronRight, CircleAlert, FileText, Inbox, Plus, RefreshCw, ShieldCheck } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { caseActivityTime, hasPendingReview, loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { COMMON_TOOLS } from "@/lib/navigation";
import { useWorkspaceMode } from "./WorkspaceMode";
import type { WorkspaceMode } from "@/lib/workspace-mode";

function CourtEngraving() {
  return <svg className="desk-engraving" viewBox="0 0 510 210" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth=".85" strokeLinejoin="round">
    <g opacity=".33">
      {[93, 102, 127, 167, 218].map(r => <circle key={r} cx="289" cy="133" r={r} strokeDasharray={r === 102 ? "1 4" : undefined} />)}
      <path d="M289 0V210M0 93H510M70 37H500M110 12V210M468 0V210M0 168H510" strokeDasharray="3 5"/>
      <path d="M0 125L289 15L510 99M0 174L289 64L510 148"/>
    </g>
    <g strokeWidth="1.25">
      <path d="M70 100L289 15L508 100H70ZM90 96L289 20L488 96ZM126 89L289 28L452 89Z" />
      <path d="M77 100v5H501v-5M84 105v12h410v-12M80 117v4h418v-4M88 121v4h402v-4" />
      <path d="M84 108h410M84 114h410" strokeDasharray="3 3"/>
      <circle cx="289" cy="65" r="17"/><circle cx="289" cy="65" r="14" strokeDasharray="1 2"/>
      <path d="M289 55v18m-6 0h12m-15-12h18m-16 0-4 7h8l-4-7m14 0-4 7h8l-4-7"/>
      <path d="M142 86h118m-97-8h99m-76-8h77m-57-8h57m-36-8h37M436 86H318m97-8h-99m76-8h-77m57-8h-57m36-8h-37" opacity=".55"/>
      {Array.from({ length: 8 }, (_, i) => <g key={i} transform={`translate(${107 + i * 52} 125)`}>
        <path d="M-19 0v5h38V0M-17 5l4 6h26l4-6M-13 11v4h26v-4M-11 15l-2 81M11 15l2 81"/>
        {[-8, -4, 0, 4, 8].map(x => <path key={x} d={`M${x} 17L${x * 1.18} 95`} strokeWidth=".7"/>)}
        <path d="M-16 7h32M-11 18h22M-21 4h-3v90m48-90v90" opacity=".55"/>
      </g>)}
    </g>
  </svg>;
}

const views = [
  { id: "all", label: "全部案件", icon: BriefcaseBusiness, match: () => true },
  { id: "pending", label: "待确认", icon: Inbox, match: hasPendingReview },
  { id: "attention", label: "需处理", icon: CircleAlert, match: (row: CaseOverview) => row.status === "failed" || row.status === "rerun_required" },
  { id: "documents", label: "已有文书", icon: FileText, match: (row: CaseOverview) => row.case.report_version > 0 || row.legal_document_count > 0 },
];

function dateLabel(row: CaseOverview) {
  const time = caseActivityTime(row);
  return time ? new Date(time).toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" }) : "—";
}

export function WorkspaceHome({ mode }: { mode?: WorkspaceMode }) {
  const { mode: saved } = useWorkspaceMode();
  const role = mode || saved;
  const [rows, setRows] = useState<CaseOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [pendingOnly, setPendingOnly] = useState(false);
  const [today, setToday] = useState("");
  useEffect(() => {
    const updateDate = () => setToday(new Date().toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric", weekday: "long" }));
    updateDate();
    const timer = window.setInterval(updateDate, 60000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    loadCaseOverviews(controller.signal).then(data => {
      if (!controller.signal.aborted) setRows(data.sort(recentFirst));
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const recent = (pendingOnly ? rows.filter(hasPendingReview) : rows).slice(0, 5);
  const createCase = <Link href="/cases/new"><Plus size={17} />新建案件</Link>;
  const verify = <Link href="/content-matters"><ShieldCheck size={17} />新建核验任务</Link>;
  const corporate = role === "corporate";
  return <div className="desk">
    <header className="desk-banner">
      <CourtEngraving />
      <div className="desk-date"><CalendarDays size={15} />{today}</div>
      <h1>{corporate ? "企业法务工作台" : role === "lawyer" ? "执业律师工作台" : "工作台"}</h1>
      <div className="desk-actions">
        {corporate ? verify : createCase}
        {corporate ? createCase : role === "lawyer" ? <Link href="/cases?view=pending"><Inbox size={17} />审阅案件</Link> : verify}
      </div>
    </header>
    <nav className="desk-stats" aria-label="案件概况">{views.map(({ id, label, match, icon: Icon }) =>
      <Link key={id} href={id === "all" ? "/cases" : `/cases?view=${id}`} data-stat={id}>
        <span><Icon size={17} />{label}</span><strong>{loading || failed ? "—" : rows.filter(match).length}</strong><ChevronRight size={15} />
      </Link>)}</nav>
    <div className="desk-panels">
      <section className="desk-sheet" aria-label="近期案件" aria-busy={loading}>
        <div className="desk-heading">
          <div role="group" aria-label="筛选近期案件">
            <button aria-pressed={!pendingOnly} onClick={() => setPendingOnly(false)}>最近办理</button>
            <button aria-pressed={pendingOnly} onClick={() => setPendingOnly(true)}>待确认</button>
          </div>
          <Link href={pendingOnly ? "/cases?view=pending" : "/cases"}>查看全部<ArrowRight size={14}/></Link>
        </div>
        {loading ? <div className="desk-skeleton" role="status" aria-label="正在读取案件">{[1,2,3,4,5].map(n => <span key={n}/>)}</div>
          : failed ? <div className="desk-empty" role="alert"><CircleAlert /><strong>案件读取失败</strong><button className="button-secondary" onClick={() => setReload(value => value + 1)}><RefreshCw size={15}/>重新加载</button></div>
          : !recent.length ? <div className="desk-empty"><Inbox /><strong>{pendingOnly ? "暂无待确认案件" : "暂无案件"}</strong>
            {pendingOnly ? <button className="button-secondary" onClick={() => setPendingOnly(false)}>查看最近办理</button> : createCase}</div>
          : recent.map(row => <Link className="desk-row" key={row.case.id} href={`/cases/${row.case.id}`}>
            <span className="desk-row-copy"><strong>{row.case.title}</strong><small>{row.case.case_no || `LF-${row.case.id}`} · {row.case.case_type || "未分类"}</small></span>
            <span className="desk-stage" data-alert={!!row.pending_count}>{row.pending_count ? `${row.pending_count} 项待确认` : row.stage_label}</span>
            <time>{dateLabel(row)}</time><ChevronRight size={15}/>
          </Link>)}
      </section>
      <section className="desk-sheet desk-tools" aria-labelledby="desk-tool-title">
        <div className="desk-heading"><h2 id="desk-tool-title">证据工具</h2><Link href="/content-matters#history">核验记录<ArrowRight size={14} /></Link></div>
        {COMMON_TOOLS.map(({ href, label, icon: Icon }) => <Link key={href} className="desk-row" href={href} prefetch={false}>
          <span className="desk-tool-mark"><Icon size={20} strokeWidth={1.7} /></span>
          <strong>{label}</strong><ArrowUpRight size={16}/>
        </Link>)}
      </section>
    </div>
  </div>;
}
