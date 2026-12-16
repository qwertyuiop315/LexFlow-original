"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft, ArrowRight, AudioLines, Check, ChevronRight, Download, FileText, Film, FolderOpen,
  LoaderCircle, RefreshCw, ScanFace, Search, ShieldCheck,
} from "lucide-react";
import { API_BASE, api, apiAccessHeaders, apiErrorMessage, isNetworkError } from "@/lib/api";
import { downloadMatterBrief, type ContentMatter, type ContentScenario } from "@/lib/content-matters";
import { downloadForensicFile } from "@/lib/forensics";
import { downloadBlob } from "@/lib/local-vision";

type TaskRow = { case_id: number; title: string; scenario_id: string };
import { EvidenceCards, type Explanation } from "@/components/EvidenceCards";
type RecordItem = ContentMatter["records"][number] & {
  explanation?: Explanation | null;
  kind?: string;
  source_sha256?: string;
  result_sha256?: string;
  latest_review?: { decision: string; reviewer: string; note: string; reviewed_at: string } | null;
};
type Matter = Omit<ContentMatter, "records" | "documents"> & {
  records: RecordItem[];
  documents: (ContentMatter["documents"][number] & { report_id?: string | null })[];
};

const decisions: Record<string, string> = { needs_more: "需要补充材料", confirmed: "采纳", rejected: "不采纳" };
const sceneIcons: Record<string, typeof Film> = { "video-reuse": Film, "voice-misuse": AudioLines, "face-misuse": ScanFace };

function errorText(error: unknown, fallback: string) {
  if (isNetworkError(error)) return "无法连接服务，请检查网络后重试。";
  const message = apiErrorMessage(error, fallback);
  return message.startsWith("<") ? fallback : message;
}

// Background refreshes never override a newer read after a review.
function useMatterData<T>(path: string, watch = false) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const request = useRef<AbortController | null>(null);
  const refresh = useCallback(async (silent = false) => {
    if (silent && request.current) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    if (!silent) setLoading(true);
    try {
      const value = await api<T>(path, { signal: controller.signal });
      if (!controller.signal.aborted) {
        setData(value);
        setError("");
      }
    } catch (cause) {
      if (!controller.signal.aborted) setError(errorText(cause, "读取失败，请重试。"));
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setLoading(false);
      }
    }
  }, [path]);

  useEffect(() => {
    void refresh();
    const sync = () => { if (document.visibilityState === "visible") void refresh(true); };
    const timer = watch && process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET !== "vercel" ? setInterval(sync, 8000) : undefined;
    if (watch) window.addEventListener("focus", sync);
    return () => {
      request.current?.abort();
      request.current = null;
      if (timer !== undefined) clearInterval(timer);
      window.removeEventListener("focus", sync);
    };
  }, [refresh, watch]);
  return { data, error, loading, refresh };
}

function ReadState({ error, loading, refresh }: { error: string; loading: boolean; refresh: () => void }) {
  return error ? (
    <div className="matter-alert" role="alert">
      {error}
      <button className="button-secondary" disabled={loading} onClick={() => refresh()}>{loading ? "重试中…" : "重试"}</button>
    </div>
  ) : (
    <div className="matter-empty" role="status"><LoaderCircle className="animate-spin" size={18} />正在读取…</div>
  );
}

function SceneIcon({ id }: { id: string }) {
  const Icon = sceneIcons[id] || ShieldCheck;
  return <span className="matter-icon"><Icon aria-hidden size={21} strokeWidth={1.65} /></span>;
}

