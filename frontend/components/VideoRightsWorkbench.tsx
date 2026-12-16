"use client";

import { LoadEvidenceCards } from "@/components/EvidenceCards";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { preferredMatterId } from "@/lib/content-matters";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Download, FileVideo, FolderPlus, LoaderCircle, Scale, ScanSearch } from "lucide-react";
import { API_BASE, api, apiAccessHeaders, type CaseOverview } from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
import { downloadLegalDocument, type AILegalDocument } from "@/lib/ai-legal";
import { loadVideoProjectFiles } from "@/lib/video-samples";
import { COMPARISON_EXAMPLES, COMPARISON_SOURCES, comparisonAsset, loadComparisonExample, verifiedVideoFile, type ComparisonExample } from "@/lib/video-comparison-examples";
import { VideoComparisonPreview, type ComparisonSeek } from "@/components/VideoComparisonPreview";

type Asset = { filename: string; sha256: string; bytes: number; duration?: number };
type Pair = { source_time: number; suspect_time: number; similarity: number; transform: string; source_thumbnail: string; suspect_thumbnail: string };
type Comparison = { suspect_index: number; band: string; matched_samples: number; compared_samples: number; suspect_coverage_estimate: number;
  matched_seconds_estimate: number; mean_similarity: number | null; segments: { source_start: number; source_end: number; suspect_start: number; suspect_end: number; samples: number; transforms: string[] }[];
  pairs: Pair[]; ai_analysis?: { summary: { title: string; high: number; low: number; uncertain: number } } };
type Run = { id: string; state: "running" | "complete" | "failed"; created_at: string; source: Asset; suspects: Asset[];
  comparisons: Comparison[]; progress: { label: string; completed: number; total: number; unit?: string }; error?: string; result_sha256?: string };
const percentage = (value: number) => `${(value * 100).toFixed(1)}%`;
const seconds = (value: number) => `${value.toFixed(2)}s`;

