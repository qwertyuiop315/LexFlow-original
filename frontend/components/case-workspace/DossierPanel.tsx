"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { BookOpen, ChevronDown, Library, RefreshCw, Search, Trash2 } from "lucide-react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { api, apiErrorMessage } from "@/lib/api";
import { LabelControls, LearningPanel, rankName, type Learning, type LearningAction, type LearningControls, type LearningLabel } from "./LearningPanel";
import { TransferPanel, type Transfer, type TransferAction } from "./TransferPanel";
import EvidencePanel, { RevokeFeedback, type EvidenceReview } from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

type Location = { document_id: number; version: number; start: number; end: number };
type Quote = Location & { passage_id: number; quote: string };
type Passage = Location & { text: string; previous: string; next: string };
type Entry = Quote & { date: string; subject: string; topic: string; amount: string; stance: string };
type Conflict = { left: number; right: number; reason: string; decision: "open" | "distinct" | "reviewed"; note: string };
type Hit = Quote & { score: number; terms: string[] };
type Turn = { query: string; answer: string; hits: Hit[] };
type ReviewMode = "local" | "model";
const kinds = { relevant: "相关材料", counter: "反向线索", difference: "差异对照" };
type AgentReport = {
  transfer_version?: number; rank_version: number; query: string; mode: ReviewMode; created_at: string; summary: string;
  coverage: { passages: number; windows: number; shards: number };
  steps: { role: string; detail: string }[];
  findings: { label: LearningLabel; priority: string; original_position: number; kind: keyof typeof kinds; reason: string; refs: Quote[] }[];
  warnings: string[];
};
type State = {
  status: "empty" | "stale" | "ready"; revision: string; message: string;
  documents: number; characters: number; segments: number; created_at: string | null;
  events: Entry[]; conflicts: Conflict[]; entities: { name: string; passage_ids: number[] }[];
  evidence_feedback?: EvidenceReview[]; feedback_count?: number;
  transfer?: Transfer; agent_reports: AgentReport[]; learning: Learning; limited: boolean; turns: Turn[]; reviewed_facts: number;
};
type SourceProps = { root: string; revision: string; onError: (e: unknown) => void };
type Review = (index: number, decision: Conflict["decision"], note: string) => void;
const decisions = { open: "待核对", distinct: "不同事项", reviewed: "已核对" };
const tabs = { questions: "案内问答", evidence: "证据核对", agents: "协同审查", timeline: "时间线", people: "相关主体", conflicts: "差异核对" };
type Tab = keyof typeof tabs;
const fmt = (n: number) => n.toLocaleString("zh-CN");
const location = (item: Location) =>
  `材料 #${item.document_id} · 脱敏 V${item.version} · 字符 ${item.start + 1}–${item.end}`;

function Source({ source, id, label = "查看上下文", quote }: {
  source: SourceProps; id: number; label?: string; quote?: Quote;
}) {
  const [open, setOpen] = useState(false);
  const [passage, setPassage] = useState<Passage | null>(null);
  const { root, revision, onError } = source;
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void api<Passage>(`${root}/passages/${id}?revision=${encodeURIComponent(revision)}`,
      { signal: controller.signal }).then((result) => {
        if (!controller.signal.aborted) setPassage(result);
      }).catch((e) => { if (!controller.signal.aborted) onError(e); });
    return () => controller.abort();
  }, [open, root, revision, id, onError]);

  // Offsets are Unicode code points in a confirmed copy, not UTF-16 code units.
  const chars = Array.from(passage?.text ?? "");
  const a = passage && quote ? quote.start - passage.start : -1;
  const b = passage && quote ? quote.end - passage.start : -1;
  const match = passage && quote && quote.document_id === passage.document_id && quote.version === passage.version
    && a >= 0 && b <= chars.length && a < b && chars.slice(a, b).join("") === quote.quote;
  return <div className={styles.source}>
    <button className={styles.link} type="button" aria-expanded={open}
      onClick={() => { setPassage(null); setOpen(!open); }}>
      <BookOpen size={15} />{open ? "收起上下文" : label}
    </button>
    {open && (passage ? <div className={styles.context}>
      <strong>脱敏副本上下文</strong>
      <small>{location(passage)}</small>
      {passage.previous && <p className={styles.muted}>{passage.previous}</p>}
      <p>{match ? <>{chars.slice(0, a).join("")}<mark>{quote.quote}</mark>{chars.slice(b).join("")}</> : passage.text}</p>
      {passage.next && <p className={styles.muted}>{passage.next}</p>}
    </div> : <span role="status">正在核对材料版本…</span>)}
  </div>;
}

