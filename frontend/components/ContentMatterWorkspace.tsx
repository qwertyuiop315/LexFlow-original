"use client";

import "./content-matters.css";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft, ArrowRight, ArrowUpRight, AudioLines, Check, Download, FileText, Film, FolderOpen,
  LoaderCircle, Plus, RefreshCw, ScanFace, Search, ShieldCheck,
} from "lucide-react";
import { API_BASE, api, apiAccessHeaders, apiErrorMessage, isNetworkError } from "@/lib/api";
import { downloadMatterBrief, type ContentMatter, type ContentScenario } from "@/lib/content-matters";
import { downloadForensicFile } from "@/lib/forensics";
import { downloadBlob } from "@/lib/local-vision";
import type { Tone } from "@/lib/tone";
import { EvidenceCards, type Explanation } from "@/components/EvidenceCards";
import { Rail } from "@/components/shell/Rail";
import { Nil, Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";

type TaskRow = { case_id: number; title: string; scenario_id: string };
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
/** 每个场景固定一种颜色和图标，新建、列表、详情三处一致。 */
const SCENES: Record<string, { icon: typeof Film; tone: "ok" | "near" | "miss" }> = {
  "video-reuse": { icon: Film, tone: "ok" },
  "voice-misuse": { icon: AudioLines, tone: "near" },
  "face-misuse": { icon: ScanFace, tone: "miss" },
};
const sceneOf = (id: string) => SCENES[id] || { icon: ShieldCheck, tone: "ok" as const };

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
  return error ? <ErrorState message={error} onRetry={loading ? undefined : () => refresh()} /> : <LoadingState label="正在读取" />;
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

  if (!scenario) return <Nil title="还没有可用的核验场景" />;
  return (
    <form className="matter-new" onSubmit={create}>
      <div className="matter-scenes" role="group" aria-label="选择核验场景">
        {scenarios.map((item, index) => {
          const { icon: Icon, tone } = sceneOf(item.id);
          const on = scenario.id === item.id;
          return <div key={item.id} className={`matter-scene block-${tone} rv`} data-on={on} style={{ "--i": index } as CSSProperties}>
            <button type="button" aria-pressed={on} aria-label={item.title} onClick={() => setSelected(item.id)} disabled={busy} />
            <h2 aria-hidden="true">{item.title}</h2>
            <div className="matter-materials" aria-live="polite">{on && <>
              <h3>所需材料</h3>
              <ul>{item.materials.map(name => <li key={name}>{name}</li>)}</ul>
            </>}</div>
            <Icon aria-hidden="true" strokeWidth={1.35} />
          </div>;
        })}
      </div>
      <div className="matter-create card">
        <label className="field"><span>任务名称</span>
          <input value={title} onChange={event => setTitle(event.target.value)} maxLength={255} required disabled={busy}
            placeholder="填写作品名称或案件简称" />
        </label>
        <label className="field grow"><span>已知情况</span>
          <textarea value={facts} onChange={event => setFacts(event.target.value)} maxLength={20000} rows={4}
            placeholder="权属、授权范围与传播情况（选填）" disabled={busy} />
        </label>
        {error && <p className="ban bad" role="alert">{error}</p>}
        <button className="button-primary" disabled={busy || !title.trim()}>
          {busy ? <><LoaderCircle className="animate-spin" />创建中</> : <><Plus />创建任务</>}
        </button>
      </div>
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
    <section className="matter-history" id="history" aria-label="继续核验">
      <header>
        <h2>继续核验</h2>
        {!!rows.length && <>
          <span role="status">{kind || keyword ? `${matching.length} / ${rows.length}` : rows.length} 项</span>
          <label className="find"><Search aria-hidden /><input type="search" aria-label="查找任务" placeholder="任务名称或编号" value={query} onChange={event => setQuery(event.target.value)} /></label>
          {!!scenarios.length && <Seg small label="筛选核验场景" value={kind} onChange={setKind}
            options={[{ value: "", label: "全部" }, ...scenarios.map(item => ({ value: item.id, label: item.title }))]} />}
        </>}
      </header>
      {!tasks.data ? <ReadState {...tasks} />
        : !rows.length ? <Nil title="还没有核验任务" />
        : !matching.length ? <Nil title="没有匹配的任务"><button type="button" className="button-secondary" onClick={() => { setKind(""); setQuery(""); }}>清除筛选</button></Nil>
        : <ul className="matter-wall">
          {matching.map((row, index) => {
            const { icon: Icon, tone } = sceneOf(row.scenario_id);
            return <li key={row.case_id} className="rv" style={{ "--i": Math.min(index, 16) } as CSSProperties}>
              <Link className="matter-card card" data-tone={tone} href={"/content-matters/" + row.case_id} prefetch={false}>
                <small>LF-{row.case_id}</small>
                <strong>{row.title}</strong>
                <span><Pip tone={tone} />{names.get(row.scenario_id) || "内容核验"}<Icon aria-hidden="true" strokeWidth={1.5} /></span>
              </Link>
            </li>;
          })}
        </ul>}
    </section>
  );
}

