"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, Download, ExternalLink, FileText, FolderPlus, LoaderCircle, Scale } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, apiErrorMessage, type CaseOverview, type CaseItem } from "@/lib/api";
import { downloadLegalDocument, type AILegalCatalog, type AILegalDocument } from "@/lib/ai-legal";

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
      }).catch(cause=>{if(!abort.signal.aborted)setError(cause.message);});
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
    }).catch(cause => { if (!abort.signal.aborted) setError(cause.message); })
      .finally(() => { if (!abort.signal.aborted) setReportPending(false); });
    const forensicId = params.get("forensic");
    const comparisonId = params.get("comparison");
    const tasks: Promise<unknown>[] = [];
    if (forensicId || comparisonId) setTechnical(null);
    setTechnicalPending(Boolean(forensicId || comparisonId)); setTechnicalError(false);
    if (forensicId) tasks.push(api<{ id: string; filename: string; state: string; summary: { title: string } }>(`/vision/forensics/runs/${forensicId}`, { signal: abort.signal }).then(value => {
      if (value.state !== "complete") throw new Error("该检测记录尚未完成");
      setTechnical(previous => ({ ...previous, forensic_run_id: value.id, label: previous ? `${previous.label}；${value.filename} · ${value.summary.title}` : `${value.filename} · ${value.summary.title}` }));
    }).catch(cause => { if (!abort.signal.aborted) { setError(cause.message); setTechnicalError(true); } }));
    if (comparisonId) tasks.push(api<{ id: string; source: { filename: string }; state: string }>(`/vision/comparisons/runs/${comparisonId}`, { signal: abort.signal }).then(value => {
      if (value.state !== "complete") throw new Error("该视频比对尚未完成");
      setTechnical(previous => ({ ...previous, comparison_run_id: value.id, label: previous ? `${previous.label}；${value.source.filename}` : `${value.source.filename} · 视频比对记录` }));
    }).catch(cause => { if (!abort.signal.aborted) { setError(cause.message); setTechnicalError(true); } }));
    void Promise.allSettled(tasks).then(() => { if (!abort.signal.aborted) setTechnicalPending(false); });
    api<AILegalCatalog>("/legal-workbench/catalog", { signal: abort.signal }).then(setCatalog).catch(cause => { if (!abort.signal.aborted) setError(cause.message); });
    return () => abort.abort();
  }, [variant, retry]);
  useEffect(() => {
    if (document && catalog) preview.current?.scrollIntoView({ block: "start" });
  }, [document, catalog]);
  const current = catalog?.cases.find(item => item.id === selected);
  function invalidate() { setDocument(null); setAttachment(null); }
  function changeForm(value: typeof form) { setForm(value); invalidate(); }
  async function openMatter() {
    if (!current || busy) return;
    setBusy("open"); setError("");
    try { const result = await api<{ case_id: number }>(`/legal-workbench/cases/${current.id}/open`, { method: "POST" }); router.push(`/cases/${result.case_id}`); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "工作区创建失败"); }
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
  return <section className="ai-law-library" aria-label={variant === "cases" ? "AI 案件实务" : "AI 案件文书"}>
    <header className="ai-law-heading"><h2>{variant === "cases" ? <BookOpen size={19} /> : <FileText size={19} />}{variant === "cases" ? "AI 案件实务" : "AI 案件文书"}<small>{catalog?.cases.length || "—"} 案例</small></h2><Link href="/ai-case-map" className="button-ghost">案例地图<ExternalLink size={14} /></Link></header>
    {error && <p role="alert" className="ai-law-error">{error}</p>}
    {!catalog ? error ? <button className="button-secondary" onClick={() => setRetry(n => n + 1)}>重新读取资料</button> : <div className="ai-law-loading"><LoaderCircle size={18} className="animate-spin" />读取法律资料</div> : <>
      {variant === "documents" && <div className="ai-law-document-form">
        {technical && <div className="ai-law-technical-record"><FileText size={16} /><span>{technical.label}</span><button className="button-ghost" disabled={Boolean(busy) || reportPending} onClick={() => { setTechnical(null); setRightsStatus("unknown"); invalidate(); }}>移除记录</button></div>}
        {technical && <label>权利与授权状态
          <select disabled={Boolean(busy) || reportPending} value={rightsStatus} onChange={event => {
            setRightsStatus(event.target.value as typeof rightsStatus);
            invalidate();
          }}>
            <option value="unknown">待核实</option><option value="owned">委托人主张享有权利</option>
            <option value="authorized">已取得许可</option><option value="none">尚未取得相关权利</option>
          </select>
        </label>}
        <label>参考案例<select aria-label="选择文书参考案例" value={selected} disabled={Boolean(busy)} onChange={event => { setSelected(event.target.value); invalidate(); }}>
          {catalog.cases.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        <div className="ai-law-template-grid">{catalog.templates.map(item => <button key={item.id} aria-pressed={template === item.id} disabled={Boolean(busy)} onClick={() => { setTemplate(item.id); invalidate(); }}><FileText size={17} /><strong>{item.title}</strong><span>{item.kind}</span></button>)}</div>
        <div className="ai-law-form-grid"><label>事项名称<input disabled={Boolean(busy)} value={form.matter_title} maxLength={255} onChange={event => changeForm({ ...form, matter_title: event.target.value })} /></label><label>归入案件<select disabled={Boolean(busy)} aria-label="文书归入案件" value={matterId} onChange={event => { setMatterId(event.target.value); invalidate(); }}><option value="">独立文书</option>{matters.map(item => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}</select></label><label>委托人<input disabled={Boolean(busy)} value={form.client} maxLength={150} onChange={event => changeForm({ ...form, client: event.target.value })} /></label><label>相对方<input disabled={Boolean(busy)} value={form.opponent} maxLength={150} onChange={event => changeForm({ ...form, opponent: event.target.value })} /></label></div>
        <label className="ai-law-facts-field">本案事实<textarea aria-label="本案事实" disabled={Boolean(busy) || reportPending} value={form.facts} maxLength={30000} rows={4} onChange={event => changeForm({ ...form, facts: event.target.value })} /></label>
        {technicalError && <button type="button" className="button-secondary" onClick={() => setRetry(n => n + 1)}>重新读取技术记录</button>}
        <div className="ai-law-generate"><button className="button-primary" disabled={Boolean(busy) || technicalPending || reportPending || technicalError} onClick={() => void generate()}>{busy === "generate" || technicalPending || reportPending ? <LoaderCircle size={16} className="animate-spin" /> : <Scale size={16} />}{reportPending ? "正在读取归档文书" : technicalPending ? "正在读取技术记录" : busy === "generate" ? "正在形成文书" : "生成文书"}</button>{attachment && <Link href={`/cases/${attachment}`} className="button-secondary">查看案件材料</Link>}</div>
      </div>}
      {variant === "cases" && <div className="ai-law-case-selector" role="group" aria-label="选择 AI 法律案例">{catalog.cases.map(item => <button key={item.id} aria-pressed={item.id === selected} onClick={() => setSelected(item.id)}><strong>{item.title}</strong><small>{item.topic}</small></button>)}</div>}
      {current && <div className="ai-law-case-detail">
        <header><div><span>{current.topic} · {current.source_kind}</span><h3>{current.title}</h3><p>{current.case_number} {current.court}</p></div>{variant === "cases" && <button className="button-secondary" disabled={Boolean(busy)} onClick={() => void openMatter()}>{busy === "open" ? <LoaderCircle size={15} className="animate-spin" /> : <FolderPlus size={15} />}建立案件</button>}</header>
        <div className="ai-law-detail-grid"><section><h4>公开事实与裁判要点</h4>{current.facts.map(fact => <p key={fact}>{fact}</p>)}<strong>{current.holding}</strong></section><section><h4>待证事实与材料</h4><ul>{current.evidence.map(item => <li key={item}>{item}</li>)}</ul></section><section><h4>争点</h4><ul>{current.issues.map(item => <li key={item}>{item}</li>)}</ul><p>{current.applicability}</p></section><section><h4>法律依据</h4>{catalog.laws.filter(item => current.law_ids.includes(item.id)).map(law => <p key={law.id}><a href={law.source.url} target="_blank" rel="noreferrer">{law.title} · {law.articles}</a></p>)}</section></div>
        <footer>{current.sources.map(source => <a key={source.id} href={source.url} target="_blank" rel="noreferrer"><ExternalLink size={13} />{source.id === "ip" ? "最高法典型案例" : source.id === "voice" ? "法院案例库资料" : "公开来源"}</a>)}<details><summary>来源校验</summary>{current.sources.map(source => <code key={source.id}>{source.sha256} · {source.retrieved_at}</code>)}</details></footer>
      </div>}
      {document && <article ref={preview} className="ai-law-document-preview" aria-label="生成的法律文书"><header><div><h3>{document.title}</h3><p>{document.matter_title}</p></div><div>{(["docx", "pdf", "md", "json"] as const).map(format => <button key={format} className="button-secondary" disabled={Boolean(busy)} onClick={() => void download(format)}><Download size={14} />{format.toUpperCase()}</button>)}</div></header>{document.sections.map(section => <section key={section.title}><h4>{section.title}</h4><ul>{section.items.map((item, index) => <li key={index}>{item}</li>)}</ul></section>)}<details><summary>文书校验</summary><code>{document.sha256}</code></details></article>}
    </>}
  </section>;
}