function Citation({ item, source }: { item: Quote; source: SourceProps }) {
  return <div className={styles.cite}>
    <blockquote>{item.quote}</blockquote>
    <small>{location(item)}</small>
    <Source source={source} id={item.passage_id} quote={item} />
  </div>;
}

function RecordList<T>({ items, render, empty, size = 10 }: {
  items: T[]; render: (item: T, index: number) => ReactNode; empty: string; size?: number;
}) {
  const [count, setCount] = useState(size);
  if (!items.length) return <p className={styles.muted}>{empty}</p>;
  return <div className={styles.stack}>
    {items.slice(0, count).map(render)}
    {count < items.length && <button className="btn quiet sm" type="button"
      onClick={() => setCount(count + size)}>继续显示（剩余 {items.length - count} 项）</button>}
  </div>;
}

function Questions({ source, turns, onAsk, pending }: {
  source: SourceProps; turns: Turn[]; onAsk: (query: string) => void; pending: boolean;
}) {
  const [query, setQuery] = useState("");
  return <div className={styles.stack}>
    <form className={styles.ask} onSubmit={event => {
      event.preventDefault();
      if (query.trim() && !pending) onAsk(query.trim());
    }}>
      <input type="search" aria-label="本案问题" placeholder="例如，补充协议怎样约定交付日期？"
        maxLength={500} value={query} onChange={event => setQuery(event.target.value)} />
      <button className="button-primary" disabled={pending || !query.trim()}><Search size={16} />查本案</button>
    </form>
    <p className={styles.muted}>本案保留最近 20 轮问答，请使用脱敏称谓。可追问“还有反证吗”。未命中时仍需核对原件。</p>
    <RecordList items={[...turns].reverse()} size={5} empty="尚无提问。可输入事项、日期、金额或材料中的原话。"
      render={(turn, i) => <details className={styles.card} key={i} open={i === 0}>
        <summary>{turn.query}</summary>
        <div className={styles.stack}>
          <p className={styles.answer}>{turn.answer}</p>
          {turn.hits.map((hit, rank) => <div key={rank}>
            <strong>〔{rank + 1}〕{hit.terms.length ? hit.terms.slice(0, 3).join(" · ") : "相关片段"}</strong>
            <Citation source={source} item={hit} />
          </div>)}
        </div>
      </details>} />
  </div>;
}

function EventCard({ entry, source }: { entry: Entry; source: SourceProps }) {
  return <div className={styles.entry}>
    <div className={styles.line}>
      <strong>{entry.date || "日期待核"}</strong>
      <span>{[entry.subject, entry.topic, entry.amount, entry.stance].filter(Boolean).join(" · ")}</span>
    </div>
    <Citation item={entry} source={source} />
  </div>;
}

