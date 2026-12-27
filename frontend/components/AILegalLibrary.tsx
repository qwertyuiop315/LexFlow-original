"use client";

import "./ai-legal-library.css";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Download, FileText, FolderOpen, FolderPlus, LoaderCircle, Map, Scale } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api, apiErrorMessage, type CaseOverview, type CaseItem } from "@/lib/api";
import { downloadLegalDocument, type AILegalCase, type AILegalCatalog, type AILegalDocument } from "@/lib/ai-legal";
import { Pip } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";

const RIGHTS = { unknown: "待核实", owned: "委托人主张享有权利", authorized: "已取得许可", none: "尚未取得相关权利" };
const sourceName = (id: string) => id === "ip" ? "最高法典型案例" : id === "voice" ? "法院案例库资料" : "公开来源";

export function AILegalLibrary({ variant = "cases", matters = [], onArchive }: {
  variant?: "cases" | "documents";
  matters?: CaseOverview[];
  onArchive?: () => void;
}) {
  const router = useRouter();
  const [catalog, setCatalog] = useState<AILegalCatalog | null>(null);
  const [selected, setSelected] = useState("cn-shanghai-ai-face-copyright");
  const [template, setTemplate] = useState("case-analysis");
  const [document, setDocument] = useState<AILegalDocument | null>(null);
  const preview = useRef<HTMLElement>(null);
  const picks = useRef<HTMLDivElement>(null);
  const [retry, setRetry] = useState(0);
  const [matterId, setMatterId] = useState("");
  const [form, setForm] = useState({ matter_title: "", client: "", opponent: "", facts: "" });
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [attachment, setAttachment] = useState<number | null>(null);
  const [technical, setTechnical] = useState<{ forensic_run_id?: string; comparison_run_id?: string; label: string } | null>(null);
  const [technicalPending, setTechnicalPending] = useState(false);
  const [reportPending, setReportPending] = useState(false);
  const [technicalError, setTechnicalError] = useState(false);
  const [rightsStatus, setRightsStatus] = useState<NonNullable<AILegalDocument["rights_status"]>>("unknown");
  useEffect(() => {
    setError("");
    const params = new URLSearchParams(window.location.search);
    const requested = !retry && params.get("reference");
    if (requested) setSelected(requested);
    if (!retry && params.get("matter")) setMatterId(params.get("matter")!);
    const abort = new AbortController();
    const requestedMatter=params.get("matter");
    if(!retry&&requestedMatter&&/^[1-9]\d{0,8}$/.test(requestedMatter)&&!params.get("report")){
      api<CaseItem>(`/cases/${requestedMatter}`,{signal:abort.signal}).then(value=>{
        if(!abort.signal.aborted)setForm(previous=>({...previous,matter_title:value.title,facts:value.raw_facts||"",client:value.claimant==="待识别"?"":value.claimant,opponent:value.employer==="待识别"?"":value.employer}));
      }).catch(cause=>{if(!abort.signal.aborted)setError(apiErrorMessage(cause, "读取失败，请重试。"));});
    }
    const reportId = !retry && params.get("report");
    setReportPending(Boolean(reportId));
    if (reportId) api<AILegalDocument>(`/legal-workbench/documents/${reportId}`, { signal: abort.signal }).then(value => {
      setDocument(value); setSelected(value.reference_case_id); setTemplate(value.template_id);
      if (value.inputs) setForm(value.inputs);
      setRightsStatus(value.rights_status || "unknown");
      const comparison = value.technical_records?.find(record => record.kind === "video_comparison");
      const forensic = value.technical_records?.find(record => record.kind === "content_detection");
      if (comparison || forensic) setTechnical({ comparison_run_id: comparison?.id, forensic_run_id: forensic?.id,
        label: [comparison && "视频比对记录", forensic && "内容检测记录"].filter(Boolean).join("；") });
      if (params.get("matter")) setAttachment(Number(params.get("matter")));
    }).catch(cause => { if (!abort.signal.aborted) setError(apiErrorMessage(cause, "读取失败，请重试。")); })
      .finally(() => { if (!abort.signal.aborted) setReportPending(false); });
    const forensicId = params.get("forensic");
    const comparisonId = params.get("comparison");
    const tasks: Promise<unknown>[] = [];
    if (forensicId || comparisonId) setTechnical(null);
    setTechnicalPending(Boolean(forensicId || comparisonId)); setTechnicalError(false);
    if (forensicId) tasks.push(api<{ id: string; filename: string; state: string; summary: { title: string } }>(`/vision/forensics/runs/${forensicId}`, { signal: abort.signal }).then(value => {
      if (value.state !== "complete") throw new Error("该检测记录尚未完成");
      setTechnical(previous => ({ ...previous, forensic_run_id: value.id, label: previous ? `${previous.label}；${value.filename} · ${value.summary.title}` : `${value.filename} · ${value.summary.title}` }));
    }).catch(cause => { if (!abort.signal.aborted) { setError(apiErrorMessage(cause, "读取失败，请重试。")); setTechnicalError(true); } }));
    if (comparisonId) tasks.push(api<{ id: string; source: { filename: string }; state: string }>(`/vision/comparisons/runs/${comparisonId}`, { signal: abort.signal }).then(value => {
      if (value.state !== "complete") throw new Error("该视频比对尚未完成");
      setTechnical(previous => ({ ...previous, comparison_run_id: value.id, label: previous ? `${previous.label}；${value.source.filename}` : `${value.source.filename} · 视频比对记录` }));
    }).catch(cause => { if (!abort.signal.aborted) { setError(apiErrorMessage(cause, "读取失败，请重试。")); setTechnicalError(true); } }));
    void Promise.allSettled(tasks).then(() => { if (!abort.signal.aborted) setTechnicalPending(false); });
    api<AILegalCatalog>("/legal-workbench/catalog", { signal: abort.signal }).then(setCatalog).catch(cause => { if (!abort.signal.aborted) setError(apiErrorMessage(cause, "读取失败，请重试。")); });
    return () => abort.abort();
  }, [variant, retry]);
  useEffect(() => {
    if (document && catalog) preview.current?.scrollIntoView({ block: "start" });
  }, [document, catalog]);
  // 白色滑块跟到当前案例或模板
  useLayoutEffect(() => {
    const root = picks.current;
    if (!root) return;
    const place = () => {
      const on = root.querySelector<HTMLElement>('[aria-pressed="true"]');
      root.style.setProperty("--sy", `${on?.offsetTop ?? 0}px`);
      root.style.setProperty("--sh", `${on?.offsetHeight ?? 0}px`);
    };
    place();
    // 窄屏时模板和案例横着排，把当前项带进可视范围
    const on = root.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (on && root.scrollWidth > root.clientWidth) root.scrollTo({ left: on.offsetLeft - (root.clientWidth - on.offsetWidth) / 2 });
    const resize = new ResizeObserver(place);
    resize.observe(root);
    return () => resize.disconnect();
  }, [catalog, selected, template]);
  const current = catalog?.cases.find(item => item.id === selected);
  function invalidate() { setDocument(null); setAttachment(null); }
  function changeForm(value: typeof form) { setForm(value); invalidate(); }
  async function openMatter() {
    if (!current || busy) return;
    setBusy("open"); setError("");
    try { const result = await api<{ case_id: number }>(`/legal-workbench/cases/${current.id}/open`, { method: "POST" }); router.push(`/cases/${result.case_id}`); }
    catch (cause) { setError(apiErrorMessage(cause, "工作区创建失败")); }
    finally { setBusy(""); }
  }
  async function generate() {
    if (!current || busy || technicalPending || reportPending || technicalError) return;
    setBusy("generate"); setError("");
    try {
      const result = await api<{ report: AILegalDocument; attachment: { matter_case_id: number } | null }>("/legal-workbench/documents", {
        method: "POST", body: JSON.stringify({ reference_case_id: current.id, template_id: template, ...form, matter_case_id: matterId ? Number(matterId) : null,
          forensic_run_id: technical?.forensic_run_id, comparison_run_id: technical?.comparison_run_id, rights_status: rightsStatus }),
      });
      setDocument(result.report); setAttachment(result.attachment?.matter_case_id || null);
      if (result.attachment) onArchive?.();
    } catch (cause) { setError(apiErrorMessage(cause, "文书生成失败")); }
    finally { setBusy(""); }
  }
  async function download(format: "md" | "json" | "txt" | "pdf" | "docx") {
    if (!document || busy) return;
    setBusy("download"); setError("");
    try { await downloadLegalDocument(document.id, format); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "文书导出失败"); }
    finally { setBusy(""); }
  }
  const label = variant === "cases" ? "AI 案件实务" : "AI 案件文书";
  const working = busy === "generate" || technicalPending || reportPending;
  const cells = [form.matter_title, form.client, form.opponent, form.facts].map(value => !!value.trim());
  const filled = cells.filter(Boolean).length;
  const alert = error && <div className="ban bad" role="alert">{error}</div>;
  if (!catalog) return <section className="law-library" aria-label={label}>
    {error ? <ErrorState message={error} onRetry={() => setRetry(n => n + 1)} /> : <LoadingState label="正在读取法律资料" />}
  </section>;

  return <section className="law-library" aria-label={label}>
    {variant === "cases" ? <>
      {alert}
      <div className="law-board">
        <div className="law-list block-ok">
          <p className="law-count"><b className="n">{catalog.cases.length}</b><span>个公开案例</span></p>
          <div ref={picks} role="group" aria-label="选择 AI 法律案例">{catalog.cases.map((item, index) => <button key={item.id} type="button" aria-pressed={item.id === selected} onClick={() => setSelected(item.id)}>
            <i>{index + 1}</i><span><small>{item.topic}</small><strong>{item.title}</strong></span>
          </button>)}</div>
          <Link href="/ai-case-map" className="btn glass sm"><Map />案例地图</Link>
        </div>
        {current && <CaseStage key={current.id} item={current} catalog={catalog} action={
          <button type="button" className="button-primary" disabled={Boolean(busy)} onClick={() => void openMatter()}>{busy === "open" ? <LoaderCircle className="animate-spin" /> : <FolderPlus />}建立案件</button>
        } />}
      </div>
    </> : <>
      <div className="law-draft">
        <aside className="law-side block-ok">
          <p className="law-count"><b className="n">{filled}</b><span>/ {cells.length} 项<br />已填</span></p>
          <span className="law-cells" aria-hidden="true">{cells.map((on, index) => <i key={index} data-on={on} />)}</span>
          <div ref={picks} className="law-templates" role="group" aria-label="选择文书模板">{catalog.templates.map(item => <button key={item.id} type="button" aria-pressed={template === item.id} disabled={Boolean(busy)} onClick={() => { setTemplate(item.id); invalidate(); }}>
            <FileText strokeWidth={1.6} /><strong>{item.title}</strong><small>{item.kind}</small>
          </button>)}</div>
        </aside>
        <div className="law-form card">
          {technical && <div className="ban ok law-technical"><FileText /><span>{technical.label}</span>
            <button type="button" className="btn sm" disabled={Boolean(busy) || reportPending} onClick={() => { setTechnical(null); setRightsStatus("unknown"); invalidate(); }}>移除记录</button>
          </div>}
          <div className="law-fields">
            <label className="field"><span>事项名称</span><input disabled={Boolean(busy)} value={form.matter_title} maxLength={255} onChange={event => changeForm({ ...form, matter_title: event.target.value })} /></label>
            <label className="field"><span>归入案件</span><select disabled={Boolean(busy)} aria-label="文书归入案件" value={matterId} onChange={event => { setMatterId(event.target.value); invalidate(); }}>
              <option value="">独立文书</option>{matters.map(item => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}
            </select></label>
            <label className="field"><span>委托人</span><input disabled={Boolean(busy)} value={form.client} maxLength={150} onChange={event => changeForm({ ...form, client: event.target.value })} /></label>
            <label className="field"><span>相对方</span><input disabled={Boolean(busy)} value={form.opponent} maxLength={150} onChange={event => changeForm({ ...form, opponent: event.target.value })} /></label>
            <label className={`field ${technical ? "" : "wide"}`}><span>参考案例</span><select aria-label="选择文书参考案例" value={selected} disabled={Boolean(busy)} onChange={event => { setSelected(event.target.value); invalidate(); }}>
              {catalog.cases.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select></label>
            {technical && <label className="field"><span>权利与授权状态</span><select disabled={Boolean(busy) || reportPending} value={rightsStatus} onChange={event => { setRightsStatus(event.target.value as typeof rightsStatus); invalidate(); }}>
              {Object.entries(RIGHTS).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </select></label>}
          </div>
          <label className="field law-facts"><span>本案事实</span><textarea aria-label="本案事实" disabled={Boolean(busy) || reportPending} value={form.facts} maxLength={30000} rows={6} onChange={event => changeForm({ ...form, facts: event.target.value })} /></label>
          {alert}
          <footer>
            {technicalError && <button type="button" className="button-secondary" onClick={() => setRetry(n => n + 1)}>重新读取技术记录</button>}
            {attachment && <Link href={`/cases/${attachment}`} className="button-secondary"><FolderOpen />查看案件材料</Link>}
            <button type="button" className="button-primary" disabled={working || Boolean(busy) || technicalError} onClick={() => void generate()}>{working ? <LoaderCircle className="animate-spin" /> : <Scale />}{reportPending ? "正在读取归档文书" : technicalPending ? "正在读取技术记录" : busy === "generate" ? "正在形成文书" : "生成文书"}</button>
          </footer>
        </div>
      </div>
      {document && <article ref={preview} className="law-output" aria-label="生成的法律文书">
        <aside>
          <h2>{document.title}</h2>
          <p>{document.matter_title}</p>
          <ol>{document.sections.map((section, index) => <li key={section.title}><button type="button" onClick={() => preview.current?.querySelectorAll(".paper section")[index]?.scrollIntoView({ behavior: "smooth", block: "start" })}>{section.title}<small>{section.items.length}</small></button></li>)}</ol>
          <div className="law-exports">{(["docx", "pdf", "md", "json"] as const).map(format => <button key={format} type="button" className={`btn ${format === "docx" ? "main" : ""}`} disabled={Boolean(busy)} onClick={() => void download(format)}><Download />{format.toUpperCase()}</button>)}</div>
          <details><summary>文书校验</summary><code>{document.sha256}</code></details>
        </aside>
        <div className="paper card">
          <header><h3>{document.title}</h3><p>{document.matter_title}</p></header>
          {document.sections.map(section => <section key={section.title}><h4>{section.title}</h4><ol>{section.items.map((item, at) => <li key={at}>{item}</li>)}</ol></section>)}
        </div>
      </article>}
      {current && <div className="law-reference"><h2>参考案例</h2><CaseStage key={current.id} item={current} catalog={catalog} /></div>}
    </>}
  </section>;
}

/** 案例阅读舞台：左边事实、争点、材料，右边便签是裁判要点。 */
function CaseStage({ item, catalog, action }: { item: AILegalCase; catalog: AILegalCatalog; action?: ReactNode }) {
  const laws = catalog.laws.filter(law => item.law_ids.includes(law.id));
  return <article className="law-stage card">
    <header>
      <div><h2>{item.title}</h2><p>{item.case_number}<span>{item.court}</span></p></div>
      <span className="chip">{item.source_kind}</span>{action}
    </header>
    <div className="law-read">
      <div>
        <section><h3>公开事实</h3>{item.facts.map(fact => <p key={fact}>{fact}</p>)}</section>
        <section><h3>争点</h3><ol>{item.issues.map((issue, index) => <li key={issue}><i>{index + 1}</i>{issue}</li>)}</ol></section>
        <div className="law-pair">
          <section><h3>待证事实与材料</h3><ul>{item.evidence.map(value => <li key={value}><Pip tone="none" />{value}</li>)}</ul></section>
          <section><h3>法律依据</h3><ul>{laws.map(law => <li key={law.id}><a href={law.source.url} target="_blank" rel="noreferrer">{law.title} · {law.articles}<ArrowUpRight /></a></li>)}</ul></section>
        </div>
      </div>
      <aside className="note"><h3>裁判要点</h3><p>{item.holding}</p><h3>怎么用</h3><p>{item.applicability}</p></aside>
    </div>
    <footer>
      {item.sources.map(source => <a key={source.id} className="btn quiet sm" href={source.url} target="_blank" rel="noreferrer">{sourceName(source.id)}<ArrowUpRight /></a>)}
      <details><summary>来源校验</summary>{item.sources.map(source => <code key={source.id}>{source.sha256} · {source.retrieved_at}</code>)}</details>
    </footer>
  </article>;
}