export function VideoRightsWorkbench() {
  const [source, setSource] = useState<File | null>(null);
  const [suspects, setSuspects] = useState<File[]>([]);
  const [samples, setSamples] = useState(96);
  const [includeAI, setIncludeAI] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [history, setHistory] = useState<Run[]>([]);
  const [matters, setMatters] = useState<CaseOverview[]>([]);
  const [selected, setSelected] = useState(0);
  const [pairIndex, setPairIndex] = useState(0);
  const [matterId, setMatterId] = useState("");
  const [rights, setRights] = useState("unknown");
  const [facts, setFacts] = useState("");
  const [report, setReport] = useState<AILegalDocument | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [archived, setArchived] = useState<number | null>(null);
  const [exampleId, setExampleId] = useState<string | null>(null);
  const [seek, setSeek] = useState<ComparisonSeek | null>(null);
  const working = Boolean(busy) || run?.state === "running";
  const current = run?.comparisons[selected];
  const pair = current?.pairs[pairIndex];
  async function refreshHistory() { setHistory(await api<Run[]>("/vision/comparisons/runs")); }
  useEffect(() => {
    const abort = new AbortController();
    api<Run[]>("/vision/comparisons/runs", { signal: abort.signal }).then(setHistory).catch(() => {});
    loadCaseOverviews(abort.signal).then(rows=>{const target=preferredMatterId(rows);setMatters(rows);if(target)setMatterId(String(target));}).catch(e=>{if(!abort.signal.aborted)setError(e.message);});
    return () => abort.abort();
  }, []);
  useEffect(() => {
    if (!run || run.state !== "running") return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const value = await api<Run>(`/vision/comparisons/runs/${run!.id}`, { signal: abort.signal });
        if (abort.signal.aborted) return;
        setRun(value);
        if (value.state !== "running") { await refreshHistory(); return; }
        timer = setTimeout(() => void poll(), 750);
      } catch (cause) { if (!abort.signal.aborted) { setError(cause instanceof Error ? cause.message : "进度读取失败"); timer = setTimeout(() => void poll(), 2000); } }
    }
    void poll();
    return () => { abort.abort(); clearTimeout(timer); };
  }, [run?.id, run?.state]);
  function reset() { setRun(null); setReport(null); setArchived(null); setSelected(0); setPairIndex(0); setSeek(null); setError(""); }
  function locate(index: number, comparisonIndex = selected) {
    setPairIndex(index);
    const value = run?.comparisons[comparisonIndex]?.pairs[index];
    setSeek(value ? { source: value.source_time, target: value.suspect_time, pair: index } : null);
  }
  function selectComparison(index: number) { setSelected(index); locate(0, index); }
  useEffect(() => {
    if (run?.state === "complete") {
      const value = run.comparisons[0]?.pairs[0];
      setSelected(0); setPairIndex(0); setSeek(value ? { source: value.source_time, target: value.suspect_time, pair: 0 } : null);
      window.requestAnimationFrame(() => document.querySelector(".rights-results")?.scrollIntoView({ behavior: "smooth", block: "start" }));
    }
  }, [run?.id, run?.state]);
  async function submitComparison(inputSource: File, targets: File[]) {
    reset(); setBusy("upload");
    try {
      const form = new FormData(); form.append("source", inputSource); targets.forEach(file => form.append("suspects", file));
      form.append("samples", String(samples)); form.append("include_ai", String(includeAI));
      setRun(await api<Run>("/vision/comparisons/runs", { method: "POST", body: form }));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "比对启动失败"); }
    finally { setBusy(""); }
  }
  async function compare() { if (source && suspects.length && !working) await submitComparison(source, suspects); }
  async function useExample(example: ComparisonExample) {
    if (working) return;
    reset(); setBusy("load"); setExampleId(example.id);
    try {
      const files = await loadComparisonExample(example);
      setSource(files.source); setSuspects(files.targets);
      window.requestAnimationFrame(() => document.querySelector(".rights-intake")?.scrollIntoView({ behavior: "smooth", block: "start" }));
      await submitComparison(files.source, files.targets);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "案例读取失败"); setBusy(""); }
  }
  async function restoreHistory(id: string) {
    if (working) return;
    setBusy("history"); setError("");
    try {
      const value = await api<Run>(`/vision/comparisons/runs/${id}`);
      const files = await Promise.all([value.source, ...value.suspects].map((asset, index) => verifiedVideoFile(`${API_BASE}/vision/comparisons/runs/${id}/original?index=${index - 1}`, asset.filename, asset.sha256, apiAccessHeaders())));
      reset(); setExampleId(null); setSource(files[0]); setSuspects(files.slice(1)); setRun(value);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "记录读取失败"); }
    finally { setBusy(""); }
  }
  async function example(unrelated = false) {
    if (working) return;
    reset(); setExampleId(null); setBusy("load");
    try {
      const files = await loadVideoProjectFiles("rights-transform");
      if (unrelated) {
        const response = await fetch("/aigc-showcase/originals/cog-07.mp4");
        if (!response.ok) throw new Error("对照文件读取失败");
        files.suspects = [new File([await response.blob()], "无关画面对照.mp4", { type: "video/mp4" })];
      }
      setSource(files.sources[0]); setSuspects(files.suspects);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "材料读取失败"); }
    finally { setBusy(""); }
  }
  async function download(format: "json" | "zip") {
    if (!run || working) return;
    setBusy("download"); setError("");
    try {
      const response = await fetch(`${API_BASE}/vision/comparisons/runs/${run.id}/download?format=${format}`, { headers: apiAccessHeaders() });
      if (!response.ok) throw new Error("比对记录导出失败");
      downloadBlob(await response.blob(), `LexFlow-Comparison-${run.id}.${format}`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "导出失败"); }
    finally { setBusy(""); }
  }
  async function archive() {
    if (!run || !matterId || working) return;
    setBusy("archive"); setError("");
    try { const value = await api<{ case_id: number }>(`/vision/comparisons/runs/${run.id}/archive`, { method: "POST", body: JSON.stringify({ case_id: Number(matterId) }) }); setArchived(value.case_id); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "归档失败"); }
    finally { setBusy(""); }
  }
  async function generate() {
    if (!run || working) return;
    setBusy("report"); setError(""); setReport(null);
    try {
      const value = await api<{ report: AILegalDocument }>("/legal-workbench/documents", { method: "POST", body: JSON.stringify({
        reference_case_id: "cn-shanghai-ai-face-copyright", template_id: "risk-analysis", comparison_run_id: run.id,
        matter_title: `视频二创研判 · ${run.source.filename}`, matter_case_id: matterId ? Number(matterId) : null, facts, rights_status: rights,
      }) }); setReport(value.report);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "文书形成失败"); }
    finally { setBusy(""); }
  }
  async function exportReport(format: "pdf" | "docx") {
    if (!report || working) return;
    setBusy("export"); setError("");
    try { await downloadLegalDocument(report.id, format); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "文书导出失败"); }
    finally { setBusy(""); }
  }
  return <div className="video-rights-workbench">
    <header className="rights-heading"><div><h1>视频二创比对</h1></div><Link href="/cases" className="button-secondary">案件管理</Link></header>
    <section className="rights-examples" aria-label="视频比对案例"><header><h2><FileVideo size={18} />素材案例 <small>{COMPARISON_EXAMPLES.length} 组</small></h2></header><div className="rights-example-grid">{COMPARISON_EXAMPLES.map((item, index) => <button key={item.id} className="rights-example-card" aria-label={`比对案例：${item.title}`} aria-pressed={exampleId === item.id} disabled={working} onClick={() => void useExample(item)}><div className="rights-example-poster"><img src={comparisonAsset(item.target_ids[0]).poster} alt={item.title} loading="lazy" /><span>{String(index + 1).padStart(2, "0")}</span><small>{item.category}</small></div><div className="rights-example-body"><strong>{item.title}</strong><div className="rights-example-tags">{item.tags.map(tag => <span key={tag}>{tag}</span>)}</div><footer><span>{comparisonAsset(item.source_id).duration.toFixed(0)}s 原片 · {item.target_ids.length} 份对照</span><b>{busy === "load" && exampleId === item.id ? "读取中" : "比对"}<ArrowUpRight size={14} /></b></footer></div></button>)}</div><details className="rights-example-sources"><summary>素材来源与改动记录</summary><div>{COMPARISON_SOURCES.map(item => <p key={item.id}><strong>{item.title}</strong><span>{item.credit} · <a href={item.license_url} target="_blank" rel="noreferrer">{item.license}</a></span><a href={item.url} target="_blank" rel="noreferrer">原始影片</a></p>)}</div><a href="/video-comparison-examples/来源与改动记录.md" download>下载来源与改动记录</a></details></section>
    <section className="rights-intake"><header><h2><FileVideo size={18} />比对材料</h2><div><button className="button-ghost" disabled={working} onClick={() => void example()}>截取 · 镜像 · 转码</button><button className="button-ghost" disabled={working} onClick={() => void example(true)}>无关画面对照</button></div></header>
      <div className="rights-upload-grid"><label><span>原始视频</span><FileVideo size={25} /><strong>{source?.name || "选择原始视频"}</strong><input aria-label="原始视频" type="file" accept="video/*,.webm,.mp4,.mov,.avi" disabled={working} onChange={event => { reset(); setExampleId(null); setSource(event.target.files?.[0] || null); }} /></label><label><span>待比对视频 · 最多4份</span><ScanSearch size={25} /><strong>{suspects.length ? `${suspects.length} 份 · ${suspects.map(file => file.name).join("、")}` : "选择待比对视频"}</strong><input aria-label="待比对视频" type="file" accept="video/*,.webm,.mp4,.mov,.avi" multiple disabled={working} onChange={event => { reset(); setExampleId(null); const files = Array.from(event.target.files || []); if (files.length > 4) { setError("待比对视频最多4份"); return; } setSuspects(files); }} /></label></div>
      <div className="rights-options"><label>采样密度<select aria-label="视频比对采样密度" value={samples} disabled={working} onChange={event => { reset(); setSamples(Number(event.target.value)); }}><option value={96}>96 帧</option><option value={240}>240 帧</option></select></label><label className="rights-checkbox"><input type="checkbox" checked={includeAI} disabled={working} onChange={event => { reset(); setIncludeAI(event.target.checked); }} />同时检测 AI 合成线索</label><button className="button-primary" disabled={working || !source || !suspects.length} onClick={() => void compare()}>{working ? <LoaderCircle size={17} className="animate-spin" /> : <ScanSearch size={17} />}{working ? "正在处理" : "开始比对"}</button></div>
      {run?.state !== "complete" && <VideoComparisonPreview source={source} targets={suspects} selected={selected} onSelected={selectComparison} seek={seek} disabled={working} />}
    </section>
    {error && <p role="alert" className="ai-law-error">{error}</p>}
    {run?.state === "running" && <section className="rights-progress" role="status"><LoaderCircle size={23} className="animate-spin" /><div><strong>{run.progress.label}</strong><span>{run.progress.total ? `${run.progress.completed} / ${run.progress.total} ${run.progress.unit || ""}` : "正在处理原件"}</span><div className="rights-progress-track"><i style={{ width: run.progress.total ? `${run.progress.completed / run.progress.total * 100}%` : "30%" }} className={run.progress.total ? "" : "rights-progress-indeterminate"} /></div></div></section>}
    {run?.state === "failed" && <p role="alert" className="ai-law-error">{run.error}</p>}
    {run?.state === "complete" && <>
      <section className="rights-results"><header><h2>比对结果</h2><div><button className="button-secondary" disabled={working} onClick={() => void download("json")}><Download size={15} />JSON</button><button className="button-secondary" disabled={working} onClick={() => void download("zip")}><Download size={15} />原件与证据包</button></div></header>
        <div className="rights-result-tabs">{run.comparisons.map((item, index) => <button key={index} aria-pressed={selected === index} onClick={() => selectComparison(index)}><span>{run.suspects[item.suspect_index].filename}</span><strong>{item.matched_samples ? "发现对应画面" : "未发现对应画面"}</strong></button>)}</div>
        {current && <><div className="rights-metrics"><div><strong>{percentage(current.suspect_coverage_estimate)}</strong><span>视觉相似时段覆盖估计</span></div><div><strong>{seconds(current.matched_seconds_estimate)}</strong><span>对应时长估计</span></div><div><strong>{current.matched_samples} / {current.compared_samples}</strong><span>匹配 / 比对画面</span></div><div><strong>{current.mean_similarity === null ? "—" : percentage(current.mean_similarity)}</strong><span>匹配画面平均相似指标</span></div></div>
          <VideoComparisonPreview source={source} targets={suspects} selected={selected} onSelected={selectComparison} seek={seek} disabled={working} />
          {current.pairs.length > 0 && <div className="rights-pair-navigation" aria-label="查看对应画面">{current.pairs.map((item, index) => <button key={index} aria-pressed={pairIndex === index} onClick={() => locate(index)}>{seconds(item.suspect_time)}</button>)}</div>}
          {pair && <details className="rights-matched-stills"><summary>对应帧图像 <strong>原片 {seconds(pair.source_time)} ↔ 对照 {seconds(pair.suspect_time)}</strong><span>{pair.transform}</span></summary><div className="rights-pair"><figure><img src={pair.source_thumbnail} alt="原始视频对应画面" /><figcaption>原件 {seconds(pair.source_time)}</figcaption></figure><figure><img src={pair.suspect_thumbnail} alt="待比对视频对应画面" /><figcaption>待比对 {seconds(pair.suspect_time)}</figcaption></figure></div></details>}
          <div className="rights-segments">{current.segments.map((item, index) => <div key={index}><span>片段 {index + 1}</span><strong>{seconds(item.source_start)}—{seconds(item.source_end)} ↔ {seconds(item.suspect_start)}—{seconds(item.suspect_end)}</strong><small>{item.transforms.join(" · ")} · {item.samples} 个画面</small></div>)}</div>
          {current.ai_analysis && <div className="rights-ai-summary"><strong>{current.ai_analysis.summary.title}</strong><span>高分 {current.ai_analysis.summary.high} · 低分 {current.ai_analysis.summary.low} · 需复核 {current.ai_analysis.summary.uncertain}</span></div>}
        </>}
        <LoadEvidenceCards key={run.id} path={`/vision/comparisons/runs/${run.id}/explanation`} />
        <details className="rights-integrity"><summary>原件与比对记录</summary><p>原件 SHA-256：{run.source.sha256}</p>{run.suspects.map(item => <p key={item.sha256}>{item.filename}：{item.sha256}</p>)}<p>结果 SHA-256：{run.result_sha256}</p></details>
      </section>
      <section className="rights-legal"><header><h2><Scale size={18} />法律研判与取证</h2><Link href={`/legal-docs?reference=cn-shanghai-ai-face-copyright&comparison=${run.id}${matterId ? `&matter=${matterId}` : ""}`}>换脸短视频参考判例</Link></header><div className="ai-law-form-grid"><label>权利与授权状态<select disabled={working} aria-label="权利与授权状态" value={rights} onChange={event => { setRights(event.target.value); setReport(null); }}><option value="unknown">待核对</option><option value="owned">主张拥有作品权利</option><option value="authorized">已取得许可</option><option value="none">尚未取得相关权利</option></select></label><label>归入案件<select disabled={working} aria-label="比对归入案件" value={matterId} onChange={event => { setMatterId(event.target.value); setArchived(null); setReport(null); }}><option value="">独立研判</option>{matters.map(item => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}</select></label></div><label>权属、授权与传播事实<textarea disabled={working} aria-label="权属授权与传播事实" rows={4} maxLength={30000} value={facts} onChange={event => { setFacts(event.target.value); setReport(null); }} /></label><div className="rights-legal-actions"><button className="button-primary" disabled={working} onClick={() => void generate()}>{busy === "report" ? <LoaderCircle size={16} className="animate-spin" /> : <Scale size={16} />}形成研判文书</button><button className="button-secondary" disabled={working || !matterId} onClick={() => void archive()}><FolderPlus size={16} />归档比对证据</button>{archived && <Link href={`/cases/${archived}`} className="button-ghost">查看案件证据</Link>}</div>
        {report && <article className="ai-law-document-preview" aria-label="视频二创法律研判文书"><header><h3>{report.title}</h3><div>{(["pdf", "docx"] as const).map(format => <button key={format} className="button-secondary" disabled={working} onClick={() => void exportReport(format)}><Download size={14} />{format.toUpperCase()}</button>)}</div></header>{report.sections.map(section => <section key={section.title}><h4>{section.title}</h4><ul>{section.items.map((item, index) => <li key={index}>{item}</li>)}</ul></section>)}</article>}
      </section>
    </>}
    {history.length > 0 && <section className="rights-history"><h2>最近比对</h2><div>{history.slice(0, 8).map(item => <button key={item.id} disabled={working} onClick={() => void restoreHistory(item.id)}><strong>{item.source.filename}</strong><span>{item.suspects.length} 份 · {item.state === "complete" ? "已完成" : item.state === "failed" ? "未完成" : "处理中"}</span><time>{new Date(item.created_at).toLocaleString("zh-CN")}</time></button>)}</div></section>}
  </div>;
}