function Timeline({ events, source }: { events: Entry[]; source: SourceProps }) {
  const [filter, setFilter] = useState("");
  const q = filter.trim().toLowerCase();
  const matches = events.filter(e => [e.date, e.subject, e.topic, e.amount, e.stance, e.quote]
    .some(field => (field || "").toLowerCase().includes(q)));
  return <div className={styles.stack}>
    <div className={styles.line}>
      <input type="search" aria-label="筛选时间线" placeholder="筛选日期、主体、事项或金额"
        value={filter} onChange={e => setFilter(e.target.value)} />
      <span className={styles.muted}>{fmt(matches.length)} 条线索</span>
    </div>
    <RecordList key={q} items={matches} empty={q ? "没有符合筛选条件的事件。" : "尚未提取到事件线索。"}
      render={(entry, i) => <EventCard key={i} entry={entry} source={source} />} />
  </div>;
}

function AgentReviews({ reports, source, pending, onRun, learning, onLearn, transferPanel }: LearningControls & {
  transferPanel: ReactNode; reports: AgentReport[]; source: SourceProps;
  onRun: (query: string, mode: ReviewMode) => void;
}) {
  const [query, setQuery] = useState("");
  const [model, setModel] = useState(false);
  useEffect(() => { setModel(false); }, [source.revision]);
  return <div className={styles.stack}>
    <form className={styles.stack} onSubmit={event => {
      event.preventDefault();
      if (pending || !query.trim()) return;
      onRun(query.trim(), model ? "model" : "local");
      setModel(false);
      setQuery("");
    }}>
      <p>按争点分片检索全案，分别查找相关材料和反向线索，再交叉核对。请使用脱敏称谓。</p>
      <div className={styles.ask}>
        <input aria-label="审查争点" placeholder="例如，合同约定的交付日期是否变更？"
          value={query} maxLength={500} disabled={pending}
          onChange={event => { setQuery(event.target.value); setModel(false); }} />
        <button className="button-primary" disabled={pending || !query.trim()}>
          {model ? "发送并审查" : "本地审查"}
        </button>
      </div>
      <label className={styles.line}>
        <input type="checkbox" checked={model} disabled={pending || !query.trim()}
          onChange={event => setModel(event.target.checked)} />本次允许模型复核
      </label>
      <p className={model ? styles.warn : styles.muted}>
        本地审查不调用模型。允许模型复核后，有相关引文时才将问题和最多 24 条脱敏引文发送给当前模型服务商，最多发起 3 次逻辑调用，可能产生费用。模型复核失败时不保存本次报告。
      </p>
    </form>
    {learning && <LearningPanel key={String(learning.enabled)} learning={learning} pending={pending} onLearn={onLearn} />}
    {transferPanel}
    <div className={styles.line}><strong>审查报告</strong>
      <span className={styles.muted}>按案保留最近 5 份，保存差异核对会清除报告。结果需人工复核。</span>
    </div>
    <RecordList items={[...reports].reverse()} empty="尚无报告。输入争点后，先用本地审查核对引文。"
      render={(report, i) => <details key={report.created_at} className={styles.card} open={i === 0}>
        <summary>{report.query}{learning?.enabled && report.findings.some(f => f.priority) &&
          <span className={styles.badge}>优先复核 {report.findings.filter(f => f.priority).length} 组</span>}</summary>
        <div className={styles.stack}>
          <div className={styles.line}>
            <b>{report.mode === "local" ? "本地审查" : report.findings.length ? "模型复核" : "无相关引文，未调用模型"}</b>
            <span>生成时排序 · {report.transfer_version ? `跨案 V${report.transfer_version}` : rankName(report.rank_version)}</span>
            <time dateTime={report.created_at}>{new Date(report.created_at).toLocaleString("zh-CN")}</time>
            <span>{fmt(report.coverage.passages)} 个主段 · {fmt(report.coverage.windows)} 个跨段窗口 · {fmt(report.coverage.shards)} 个分片</span>
          </div>
          <p className={styles.answer}>{report.summary}</p>
          {report.warnings.map((warning, j) => <p key={j} className={styles.warn}>{warning}</p>)}
          <details className={styles.card}>
            <summary>查看审查过程</summary>
            {report.steps.map((step, j) => <div key={j} className={styles.entry}>
              <strong>{step.role}</strong><p>{step.detail}</p>
            </div>)}
          </details>
          {report.findings.map((finding, j) => <article key={j} className={styles.entry}>
            <div className={styles.line}>
              <strong>〔{j + 1}〕{kinds[finding.kind]}</strong>
              {!!(report.rank_version || report.transfer_version) && <span className={styles.muted}>基线第 {finding.original_position} 组</span>}
              {learning?.enabled && finding.priority && <span className={styles.badge}>优先复核 · {finding.priority}</span>}
              <span>{finding.reason}</span>
            </div>
            <div className={styles.pair}>
              {finding.refs.map((ref, k) => <Citation key={`${source.revision}-${k}`} item={ref} source={source} />)}
            </div>
            {learning?.enabled && <LabelControls learning={learning} pending={pending} onLearn={onLearn}
              label={finding.label} reportIndex={reports.length - i - 1} findingIndex={j} />}
          </article>)}
        </div>
      </details>} />
  </div>;
}