function NewMatter({ scenarios }: { scenarios: ContentScenario[] }) {
  const router = useRouter();
  const [selected, setSelected] = useState("");
  const [title, setTitle] = useState("");
  const [facts, setFacts] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setSelected(new URLSearchParams(window.location.search).get("scenario") || "video-reuse");
  }, []);
  const scenario = scenarios.find(item => item.id === selected) || scenarios[0];

  async function create(event: FormEvent) {
    event.preventDefault();
    if (busy || !title.trim() || !scenario) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<ContentMatter>("/content-matters", {
        method: "POST", body: JSON.stringify({ scenario_id: scenario.id, title: title.trim(), facts: facts.trim() }),
      });
      router.push("/content-matters/" + result.case_id);
    } catch (cause) {
      setError(errorText(cause, "创建任务失败。"));
      setBusy(false);
    }
  }

  if (!scenario) return <p className="matter-empty">暂无核验场景</p>;
  return (
    <form className="matter-form" onSubmit={create}>
      <div className="matter-scenes" role="group" aria-label="选择核验场景">
        {scenarios.map(item => (
          <button key={item.id} type="button" aria-pressed={scenario.id === item.id}
            onClick={() => setSelected(item.id)} disabled={busy}>
            <SceneIcon id={item.id} />
            <strong>{item.title}</strong>
            {scenario.id === item.id && <Check className="matter-selection" aria-hidden size={15} />}
          </button>
        ))}
      </div>
      <div className="matter-materials" aria-live="polite">
        <h3>所需材料</h3>
        <ul>{scenario.materials.map(name => <li key={name}>{name}</li>)}</ul>
      </div>
      <label>任务名称
        <input value={title} onChange={event => setTitle(event.target.value)} maxLength={255} required disabled={busy}
          placeholder="填写作品名称或案件简称" />
      </label>
      <label>已知情况
        <textarea value={facts} onChange={event => setFacts(event.target.value)} maxLength={20000} rows={3}
          placeholder="权属、授权范围与传播情况（选填）" disabled={busy} />
      </label>
      {error && <p className="matter-alert" role="alert">{error}</p>}
      <button className="button-primary" disabled={busy || !title.trim()}>
        {busy ? <>创建中…<LoaderCircle size={16} className="animate-spin" /></> : <>创建任务<ArrowRight size={16} /></>}
      </button>
    </form>
  );
}

function TaskHistory({ scenarios }: { scenarios: ContentScenario[] }) {
  const tasks = useMatterData<TaskRow[]>("/content-matters");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const rows = tasks.data || [];
  const names = new Map(scenarios.map(item => [item.id, item.title]));
  const keyword = query.trim().toLowerCase();
  const matching = rows.filter(row =>
    (!kind || row.scenario_id === kind) &&
    ["LF-" + row.case_id, row.title, names.get(row.scenario_id)].join(" ").toLowerCase().includes(keyword)
  );
  return (
    <section className="matter-panel matter-history" id="history">
      <div className="matter-bar">
        <h2>继续核验</h2>
        {tasks.data && <span className="matter-meta" role="status">
          {kind || keyword ? matching.length + " / " : ""}{rows.length} 项
        </span>}
      </div>
      {!tasks.data ? <ReadState {...tasks} /> : rows.length ? <>
        <div className="matter-search">
          <label>
            <Search size={16} aria-hidden />
            <input type="search" aria-label="查找任务" placeholder="任务名称或编号" value={query} onChange={e => setQuery(e.target.value)} />
          </label>
          <select value={kind} onChange={e => setKind(e.target.value)} aria-label="筛选核验场景" disabled={!scenarios.length}>
            <option value="">全部场景</option>
            {scenarios.map(item => <option value={item.id} key={item.id}>{item.title}</option>)}
          </select>
        </div>
        {matching.length ? <ul className="matter-list">
          {matching.map(row => (
            <li key={row.case_id}>
              <Link href={"/content-matters/" + row.case_id} prefetch={false}>
                <SceneIcon id={row.scenario_id} />
                <span><strong>{row.title}</strong>
                  <small>LF-{row.case_id}{names.has(row.scenario_id) && <> · {names.get(row.scenario_id)}</>}</small>
                </span>
                <ChevronRight size={16} aria-hidden />
              </Link>
            </li>
          ))}
        </ul> : <div className="matter-empty">未找到匹配任务
          <button type="button" className="button-secondary" onClick={() => { setKind(""); setQuery(""); }}>清除筛选</button>
        </div>}
      </> : <div className="matter-empty"><FolderOpen size={26} />尚无核验任务</div>}
    </section>
  );
}

