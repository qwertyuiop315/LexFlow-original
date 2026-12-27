"use client";

import "./home.css";
import Link from "next/link";
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { ArrowRight, Plus, RefreshCw, ShieldCheck, Inbox } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { caseActivityTime, hasPendingReview, loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { CASE_STAGES, hasDocuments, needsAttention, toneMix } from "@/lib/case-stages";
import { COMMON_TOOLS } from "@/lib/navigation";
import type { WorkspaceMode } from "@/lib/workspace-mode";
import { CaseRadar } from "./CaseRadar";
import { CaseTile } from "./CaseTile";
import { Rail } from "./shell/Rail";
import { Count, Nil, Pip, Trio } from "./ui/Display";
import { Seg } from "./ui/Slide";
import { useWorkspaceMode } from "./WorkspaceMode";

const DAY = 86_400_000;

const STATS = [
  { id: "all", label: "全部案件", tone: "ok", match: () => true },
  { id: "pending", label: "待确认", tone: "near", match: hasPendingReview },
  { id: "attention", label: "需处理", tone: "miss", match: needsAttention },
  { id: "documents", label: "已有文书", tone: "draft", match: hasDocuments },
] as const;

/** 三件最该知道的事，都从真实数据里算，算不出来就不显示。 */
function facts(rows: CaseOverview[]) {
  const open = rows.filter((row) => !hasDocuments(row) && caseActivityTime(row));
  const oldest = open.reduce<CaseOverview | null>((worst, row) => !worst || caseActivityTime(row) < caseActivityTime(worst) ? row : worst, null);
  const heaviest = rows.reduce<CaseOverview | null>((most, row) => row.pending_count > (most?.pending_count || 0) ? row : most, null);
  const unassigned = open.filter((row) => !row.case.handler?.trim());
  const days = oldest ? Math.floor((Date.now() - caseActivityTime(oldest)) / DAY) : 0;
  return [
    heaviest && { key: "heavy", name: "待确认最多", value: `${heaviest.pending_count} 项`, row: heaviest },
    unassigned.length > 0 && { key: "unassigned", name: "没有承办人", value: `${unassigned.length} 件`, row: unassigned[0] },
    oldest && { key: "oldest", name: "最久没动", value: days ? `${days} 天` : "今天", row: oldest },
  ].filter((item): item is { key: string; name: string; value: string; row: CaseOverview } => !!item);
}

export function WorkspaceHome({ mode }: { mode?: WorkspaceMode }) {
  const { mode: saved } = useWorkspaceMode();
  const role = mode || saved;
  const [rows, setRows] = useState<CaseOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [recentView, setRecentView] = useState<"all" | "pending">("all");
  const [today, setToday] = useState("");
  useEffect(() => {
    const updateDate = () => setToday(new Date().toLocaleDateString("zh-CN", { month: "long", day: "numeric", weekday: "long" }));
    updateDate();
    const timer = window.setInterval(updateDate, 60000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    loadCaseOverviews(controller.signal).then((data) => {
      if (!controller.signal.aborted) setRows(data.sort(recentFirst));
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const ready = !loading && !failed;
  const counts = useMemo(() => Object.fromEntries(STATS.map((item) => [item.id, rows.filter(item.match).length])), [rows]);
  const highlights = useMemo(() => facts(rows), [rows]);
  const recent = (recentView === "pending" ? rows.filter(hasPendingReview) : rows).slice(0, 8);
  const corporate = role === "corporate";
  const pending = counts.pending || 0;
  const headline = !rows.length ? null : counts.attention ? { count: counts.attention, tone: "miss", lines: ["件案件", "需要处理"] }
    : pending ? { count: pending, tone: "near", lines: ["件案件", "等你确认"] }
    : { count: rows.length, tone: "ok", lines: ["件案件", "都在推进"] };

  const createCase = (main: boolean) => <Link key="case" className={main ? "button-primary" : "button-secondary"} href="/cases/new"><Plus />新建案件</Link>;
  const verify = (main: boolean) => <Link key="verify" className={main ? "button-primary" : "button-secondary"} href="/content-matters"><ShieldCheck />新建核验任务</Link>;
  const review = <Link key="review" className="button-secondary" href="/cases?view=pending"><Inbox />审阅案件</Link>;

  const stages = CASE_STAGES.map((stage) => {
    const inStage = rows.filter((row) => row.stage_code === stage.code);
    return { key: stage.code, label: stage.label, href: `/cases?stage=${stage.code}`, title: `${stage.label}：${inStage.length} 件`, mix: toneMix(inStage) };
  });

  return <div className="home-desk">
    <section className="ov" aria-label="案件概况">
      <div className="ov-l">
        <div className="ov-name"><h1>{corporate ? "企业法务工作台" : role === "lawyer" ? "执业律师工作台" : "工作台"}</h1><time suppressHydrationWarning>{today}</time></div>
        {loading ? <div className="huge is-wait" role="status"><Trio /><span>正在读取案件</span></div>
          : failed ? <div className="huge is-wait" role="alert"><Trio quiet /><span>案件读取失败</span></div>
          : headline ? <p className={`huge s-${headline.tone}`}><b className="n plate"><Count value={headline.count} /></b><span>{headline.lines[0]}<br />{headline.lines[1]}</span></p>
          : <p className="huge s-ok"><b className="n plate">0</b><span>还没有<br />案件</span></p>}

        <nav className="desk-stats" aria-label="案件数量">{STATS.map((item) => {
          const count = counts[item.id];
          return <Link key={item.id} href={item.id === "all" ? "/cases" : `/cases?view=${item.id}`} data-stat={item.id} className={`s-${item.tone}`} style={{ "--g": ready ? Math.max(1, count) : 1 } as CSSProperties}>
            <span><Pip tone={item.tone} />{item.label}</span><strong><Count value={ready ? count : null} /></strong><i />
          </Link>;
        })}</nav>

        {ready && highlights.length > 0 && <div className="facts">{highlights.map((item, index) => <Link key={item.key} className="card rv" style={{ "--i": index + 6 } as CSSProperties} href={`/cases/${item.row.case.id}`}>
          <small>{item.name}</small><b>{item.value}</b><span>{item.row.case.title}</span>
        </Link>)}</div>}

        <div className="desk-actions acts">
          {failed ? <button type="button" className="button-primary" onClick={() => setReload((value) => value + 1)}><RefreshCw />重新加载</button>
            : corporate ? [verify(true), createCase(false)] : role === "lawyer" ? [createCase(true), review] : [createCase(true), verify(false)]}
        </div>
      </div>
      <div className="ov-r"><CaseRadar rows={rows} /></div>
    </section>

    <section className="desk-tools" aria-labelledby="desk-tool-title">
      <header><h2 id="desk-tool-title">证据工具</h2><Link className="btn quiet" href="/content-matters#history">核验记录<ArrowRight /></Link></header>
      <div>{COMMON_TOOLS.map(({ href, label, description, icon: Icon }, index) => <Link key={href} className="desk-row card" data-n={index} href={href} prefetch={false}>
        <strong>{label}</strong><small>{description}</small><Icon strokeWidth={1.5} aria-hidden="true" />
      </Link>)}</div>
    </section>

    <section className="desk-recent" aria-label="近期案件" aria-busy={loading}>
      <header><h2>{recentView === "pending" ? "待确认" : "最近办理"}</h2>
        <Seg small label="筛选近期案件" value={recentView} onChange={setRecentView} options={[{ value: "all", label: "最近办理" }, { value: "pending", label: "待确认" }]} />
        <Link className="btn quiet" href={recentView === "pending" ? "/cases?view=pending" : "/cases"}>查看全部<ArrowRight /></Link>
      </header>
      {ready && (recent.length ? <ul className="tiles">{recent.map((row, index) => <li key={row.case.id} style={{ "--i": index } as CSSProperties}><CaseTile row={row} /></li>)}</ul>
        : <Nil title={recentView === "pending" ? "没有待确认的案件" : "还没有案件"}>{recentView === "all" && createCase(true)}</Nil>)}
    </section>
    <Rail label="办理阶段" items={stages} next={{ label: "案件", ariaLabel: "全部案件", href: "/cases" }} />
  </div>;
}