function Differences({ state, source, onReview, pending }: {
  state: State; source: SourceProps; onReview: Review; pending: boolean;
}) {
  const [onlyOpen, setOnlyOpen] = useState(false);
  const rows = state.conflicts.map((item, index) => ({ item, index }))
    .filter(({ item }) => !onlyOpen || item.decision === "open");
  return <div className={styles.stack}>
    <p className={styles.muted}>差异可能来自补充约定、不同事项或相反陈述。核对结果只在案件记忆中保存，不会自动采纳为事实。</p>
    {(state.agent_reports?.length > 0 || state.learning?.enabled || state.transfer?.receive || state.transfer?.contribute) && <p className={styles.warn}>保存核对将清除本案现有的协同审查报告、本案与跨案学习授权、标签和训练版本。请按更新后的核对结果重新审查。</p>}
    <label className={styles.line}><input type="checkbox" checked={onlyOpen}
      onChange={e => setOnlyOpen(e.target.checked)} />只看待核对</label>
    <RecordList items={rows} size={5} empty={onlyOpen ? "目前没有待核对的差异。" : "规则未发现可对比的差异，仍需人工核对。"}
      render={({ item, index }) => <article key={index} className={styles.card}>
        <div className={styles.line}><strong>{item.reason}</strong><span className={styles.badge}>{decisions[item.decision]}</span></div>
        <div className={styles.pair}>
          <EventCard entry={state.events[item.left]} source={source} />
          <EventCard entry={state.events[item.right]} source={source} />
        </div>
        <form className={styles.review} onSubmit={event => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          onReview(index, fields.get("decision") as Conflict["decision"], String(fields.get("note")).trim());
        }}>
          <select aria-label={`差异 ${index + 1} 核对结果`} name="decision" defaultValue={item.decision}>
            {Object.entries(decisions).map(([v, label]) => <option value={v} key={v}>{label}</option>)}
          </select>
          <input name="note" aria-label={`差异 ${index + 1} 核对说明`} defaultValue={item.note}
            maxLength={1000} placeholder="记录核对依据，请使用脱敏称谓" />
          <button type="submit" className="btn sm" disabled={pending}>保存核对</button>
        </form>
      </article>} />
  </div>;
}

