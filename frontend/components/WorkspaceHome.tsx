"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, BriefcaseBusiness, FileText, Inbox, Plus, Scale, ShieldCheck } from "lucide-react";
import { api, type CaseOverview } from "@/lib/api";
import { COMMON_TOOLS } from "@/lib/navigation";

type WorkspaceMode = "corporate" | "lawyer";

const GUIDES = {
  default: {
    title: "办理流程",
    steps: ["导入材料", "确认事实", "研究争点", "形成文书"],
  },
  corporate: {
    title: "法务流程",
    steps: ["事项登记", "内容检测", "线索复核", "材料整理"],
  },
  lawyer: {
    title: "律师流程",
    steps: ["案件信息", "证据审阅", "争点研究", "法律文书"],
  },
};

export function WorkspaceHome({ mode }: { mode?: WorkspaceMode }) {
  const [rows, setRows] = useState<CaseOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<CaseOverview[]>("/cases/overview").then((data) => { if (active) setRows(data); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "案件加载失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  const current = rows.filter((row) => !row.case.deleted_at);
  const recent = [...current].sort((a, b) => {
    const time = (row: CaseOverview) => new Date(row.latest_action_at || row.case.created_at).getTime();
    return time(b) - time(a);
  }).slice(0, 5);
  const metrics = [
    { label: "办理中案件", value: current.filter((row) => row.case.status !== "归档").length, icon: BriefcaseBusiness, href: "/cases" },
    { label: "待确认事项", value: current.reduce((sum, row) => sum + row.pending_count, 0), icon: Inbox, href: "/cases" },
    { label: "已形成文书的案件", value: current.filter((row) => row.case.report_version > 0 || row.legal_document_count > 0).length, icon: FileText, href: "/legal-docs" },
  ];
  const guide = GUIDES[mode || "default"];
  return <div className={`workbench-home${mode ? " workbench-mode-home" : ""}`}>
    <header className="home-heading">
      <div><h1>{mode === "corporate" ? "企业法务工作台" : mode === "lawyer" ? "执业律师工作台" : "工作台"}</h1></div>
      <div className="home-heading-actions">
        {mode && <Link href="/cases/new" className="button-secondary"><Plus size={16} />新建案件</Link>}
        <Link href={mode === "corporate" ? "/content-matters" : mode === "lawyer" ? "/cases" : "/cases/new"} className="button-primary">
          {mode ? <>{mode === "corporate" ? "内容核验" : "办理案件"}<ArrowRight size={16} /></> : <><Plus size={16} />新建案件</>}
        </Link>
      </div>
    </header>
    <nav className="home-mode-entries" aria-label="工作模式入口">
      <Link href="/corporate" className={`home-mode-entry${mode === "corporate" ? " is-selected" : ""}`} aria-current={mode === "corporate" ? "page" : undefined}>
        <ShieldCheck size={22} className="home-mode-entry-icon" /><span className="home-mode-entry-copy"><strong>企业法务</strong></span><ArrowUpRight size={18} />
      </Link>
      <Link href="/lawyer" className={`home-mode-entry${mode === "lawyer" ? " is-selected" : ""}`} aria-current={mode === "lawyer" ? "page" : undefined}>
        <Scale size={22} className="home-mode-entry-icon" /><span className="home-mode-entry-copy"><strong>执业律师</strong></span><ArrowUpRight size={18} />
      </Link>
    </nav>
    <section className="home-content-entry"><div><h2>内容核验任务</h2></div><Link href="/content-matters" className="button-primary">新建任务<ArrowRight size={16}/></Link></section>
    <section className="home-tools" aria-labelledby="home-tools-title">
      <div className="home-section-heading"><h2 id="home-tools-title">证据工具</h2></div>
      <div className="home-tool-grid">{COMMON_TOOLS.map((tool, index) => {
        const Icon = tool.icon;
        return <Link href={tool.href} className="home-tool-card" key={tool.href} aria-label={tool.label} prefetch={false}>
          <div className="home-tool-top"><span className={`home-tool-icon home-tool-icon-${index}`}><Icon size={23} strokeWidth={1.6} /></span><ArrowUpRight size={17} /></div>
          <h3>{tool.label}</h3><span className="home-tool-action">{tool.href === "/ocr" ? "识别文字" : tool.href === "/vision" ? "定位画面" : tool.href === "/audio" ? "检测录音" : "检测内容"}<ArrowRight size={14} /></span>
        </Link>;
      })}</div>
    </section>
    <section className="home-metrics" aria-label="案件概况">{metrics.map((metric) => {
      const Icon = metric.icon;
      return <Link href={metric.href} key={metric.label}><Icon size={18} /><span>{metric.label}</span><strong>{loading || error ? "—" : metric.value}</strong></Link>;
    })}</section>
    <div className="home-work-grid">
      <section className="home-recent" aria-labelledby="home-recent-title">
        <div className="home-section-heading"><h2 id="home-recent-title">继续办理</h2><Link href="/cases">全部案件<ArrowRight size={14} /></Link></div>
        {error ? <div className="home-empty" role="alert"><Inbox size={25} /><strong>案件读取失败</strong><p>{error}</p><Link href="/cases" className="button-secondary">前往案件管理</Link></div>
          : loading ? <div className="home-empty" role="status">正在读取案件…</div>
          : !recent.length ? <div className="home-empty"><BriefcaseBusiness size={27} /><strong>暂无案件</strong><Link href="/cases/new" className="button-secondary">新建案件<Plus size={14} /></Link></div>
          : <div className="home-case-list">{recent.map((row) => <Link href={`/cases/${row.case.id}`} className="home-case-row" key={row.case.id}>
            <span className="home-case-icon"><BriefcaseBusiness size={17} /></span><span className="home-case-copy"><strong>{row.case.title}</strong><small>{row.case.case_no || `LF-${row.case.id}`} · {row.case.case_type}</small></span>
            <span className="home-case-stage">{row.stage_label}</span>{row.pending_count > 0 && <span className="home-pending">{row.pending_count} 项待确认</span>}<ArrowUpRight size={16} />
          </Link>)}</div>}
      </section>
      <aside className="home-guide" aria-labelledby="home-guide-title"><h2 id="home-guide-title">{guide.title}</h2>
        <ol>{guide.steps.map((title, index) => <li key={title}><span>{index + 1}</span><div><strong>{title}</strong></div></li>)}</ol>
        
      </aside>
    </div>
  </div>;
}