export function ContentMatterHome() {
  const catalog = useMatterData<ContentScenario[]>("/content-matters/scenarios");
  return (
    <div className="content-matters">
      <header className="page-heading">
        <Title>内容核验任务</Title>
      </header>
      {catalog.data ? <NewMatter scenarios={catalog.data} /> : <ReadState {...catalog} />}
      <TaskHistory scenarios={catalog.data || []} />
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
    <button type="button" className="btn sm" onClick={run} disabled={busy}>
      {busy ? <LoaderCircle className="animate-spin" /> : <Download />}
      {busy ? "正在导出" : label}
    </button>
    {error && <p className="ban bad" role="alert">{error}</p>}
  </>;
}

const recordTone = (record: RecordItem): Tone => record.status === "confirmed" ? "ok" : record.latest_review?.decision === "needs_more" ? "miss" : "near";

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
    <article className="matter-record" hidden={hidden} aria-label={record.title}>
      <div className="matter-finding">
        <span className={`chip ${recordTone(record)}`}>{confirmed ? "案件已确认" : latest?.decision === "needs_more" ? "待补材料" : "待确认"}</span>
        <h2>{record.title}</h2>
        <p className="matter-conclusion">{record.conclusion}</p>
        <dl aria-label={`核验信息 #${record.id}`}>
          {record.engine && <div><dt>引擎</dt><dd>{record.engine}</dd></div>}
          <div><dt>记录编号</dt><dd><code>{record.run_id}</code></dd></div>
          {record.source_sha256 && <div><dt>原件 SHA-256</dt><dd><code>{record.source_sha256}</code></dd></div>}
          {record.result_sha256 && <div><dt>结果 SHA-256</dt><dd><code>{record.result_sha256}</code></dd></div>}
        </dl>
        {explanation && <EvidenceCards report={explanation} action={<>
          <button type="button" className="btn sm" disabled={busy} onClick={() => void suggest()}>让模型建议复核顺序</button>
          <small>仅发送匿名类别，不发送原件</small>
        </>}>
          {mode && <p role="status">{mode}</p>}
          {!open && error && <p className="ban bad" role="alert">{error}</p>}
        </EvidenceCards>}
        <div className="matter-export">
          <ExportButton label="证据包 ZIP" action={() => downloadEvidence(record, comparison)} />
          {explanation && (comparison ? explanation.original_sha256.map((_, index) => <ExportButton key={index}
            label={index ? `待比原件 ${index}` : "来源原件"} action={() => downloadReviewOriginal(record, index - 1)} />)
            : <ExportButton label="检测原件" action={() => downloadReviewOriginal(record)} />)}
        </div>
      </div>
      <aside className="note matter-note">
        {!open ? <>
          <h3>{latest ? `最近复核：${decisions[latest.decision] || latest.decision}` : "还没有复核意见"}</h3>
          {latest && <p>{latest.note}</p>}
          {latest && <small>{latest.reviewer} · {latest.reviewed_at?.slice(0, 10)}</small>}
          <footer>
            {saved && <span role="status"><Check />复核意见已保存</span>}
            <button type="button" className="btn" disabled={busy} onClick={() => { setOpen(true); setSaved(false); setError(""); }}>{latest || confirmed ? "追加复核" : "复核此记录"}</button>
          </footer>
        </> : <form onSubmit={submit} aria-label={"复核 " + record.title}>
          <label className="field"><span>复核决定</span>
            <select value={decision} onChange={event => setDecision(event.target.value)} disabled={busy}>
              {Object.entries(decisions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <label className="field"><span>复核人</span>
            <input autoFocus value={reviewer} onChange={event => setReviewer(event.target.value)} maxLength={120} required disabled={busy} />
          </label>
          <label className="field"><span>复核意见</span>
            <textarea value={note} onChange={event => setNote(event.target.value)} maxLength={4000} rows={4} required disabled={busy} />
          </label>
          {confirmed && decision !== "confirmed" && <small>{explanation ? "保存后，后续文书不再引用这份解释。已归档的文书不变。" : "追加意见不会撤销案件确认。"}</small>}
          {error && <p className="ban bad" role="alert">{error}</p>}
          <footer>
            <button type="button" className="btn quiet" onClick={() => setOpen(false)} disabled={busy}>取消</button>
            <button className="button-primary" disabled={busy || !reviewer.trim() || !note.trim()}>{busy ? "正在保存" : "保存案件复核"}</button>
          </footer>
        </form>}
      </aside>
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
  const [active, setActive] = useState<number | null>(null);
  const matter = task.data;
  const ready = Boolean(matter);
  useEffect(() => {
    if (ready && window.location.hash === "#review") document.getElementById("review")?.scrollIntoView();
  }, [ready]);
  const visible = useMemo(() => {
    const records = matter?.records || [];
    const shown = filter === "all" ? records : records.filter(record => (record.status === "confirmed") === (filter === "confirmed"));
    return shown.length ? shown : records;
  }, [filter, matter]);
  const back = <Link className="btn quiet sm matter-back" href="/content-matters"><ArrowLeft />内容核验任务</Link>;
  if (!matter) return <div className="content-matters">{back}<div className="mt-3"><ReadState {...task} /></div></div>;

  const { metrics, records, milestones, scenario, documents, tool_href } = matter;
  const confirmed = records.filter(record => record.status === "confirmed");
  const pending = records.length - confirmed.length;
  const chosen = confirmed.find(record => record.run_id === source) || confirmed[confirmed.length - 1];
  const legalHref = chosen ? legalLink(matter, chosen) : "";
  const caseHref = "/cases/" + id;
  const current = milestones.find(step => !step.done);
  const done = milestones.filter(step => step.done).length;
  const broken = matter.unavailable_artifact_ids;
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
  // 没点过记录时，先摆第一条待确认的
  const shown = visible.find(record => record.id === active) || visible.find(record => record.status !== "confirmed") || visible[0];
  const reviewFilter = () => setFilter(pending ? "pending" : "all");
  const nextHref = current?.id === "document" ? legalHref : current?.id === "review" ? "#review" : current?.href || caseHref;
  const nextAction = current?.id === "document" ? "形成法律文书" : current?.id === "review" ? "复核记录" :
    current ? scenario.action : "查看完整案件";
  const stepHref = (step: Matter["milestones"][number]) => step.id === "document" ? legalHref : step.id === "review" ? (records.length ? "#review" : "") : step.href;
  const tone = broken.length ? "miss" : current?.id === "review" ? "near" : "ok";
  const { icon: Icon } = sceneOf(scenario.id);

  return (
    <div className="content-matters">
      <header className="page-heading matter-head">
        <div className="min-w-0">
          <Title>{matter.title}</Title>
          <p><Icon aria-hidden="true" />{scenario.title}<span>LF-{id}</span></p>
        </div>
        <div className="acts">
          {back}
          <button type="button" className="button-secondary" onClick={() => void task.refresh()} disabled={task.loading}>
            <RefreshCw className={task.loading ? "animate-spin" : ""} />刷新进度
          </button>
        </div>
      </header>
      {task.error && <div className="mb-4"><ReadState {...task} /></div>}
      <div className="matter-board">
        <section className={`matter-steps block-${tone}`}>
          <p className="matter-count"><b className="n">{done}</b><span>/ {milestones.length} 个环节<br />已完成</span></p>
          <nav aria-label="任务办理进度">
            {milestones.map((step, index) => {
              const href = stepHref(step);
              const content = <>
                <i data-done={step.done}>{step.done ? <Check aria-label="已完成" /> : index + 1}</i>
                <strong>{step.title}</strong><small>{counts[step.id]}</small>
              </>;
              return href ? (
                <Link key={step.id} href={href} aria-current={step === current ? "step" : undefined}
                  onClick={step.id === "review" ? () => setFilter("all") : undefined}>{content}</Link>
              ) : <span key={step.id} aria-disabled="true">{content}</span>;
            })}
          </nav>
          {!!broken.length && <p role="alert">#{broken.join("、#")} 的原件或结果校验没通过，未计入进度。</p>}
          <footer>
            <h2>{current ? "下一步：" + current.title : matter.state === "ready" ? "核验完成" : "记录需要重新核验"}
              {current?.id === "review" && <small>{pending} 条待确认</small>}
            </h2>
            {broken.length ? <Link className="btn" href={tool_href}>重新核验<ArrowRight /></Link>
              : <Link className="btn" href={nextHref} onClick={current?.id === "review" ? reviewFilter : undefined}>{nextAction}<ArrowRight /></Link>}
          </footer>
        </section>

        <div className="min-w-0">
          <section className="matter-stage card" id="review" aria-label="核验记录">
            {shown ? <>
              <header>
                <Seg small label="按案件确认状态筛选" value={selected} onChange={setFilter}
                  options={tabs.map(tab => ({ value: tab.id, disabled: !tab.total, label: <>{tab.label}<small>{tab.total}</small></> }))} />
                <Link className="btn quiet sm" href={tool_href}><Plus />新增核验</Link>
              </header>
              {visible.length > 1 && <div className="matter-pills" role="group" aria-label="选择核验记录">
                {visible.map(record => <button key={record.id} type="button" aria-pressed={record === shown} onClick={() => setActive(record.id)}><Pip tone={recordTone(record)} />{record.title}</button>)}
              </div>}
              {records.map(record => <RecordCard key={record.id} record={record} comparison={scenario.id === "video-reuse"} refresh={task.refresh} hidden={record !== shown} />)}
            </> : <Nil title="还没有核验记录"><Link className="button-primary" href={tool_href}>{scenario.action}<ArrowRight /></Link></Nil>}
          </section>

          <div className="matter-cards">
            <section className="card">
              <h2>文书与导出</h2>
              {documents.map(doc => doc.report_id ? (
                <Link className="matter-doc" key={doc.id} href={"/legal-docs?matter=" + id + "&report=" + encodeURIComponent(doc.report_id)}>
                  <FileText /><span>{doc.title}</span><ArrowUpRight />
                </Link>
              ) : <p className="matter-doc" key={doc.id}><FileText /><span>{doc.title}</span></p>)}
              {confirmed.length > 1 && <label className="field"><span>文书引用记录</span>
                <select value={chosen.run_id} onChange={event => setSource(event.target.value)}>
                  {confirmed.map(record => <option key={record.id} value={record.run_id}>#{record.id} · {record.title}</option>)}
                </select>
              </label>}
              {!chosen && !documents.length && <p className="text-ink-3">确认核验记录后可形成文书</p>}
              <footer>
                {chosen && <Link href={legalHref} className="btn sm main">形成法律文书<ArrowRight /></Link>}
                {chosen?.explanation && <Link href={`/counsel?case=${id}&evidence=${chosen.id}`} className="btn sm">律师建议与初稿</Link>}
                <ExportButton label="任务简报" action={() => downloadMatterBrief(id)} />
                <ExportButton label="JSON" action={() => downloadMatterBrief(id, "json")} />
              </footer>
            </section>
            <section className="card">
              <h2>案件材料</h2>
              <ul>{scenario.materials.map(material => <li key={material}><Pip tone="none" />{material}</li>)}</ul>
              {matter.facts && <details><summary>已知情况</summary><p>{matter.facts}</p></details>}
              <footer>
                <Link href={"/ocr?matter=" + id} className="btn sm">补充扫描材料</Link>
                <Link href={caseHref} className="btn sm"><FolderOpen />查看完整案件</Link>
              </footer>
            </section>
          </div>
        </div>
      </div>
      <Rail label="核验环节" items={milestones.map(step => {
        const href = stepHref(step);
        return { key: step.id, label: step.title, title: `${step.title}：${counts[step.id]}`, href: href || undefined, disabled: !href, current: step === current, tone: (step.done ? "ok" : step === current ? "near" : "none") as Tone };
      })} next={{ label: nextAction, href: nextHref, onSelect: reviewFilter }} />
    </div>
  );
}

export function ContentMatterDetail({ id }: { id: number }) {
  return <MatterView key={id} id={id} />;
}