export function ContentMatterHome() {
  const catalog = useMatterData<ContentScenario[]>("/content-matters/scenarios");
  return (
    <div className="content-matters">
      <header className="matter-heading">
        <h1>内容核验任务</h1>
        <a className="matter-jump button-secondary" href="#history">继续核验<ArrowRight size={15} /></a>
      </header>
      <div className="matter-grid">
        <section className="matter-panel">
          <h2>新建任务</h2>
          {catalog.data ? <NewMatter scenarios={catalog.data} /> : <ReadState {...catalog} />}
        </section>
        <TaskHistory scenarios={catalog.data || []} />
      </div>
    </div>
  );
}

async function downloadEvidence(record: RecordItem, comparison: boolean) {
  if (!comparison) return downloadForensicFile({ id: record.run_id, filename: record.title }, "zip");
  const response = await fetch(API_BASE + "/vision/comparisons/runs/" + encodeURIComponent(record.run_id) + "/download?format=zip", {
    headers: apiAccessHeaders(), cache: "no-store",
  });
  if (!response.ok) throw new Error("比对记录导出失败，请刷新进度后重试。");
  downloadBlob(await response.blob(), "LexFlow-Comparison-" + record.run_id + ".zip");
}

async function downloadReviewOriginal(record: RecordItem, index?: number) {
  if (index === undefined) return downloadForensicFile({ id: record.run_id, filename: record.title }, "original");
  const response = await fetch(`${API_BASE}/vision/comparisons/runs/${encodeURIComponent(record.run_id)}/original?index=${index}`, { headers: apiAccessHeaders(), cache: "no-store" });
  if (!response.ok) throw new Error("无法校验并读取原件。");
  downloadBlob(await response.blob(), `LexFlow-${record.run_id}-${index < 0 ? "source" : "target-"+(index+1)}.media`);
}

function ExportButton({ action, label }: { action: () => Promise<void>; label: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    if (busy) return;
    setBusy(true);
    setError("");
    try { await action(); }
    catch (cause) { setError(errorText(cause, "导出失败，请重试。")); }
    finally { setBusy(false); }
  }
  return <>
    <button className="button-secondary" onClick={run} disabled={busy}>
      {busy ? <LoaderCircle className="animate-spin" size={15} /> : <Download size={15} />}
      {busy ? "正在导出…" : label}
    </button>
    {error && <p className="matter-alert" role="alert">{error}</p>}
  </>;
}