function Dossier({ caseId }: { caseId: number }) {
  const root = `/cases/${caseId}/dossier`;
  const [state, setState] = useState<State | null>(null);
  const [tab, setTab] = useState<Tab>("questions");
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");
  const [notice, setNotice] = useState("");
  const request = useRef<AbortController | null>(null);
  const confirm = useConfirmation();

  const onError = useCallback((e: unknown) => {
    setState(null);
    setNotice("");
    setError(apiErrorMessage(e, "无法确认本案资料版本。请刷新案件记忆后重试。"));
  }, []);

  const run = useCallback(async (action: "build" | "ask" | "evidence/feedback" | "evidence/revoke" | "agents" | "review" | "clear" | "refresh" | `learning/${LearningAction}` | `transfer/${TransferAction}`, body?: object) => {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setNotice("");
    setPending(action);
    if (action === "refresh" || action === "clear" || action === "build") setState(null);
    try {
      let result = await api<State>(root + (action === "refresh" ? "" : "/" + action), {
        signal: controller.signal, ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
      });
      if (controller.signal.aborted) return;
      // A slow review response can arrive after revocation or clearance in another tab.
      if (action === "agents" || action.startsWith("evidence/") || action.startsWith("transfer/") || action.startsWith("learning/")) {
        result = await api<State>(root, { signal: controller.signal });
        if (controller.signal.aborted) return;
      }
      setState(result);
      if (action.startsWith("transfer/")) setNotice("已刷新跨案件排序学习状态。");
      if (action.startsWith("learning/") && result.status === "ready") setNotice("已刷新本案排序学习状态。");
      if (action === "clear" || action === "build") setTab("questions");
      if (action === "evidence/feedback" && result.status === "ready") setNotice("已保存本案核对反馈。");
      if (action === "evidence/revoke") setNotice("已撤销并清除本案核对反馈。");
      if (action === "review") setNotice("已保存核对结果。");
      if (action === "clear") setNotice("已清除本案记忆。");
    } catch (e) {
      if (!controller.signal.aborted) onError(e);
    } finally {
      if (request.current === controller) {
        request.current = null;
        setPending("");
      }
    }
  }, [root, onError]);

  useEffect(() => {
    void run("refresh");
    const recheck = () => { if (!document.hidden) void run("refresh"); };
    document.addEventListener("visibilitychange", recheck);
    return () => {
      document.removeEventListener("visibilitychange", recheck);
      request.current?.abort();
      request.current = null;
    };
  }, [run]);

  async function clear() {
    if (state && await confirm({
      title: "清除本案记忆？", description: "将清除本案索引、问答、证据核对反馈、协同审查报告、差异核对记录、本案与跨案学习授权、标签和训练版本。原始材料和事实复核不受影响。",
      confirmLabel: "确认清除记忆", cancelLabel: "保留记忆", tone: "destructive",
    })) await run("clear", { revision: state.revision });
  }

  const busy = Boolean(pending);
  const ready = state?.status === "ready";
  const revision = state?.revision ?? "";
  const source = { root, revision, onError };
  const onLearn = (action: LearningAction, values?: object) => void run(`learning/${action}`, {revision, ...values});
  const transferPanel = state?.transfer && <TransferPanel key={revision} caseId={caseId} transfer={state.transfer}
    pending={busy} localEnabled={!!state.learning?.enabled} localActive={!!state.learning?.active} stale={!ready}
    onTransfer={(action, values) => void run(`transfer/${action}`, { revision, ...values })} />;
  return <div className={styles.body} aria-busy={busy}>
    <div className={styles.toolbar}>
      <div role="status" className={styles.line}>
        {pending ? (pending === "transfer/train" ? "正在逐案留出评测…" : pending === "learning/train" ? "正在本地训练并评测…" : pending === "build" ? "正在整理已确认副本…" : pending === "agents" ? "正在检索材料并交叉核对…" : "正在核对案件记忆…") : notice}
        {ready && <><b>{state.documents} 份材料</b><span>{fmt(state.characters)} 字符</span>
          <span>{fmt(state.segments)} 段</span><span>{fmt(state.reviewed_facts)} 条已确认事实</span></>}
      </div>
      <div className={styles.line}>
        <button type="button" className="btn quiet sm" onClick={() => void run("refresh")} disabled={busy}>
          <RefreshCw size={15} />刷新记忆
        </button>
        {state && state.status !== "empty" && <button type="button" className="btn quiet sm"
          onClick={() => void clear()} disabled={busy}><Trash2 size={15} />清除记忆</button>}
      </div>
    </div>
    {error && <p role="alert" className={styles.warn}>{error} 请刷新记忆，核实最新结果后再操作。</p>}
    {state && !ready && <div className={styles.stack}>
      {state.status === "stale" && <strong className={styles.warn}>记忆已失效，旧结果已隐藏。重建会替换旧问答、证据核对反馈、协同审查报告和差异核对记录，并重置排序学习，请先确认最新材料。</strong>}
      <RevokeFeedback count={state.feedback_count ?? 0} disabled={busy} revoke={()=>void run("evidence/revoke",{revision})} />
      {state.learning?.enabled && <LearningPanel stale learning={state.learning} pending={busy} onLearn={onLearn} />}
      {transferPanel}
      {state.message && <p>{state.message}</p>}
      <p className={styles.muted}>从本案已确认的脱敏副本建立索引，整理事件和可能存在的差异。索引、问题及核对记录保存在本案，可随时清除。</p>
      <div><button type="button" className="button-primary" disabled={busy} onClick={() => void run("build", { revision })}>
        {state.status === "stale" ? "重建案件记忆" : "建立案件记忆"}
      </button></div>
    </div>}
    {ready && <>
      {state.message && <p className={styles.muted}>{state.message}</p>}
      {state.limited && <p className={styles.warn}>线索数量达到展示上限，以下列表可能不完整。请结合检索和原件继续核查。</p>}
      <div className={styles.tabs} role="group" aria-label="案件记忆视图">
        {(Object.keys(tabs) as Tab[]).map(key => <button type="button" key={key} aria-pressed={tab === key}
          onClick={() => setTab(key)}>{tabs[key]}
          {key === "conflicts" && <span>{state.conflicts.filter(c => c.decision === "open").length}</span>}
        </button>)}
      </div>
      <div key={tab === "agents" ? "agents" : revision} className={styles.stack}>
        {tab === "questions" && <Questions source={source} turns={state.turns} pending={busy}
          onAsk={query => void run("ask", { revision, query })} />}
        {tab === "agents" && <AgentReviews transferPanel={transferPanel} learning={state.learning} onLearn={onLearn} reports={state.agent_reports ?? []} source={source} pending={busy}
          onRun={(query, mode) => void run("agents", { revision, query, mode })} />}
        {tab === "evidence" && <EvidencePanel root={root} revision={revision} pending={busy} saved={state.evidence_feedback ?? []} onError={onError}
          citation={item=><Citation source={source} item={item} />} write={(action,body)=>void run(`evidence/${action}`,{revision,...body})} />}
        {tab === "timeline" && <Timeline events={state.events} source={source} />}
        {tab === "people" && <>
          <p className={styles.muted}>按材料中的称谓归集。相同称谓可能指向不同主体，请查看上下文。</p>
          <RecordList items={state.entities} empty="尚未提取到相关主体。"
            render={(entry, i) => <details className={styles.card} key={i}>
              <summary>{entry.name} · {entry.passage_ids.length} 段</summary>
              <RecordList items={entry.passage_ids} empty="暂无片段"
                render={id => <Source key={id} source={source} id={id} label={`查看片段 #${id}`} />} />
            </details>} />
        </>}
        {tab === "conflicts" && <Differences source={source} state={state} pending={busy}
          onReview={(index, decision, note) => void run("review", { revision, index, decision, note })} />}
      </div>
    </>}
  </div>;
}

export default function DossierPanel({ caseId, refreshKey }: { caseId: number; refreshKey: string }) {
  const [open, setOpen] = useState(false);
  return <section className={styles.panel} aria-label="案件记忆">
    <button type="button" className={styles.toggle} aria-expanded={open} onClick={() => setOpen(!open)}>
      <Library size={19} /><strong>案件记忆</strong><span>查材料 · 理时间线 · 核对差异</span><ChevronDown size={16} />
    </button>
    {open && <Dossier key={`${caseId}:${refreshKey}`} caseId={caseId} />}
  </section>;
}