function RecordCard({ record, comparison, refresh, hidden }: {
  record: RecordItem; comparison: boolean; refresh: () => Promise<void>; hidden: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [reviewer, setReviewer] = useState("");
  const [decision, setDecision] = useState("needs_more");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [choice, setChoice] = useState<Explanation | null>(null);
  const [mode, setMode] = useState("");
  const explanation = choice || record.explanation;
  async function suggest() {
    setBusy(true); setError("");
    try {
      const value = await api<{mode: string; explanation: Explanation}>(`/v1/evidence-artifacts/${record.id}/advice`, {method: "POST", body: JSON.stringify({strategy: "ai", expected_result_sha256: record.result_sha256})});
      setChoice(value.explanation);
      setMode(value.mode === "llm_selected" ? "模型选择了复核建议；检测数值未变。" : "模型不可用或输出无效，使用规则建议。");
    } catch (cause) { setError(errorText(cause, "获取建议失败，规则报告仍可使用。")); }
    finally { setBusy(false); }
  }
  const confirmed = record.status === "confirmed";
  const latest = record.latest_review;
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !reviewer.trim() || !note.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api("/evidence-artifacts/" + record.id + "/reviews", {
        method: "POST", body: JSON.stringify({ reviewer: reviewer.trim(), decision, note: note.trim(), explanation_sha256: explanation?.sha256, explanation_tip: explanation?.tip }),
      });
      setOpen(false);
      setNote("");
      setDecision("needs_more");
      setSaved(true);
      await refresh();
      setChoice(null); setMode("");
    } catch (cause) {
      setError(errorText(cause, "复核保存失败。"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="matter-record" hidden={hidden}>
      <div className="matter-bar">
        <h3>{record.title}</h3>
        <span className="matter-badge" data-confirmed={confirmed}>
          {confirmed ? "案件已确认" : latest?.decision === "needs_more" ? "待补材料" : "待确认"}
        </span>
      </div>
      <p>{record.conclusion}</p>
      {explanation && <section><EvidenceCards report={explanation} />
        <p><button type="button" disabled={busy} onClick={() => void suggest()}>让模型建议复核顺序</button>（仅发送匿名类别，不发送原件）</p>
        {mode && <p role="status">{mode}</p>}
        {!open && error && <p role="alert">{error}</p>}
      </section>}
      <details className="matter-details">
        <summary>核验信息 · #{record.id}</summary>
        <dl>
          {record.engine && <><dt>引擎</dt><dd>{record.engine}</dd></>}
          <dt>记录编号</dt><dd>{record.run_id}</dd>
          {record.source_sha256 && <><dt>原件 SHA-256</dt><dd>{record.source_sha256}</dd></>}
          {record.result_sha256 && <><dt>结果 SHA-256</dt><dd>{record.result_sha256}</dd></>}
        </dl>
      </details>
      {latest && <div className="matter-opinion">
        <strong>最近复核 · {decisions[latest.decision] || latest.decision}</strong>
        <span>{latest.reviewer} · {latest.reviewed_at?.slice(0, 10)}</span>
        {latest.note && <p>{latest.note}</p>}
      </div>}
      {saved && <span className="matter-saved" role="status"><Check size={15} />复核意见已保存</span>}
      <div className="matter-actions">
        {!open && <button className="button-secondary" disabled={busy} onClick={() => {
          setOpen(true); setSaved(false); setError("");
        }}>{latest || confirmed ? "追加复核" : "复核此记录"}</button>}
        {explanation && (comparison ? explanation.original_sha256.map((_, index) => <ExportButton key={index}
          label={index ? `待比原件 ${index}` : "回看来源原件"} action={() => downloadReviewOriginal(record, index - 1)} />)
          : <ExportButton label="回看检测原件" action={() => downloadReviewOriginal(record)} />)}
        <ExportButton label="证据包 ZIP" action={() => downloadEvidence(record, comparison)} />
      </div>
      {open && <form className="matter-form matter-review" onSubmit={submit} aria-label={"复核 " + record.title}>
        <div className="matter-fields">
          <label>复核人
            <input autoFocus value={reviewer} onChange={e => setReviewer(e.target.value)} maxLength={120} required disabled={busy} />
          </label>
          <label>复核决定
            <select value={decision} onChange={e => setDecision(e.target.value)} disabled={busy}>
              {Object.entries(decisions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
        </div>
        {confirmed && decision !== "confirmed" && <small>{explanation ? "此决定会取消本解释在后续文书中的采纳，不改变已归档文书。" : "追加意见不会撤销案件确认。"}</small>}
        <label>复核意见
          <textarea value={note} onChange={e => setNote(e.target.value)} maxLength={4000} rows={3} required disabled={busy} />
        </label>
        {error && <p className="matter-alert" role="alert">{error}</p>}
        <div className="matter-actions">
          <button className="button-primary" disabled={busy || !reviewer.trim() || !note.trim()}>
            {busy ? "正在保存…" : "保存案件复核"}
          </button>
          <button type="button" className="button-secondary" onClick={() => setOpen(false)} disabled={busy}>取消</button>
        </div>
      </form>}
    </article>
  );
}

function legalLink(matter: Matter, record: RecordItem) {
  const query = new URLSearchParams({ matter: String(matter.case_id), reference: matter.scenario.reference });
  query.set(matter.scenario.id === "video-reuse" ? "comparison" : "forensic", record.run_id);
  return "/legal-docs?" + query;
}

function MatterView({ id }: { id: number }) {
  const task = useMatterData<Matter>("/content-matters/" + id, true);
  const [source, setSource] = useState("");
  const [filter, setFilter] = useState("all");
  const matter = task.data;
  const ready = Boolean(matter);
  useEffect(() => {
    if (ready && window.location.hash === "#review") document.getElementById("review")?.scrollIntoView();
  }, [ready]);
  if (!matter) return <div className="content-matters">
    <Link className="matter-back" href="/content-matters"><ArrowLeft size={15} />内容核验任务</Link>
    <ReadState {...task} />
  </div>;

  const { metrics, records, milestones, scenario, documents, tool_href } = matter;
  const confirmed = records.filter(record => record.status === "confirmed");
  const pending = records.length - confirmed.length;
  const chosen = confirmed.find(record => record.run_id === source) || confirmed[confirmed.length - 1];
  const legalHref = chosen ? legalLink(matter, chosen) : "";
  const caseHref = "/cases/" + id;
  const current = milestones.find(step => !step.done);
  const counts: Record<string, string> = {
    originals: metrics.originals + " 份材料", analysis: metrics.analyses + " 条记录",
    review: metrics.confirmed + " 条已确认", document: metrics.documents + " 份已归档",
  };
  const tabs = [
    { id: "all", label: "全部", total: records.length },
    { id: "pending", label: "待确认", total: pending },
    { id: "confirmed", label: "已确认", total: confirmed.length },
  ];
  const selected = tabs.some(tab => tab.id === filter && tab.total) ? filter : "all";
  const reviewFilter = () => setFilter(pending ? "pending" : "all");
  const nextHref = current?.id === "document" ? legalHref : current?.id === "review" ? "#review" : current?.href || caseHref;
  const nextAction = current?.id === "document" ? "形成法律文书" : current?.id === "review" ? "复核记录" :
    current ? scenario.action : "查看完整案件";

  return (
    <div className="content-matters">
      <Link className="matter-back" href="/content-matters"><ArrowLeft size={15} />内容核验任务</Link>
      <header className="matter-heading">
        <div>
          <div className="matter-meta">LF-{id} · {scenario.title}</div>
          <h1>{matter.title}</h1>
        </div>
        <button className="button-secondary" onClick={() => void task.refresh()} disabled={task.loading}>
          <RefreshCw size={15} className={task.loading ? "animate-spin" : ""} />刷新进度
        </button>
      </header>
      {task.error && <ReadState {...task} />}
      <section className="matter-progress">
        <nav aria-label="任务办理进度">
          {milestones.map((step, index) => {
            const href = step.id === "document" ? legalHref : step.id === "review" ? (records.length ? "#review" : "") : step.href;
            const content = <>
              <span className="matter-step-icon">{step.done ? <Check aria-label="已完成" size={17} /> : String(index + 1).padStart(2, "0")}</span>
              <span><strong>{step.title}</strong><small>{counts[step.id]}</small></span>
            </>;
            return href ? (
              <Link key={step.id} href={href} className="matter-step" data-done={step.done}
                aria-current={step === current ? "step" : undefined} onClick={step.id === "review" ? () => setFilter("all") : undefined}>
                {content}
              </Link>
            ) : <span key={step.id} className="matter-step" aria-disabled="true">{content}</span>;
          })}
        </nav>
        <div className="matter-next">
          <div>
            <small>{milestones.filter(step => step.done).length} / {milestones.length} 个环节已完成</small>
            <h2>{current ? "下一步 · " + current.title : matter.state === "ready" ? "核验完成" : "检查记录完整性"}
              {current?.id === "review" && "（" + pending + " 条待确认）"}
            </h2>
          </div>
          <Link className="button-primary" href={nextHref} onClick={current?.id === "review" ? reviewFilter : undefined}>
            {nextAction}<ArrowRight size={15} />
          </Link>
        </div>
      </section>
      {!!matter.unavailable_artifact_ids.length && <div className="matter-alert" role="alert">
        原件或结果校验未通过，未计入进度（#{matter.unavailable_artifact_ids.join("、#")}）
        <Link className="button-secondary" href={tool_href}>重新核验</Link>
      </div>}
      <div className="matter-grid">
        <section className="matter-panel" id="review">
          <div className="matter-bar">
            <h2>核验记录</h2>
            {!!records.length && <Link className="matter-back" href={tool_href}>新增核验<ArrowRight size={15} /></Link>}
          </div>
          {records.length ? <>
            <div className="matter-filters" role="group" aria-label="按案件确认状态筛选">
              {tabs.map(tab => <button key={tab.id} aria-pressed={selected === tab.id} disabled={!tab.total}
                onClick={() => setFilter(tab.id)}>{tab.label} {tab.total}</button>)}
            </div>
            {records.map(record => <RecordCard key={record.id} record={record} comparison={scenario.id === "video-reuse"}
              refresh={task.refresh} hidden={selected !== "all" && (selected === "confirmed") !== (record.status === "confirmed")} />)}
          </> : <div className="matter-empty"><ShieldCheck size={27} strokeWidth={1.5} />暂无核验记录</div>}
        </section>
        <aside className="matter-side">
          <section className="matter-panel matter-delivery">
            <h2>文书与导出</h2>
            {documents.map(doc => doc.report_id ? (
              <Link className="matter-report" key={doc.id} href={"/legal-docs?matter=" + id + "&report=" + encodeURIComponent(doc.report_id)}>
                <FileText size={16} />{doc.title}<ChevronRight size={15} />
              </Link>
            ) : <p className="matter-report" key={doc.id}><FileText size={16} />{doc.title}</p>)}
            {confirmed.length > 1 && <label>文书引用记录
              <select value={chosen.run_id} onChange={event => setSource(event.target.value)}>
                {confirmed.map(record => <option key={record.id} value={record.run_id}>#{record.id} · {record.title}</option>)}
              </select>
            </label>}
            {chosen ? (
              <Link href={legalHref} className="button-secondary">形成法律文书<ArrowRight size={15} /></Link>
            ) : <p className="matter-meta">确认核验记录后可形成文书</p>}
            <div className="matter-exports">
              {chosen?.explanation && <Link href={`/counsel?case=${id}&evidence=${chosen.id}`} className="button-secondary">律师建议与初稿</Link>}
              <ExportButton label="导出任务简报" action={() => downloadMatterBrief(id)} />
              <ExportButton label="JSON" action={() => downloadMatterBrief(id, "json")} />
            </div>
          </section>
          <section className="matter-panel matter-delivery">
            <h2>案件材料</h2>
            {matter.facts && <details className="matter-details">
              <summary>已知情况</summary><p>{matter.facts}</p>
            </details>}
            <ul className="matter-requirements">{scenario.materials.map(material => <li key={material}>{material}</li>)}</ul>
            <Link href={"/ocr?matter=" + id} className="button-secondary">补充扫描材料<ArrowRight size={15} /></Link>
            <Link href={caseHref} className="button-secondary">查看完整案件<FolderOpen size={15} /></Link>
          </section>
        </aside>
      </div>
    </div>
  );
}

export function ContentMatterDetail({ id }: { id: number }) {
  return <MatterView key={id} id={id} />;
}
