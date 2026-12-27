"use client";

import { LoadEvidenceCards } from "@/components/EvidenceCards";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { preferredMatterId } from "@/lib/content-matters";

import Link from "next/link";
import { useEffect, useState, type CSSProperties, type DragEvent, type PointerEvent, type ReactNode } from "react";
import { ArrowUpRight, Check, Download, FolderPlus, LoaderCircle, RotateCcw, Scale, ScanSearch, Upload } from "lucide-react";
import { bandTone, EvidenceShelf, EvidenceSteps, ProcessingStatus, SampleCard, ShelfPager } from "@/components/EvidenceWorkspaceUI";
import { Pip, Title } from "@/components/ui/Display";
import { ErrorState } from "@/components/ui/ReasoningUI";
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
  pairs: Pair[]; ai_analysis?: { summary: { title: string; band?: string; high: number; low: number; uncertain: number } } };
type Run = { id: string; state: "running" | "complete" | "failed"; created_at: string; source: Asset; suspects: Asset[];
  comparisons: Comparison[]; progress: { stage?: string; label: string; completed: number; total: number; unit?: string }; error?: string; result_sha256?: string };
const percentage = (value: number) => `${(value * 100).toFixed(1)}%`;
const seconds = (value: number) => `${value.toFixed(2)}s`;
const PAGE = 4;

/** 上传口的插图：同一段画面在两条片子里各出现在哪里。 */
function StripArt({ cells }: { cells: number[] }) {
  return <span className="rights-art">{cells.map((cell, index) => <i key={index} data-hit={cell === 3 || cell === 4}>{cell}</i>)}</span>;
}

function VideoSlot({ name, title, hint, picked, art, disabled, multiple, onPick }: {
  name: string; title: string; hint: string; picked: string; art: ReactNode; disabled: boolean; multiple?: boolean; onPick: (files: File[]) => void;
}) {
  function origin(event: PointerEvent<HTMLElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    event.currentTarget.style.setProperty("--mx", `${event.clientX - box.left}px`);
    event.currentTarget.style.setProperty("--my", `${event.clientY - box.top}px`);
  }
  function drop(event: DragEvent<HTMLElement>) { event.preventDefault(); if (!disabled) onPick(Array.from(event.dataTransfer.files)); }
  return <label className="ev-drop rights-slot" data-picked={Boolean(picked)} data-disabled={disabled} onPointerEnter={origin} onPointerLeave={origin} onDragOver={(event) => event.preventDefault()} onDrop={drop}>
    <span className="ev-drop-art" aria-hidden="true">{art}</span>
    <span className="ev-drop-foot"><span><strong>{title}</strong><small>{picked || hint}</small></span><span className="ev-drop-cta">{picked ? <><RotateCcw />更换</> : <><Upload />选择文件</>}</span></span>
    <input className="sr-only" aria-label={name} type="file" accept="video/*,.webm,.mp4,.mov,.avi" multiple={multiple} disabled={disabled} onChange={event => { onPick(Array.from(event.target.files || [])); event.target.value = ""; }} />
  </label>;
}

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
  const [examplePage, setExamplePage] = useState(0);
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
  function pickSource(files: File[]) { reset(); setExampleId(null); setSource(files[0] || null); }
  function pickSuspects(files: File[]) { reset(); setExampleId(null); if (files.length > 4) { setError("待比对视频最多4份"); return; } setSuspects(files); }

  const complete = run?.state === "complete" ? run : null;
  const running = run?.state === "running" || busy === "upload";
  const paired = Boolean(source && suspects.length);
  const state = complete ? "result" : running ? "running" : source || suspects.length ? "ready" : "idle";
  const hit = Boolean(current?.matched_samples);
  const sourceLength = complete ? complete.source.duration || Math.max(.01, ...(current?.segments.map(item => item.source_end) || []), ...(current?.pairs.map(item => item.source_time) || [])) : 1;
  const suspectLength = complete && current ? complete.suspects[current.suspect_index].duration || Math.max(.01, ...current.segments.map(item => item.suspect_end), ...current.pairs.map(item => item.suspect_time)) : 1;
  const at = (value: number, length: number) => Math.min(100, Math.max(0, value / length * 100));
  const inSegment = (item: Comparison["segments"][number]) => Boolean(pair && pair.suspect_time >= item.suspect_start && pair.suspect_time <= item.suspect_end);
  function locateSegment(item: Comparison["segments"][number]) {
    const index = current?.pairs.findIndex(value => value.suspect_time >= item.suspect_start && value.suspect_time <= item.suspect_end) ?? -1;
    if (index >= 0) locate(index); else setSeek({ source: item.source_start, target: item.suspect_start, pair: -1 });
  }

  const examples = <EvidenceShelf label="视频比对案例" title="素材案例" count={COMPARISON_EXAMPLES.length}
    pager={<ShelfPager name="素材案例" page={examplePage} pages={Math.ceil(COMPARISON_EXAMPLES.length / PAGE)} onPage={setExamplePage} />}
    foot={<details className="ev-more rights-sources"><summary>素材来源与改动记录</summary>
      <ul>{COMPARISON_SOURCES.map(item => <li key={item.id}><strong>{item.title}</strong><span>{item.credit} · <a href={item.license_url} target="_blank" rel="noreferrer">{item.license}</a></span><a href={item.url} target="_blank" rel="noreferrer">原始影片</a></li>)}</ul>
      <a className="btn quiet sm" href="/video-comparison-examples/来源与改动记录.md" download><Download />下载来源与改动记录</a>
    </details>}>
    {COMPARISON_EXAMPLES.slice(examplePage * PAGE, examplePage * PAGE + PAGE).map(item => <SampleCard key={item.id} label={`比对案例：${item.title}`} title={item.title}
      note={`${item.category} · ${comparisonAsset(item.source_id).duration.toFixed(0)} 秒原片 · ${item.target_ids.length} 份对照`} selected={exampleId === item.id} disabled={working} onOpen={() => void useExample(item)}
      art={<span className="rights-halves">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={comparisonAsset(item.source_id).poster} alt="" loading="lazy" />
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={comparisonAsset(item.target_ids[0]).poster} alt="" loading="lazy" />
      </span>}
      icon={busy === "load" && exampleId === item.id ? <LoaderCircle className="animate-spin" /> : exampleId === item.id && complete ? <Check /> : <ScanSearch />} />)}
  </EvidenceShelf>;

  return <div className="ev video-rights-workbench" data-state={state}>
    <header className="page-heading"><Title>视频二创比对</Title><div className="acts"><EvidenceSteps state={complete ? "result" : running ? "running" : "source"} hasSource={paired} /><Link href="/cases" className="button-secondary">案件管理</Link></div></header>
    {error && <ErrorState message={error} />}
    {run?.state === "failed" && <ErrorState message={run.error || "比对未完成"} />}

    <div className={`ev-board ${complete ? "rights-results" : ""}`}>
      {complete && current ? <aside key="verdict" className="ev-side" data-tone={hit ? "miss" : "ok"} aria-label="比对结果">
        <h2 role="status">{hit ? "发现对应画面" : "未发现对应画面"}</h2>
        <p className="ev-score"><b>{(current.suspect_coverage_estimate * 100).toFixed(1)}<small>%</small></b><span>对照视频中的相似时段（估计）</span></p>
        <div className="ev-facts">
          <div><span>对应时长</span><strong>{current.matched_seconds_estimate.toFixed(1)}<small> 秒</small></strong></div>
          <div><span>匹配画面</span><strong>{current.matched_samples}<small> / {current.compared_samples}</small></strong></div>
          <div><span>平均相似</span><strong>{current.mean_similarity === null ? "—" : percentage(current.mean_similarity)}</strong></div>
        </div>
        {complete.comparisons.length > 1 && <div className="rights-files" role="group" aria-label="对照文件">{complete.comparisons.map((item, index) => <button type="button" key={index} aria-pressed={selected === index} onClick={() => selectComparison(index)}>
          <Pip tone={item.matched_samples ? "miss" : "ok"} /><span>{complete.suspects[item.suspect_index].filename}</span><b>{(item.suspect_coverage_estimate * 100).toFixed(0)}%</b>
        </button>)}</div>}
        <div className="ev-side-acts push"><button type="button" className="btn flex-1" disabled={working} onClick={() => void download("zip")}><Download />原件与证据包</button><button type="button" className="btn" disabled={working} onClick={() => void download("json")}><Download />JSON</button></div>
      </aside> : running ? <ProcessingStatus key="run" active kind="compare" label="正在保存原件" progress={run ? { ...run.progress, stage: run.progress.stage || "inference" } : null} />
      : state === "ready" ? <aside key="setup" className="ev-side" aria-label="比对设置">
        <h2>{paired ? "可以开始比对" : source ? "还差待比对视频" : "还差原始视频"}</h2>
        <ol className="rights-ready"><li><Pip tone={source ? "ok" : "none"} />原片<b>{source ? 1 : 0}</b></li><li><Pip tone={suspects.length ? "ok" : "none"} />对照<b>{suspects.length}</b></li></ol>
        <div className="push rights-options">
          <label><span>采样密度</span><select className="pick" aria-label="视频比对采样密度" value={samples} disabled={working} onChange={event => { reset(); setSamples(Number(event.target.value)); }}><option value={96}>96 帧</option><option value={240}>240 帧</option></select></label>
          <label><span>同时检测 AI 合成线索</span><input type="checkbox" checked={includeAI} disabled={working} onChange={event => { reset(); setIncludeAI(event.target.checked); }} /></label>
        </div>
        <button type="button" className="button-primary" disabled={working || !paired} onClick={() => void compare()}>{working ? <LoaderCircle className="animate-spin" /> : <ScanSearch />}{working ? "正在处理" : "开始比对"}</button>
      </aside> : null}

      <section key="intake" className="rights-intake" data-paired={paired} aria-label="比对材料">
        {paired && <VideoComparisonPreview source={source} targets={suspects} selected={selected} onSelected={selectComparison} seek={seek} disabled={working}
          badge={complete && pair ? <span className="rights-badge"><b>{percentage(pair.similarity)}</b>相似</span> : undefined} />}
        {complete && current && current.pairs.length > 0 && <div className="rights-film" role="group" aria-label="查看对应画面">{current.pairs.map((item, index) => <button type="button" key={index} aria-pressed={pairIndex === index} onClick={() => locate(index)}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={item.source_thumbnail} alt="" /><img src={item.suspect_thumbnail} alt="" /><small>{seconds(item.suspect_time)}</small>
        </button>)}</div>}
        <div className="rights-slots">
          <VideoSlot name="原始视频" title="原始视频" hint="主张权利的原片" picked={source?.name || ""} disabled={working} art={<StripArt cells={[1, 2, 3, 4, 5, 6]} />} onPick={pickSource} />
          <VideoSlot name="待比对视频" title="待比对视频" hint="疑似二创，最多 4 份" picked={suspects.length > 1 ? `${suspects.length} 份 · ${suspects.map(file => file.name).join("、")}` : suspects[0]?.name || ""} disabled={working} multiple art={<StripArt cells={[7, 4, 3, 8, 3, 9]} />} onPick={pickSuspects} />
        </div>
        {!paired && <div className="rights-try"><span>没有材料？</span><button type="button" className="btn quiet sm" disabled={working} onClick={() => void example()}>截取 · 镜像 · 转码</button><button type="button" className="btn quiet sm" disabled={working} onClick={() => void example(true)}>无关画面对照</button>{busy === "load" && <LoaderCircle className="animate-spin" />}</div>}
      </section>
      {state === "idle" && examples}
    </div>

    {complete && current && <>
      <section className="ev-stage rights-map" aria-label="时间对应">
        <header className="ev-head"><div><h2>哪一段用在了哪里</h2></div><span className="text-ink-3">{current.segments.length ? `${current.segments.length} 个对应片段` : "未发现对应片段"}</span></header>
        <div className="rights-lanes" style={{ "--n": Math.max(1, current.segments.length) } as CSSProperties}>
          <div className="rights-lane"><span>原片</span><div>{current.segments.map((item, index) => <i key={index} data-on={inSegment(item)} style={{ left: `${at(item.source_start, sourceLength)}%`, width: `${at(item.source_end - item.source_start, sourceLength)}%` }} />)}{pair && <em style={{ left: `${at(pair.source_time, sourceLength)}%` }} />}</div><b>{seconds(sourceLength)}</b></div>
          <div className="rights-links"><span /><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {current.segments.map((item, index) => <polygon key={index} data-on={inSegment(item)} points={`${at(item.source_start, sourceLength)},0 ${at(item.source_end, sourceLength)},0 ${at(item.suspect_end, suspectLength)},100 ${at(item.suspect_start, suspectLength)},100`} />)}
            {pair && <line x1={at(pair.source_time, sourceLength)} y1="0" x2={at(pair.suspect_time, suspectLength)} y2="100" vectorEffect="non-scaling-stroke" />}
          </svg><span /></div>
          <div className="rights-lane"><span>对照</span><div>{current.segments.map((item, index) => <i key={index} data-on={inSegment(item)} style={{ left: `${at(item.suspect_start, suspectLength)}%`, width: `${at(item.suspect_end - item.suspect_start, suspectLength)}%` }} />)}{pair && <em style={{ left: `${at(pair.suspect_time, suspectLength)}%` }} />}</div><b>{seconds(suspectLength)}</b></div>
        </div>
        {current.segments.length > 0 && <div className="rights-segments">{current.segments.map((item, index) => <button type="button" key={index} aria-pressed={inSegment(item)} onClick={() => locateSegment(item)}>
          <b>{index + 1}</b><span><strong>{seconds(item.source_start)}–{seconds(item.source_end)}</strong><small>用在 {seconds(item.suspect_start)}–{seconds(item.suspect_end)}</small></span><small>{item.transforms.join(" · ")}<br />{item.samples} 个画面</small>
        </button>)}</div>}
      </section>

      {(pair || current.ai_analysis) && <div className="rights-proof" data-ai={Boolean(current.ai_analysis)}>
        {pair && <section className="ev-stage" aria-label="对应帧图像"><header className="ev-head"><div><h2>对应帧图像</h2></div><span className="chip miss">{pair.transform}</span></header>
          <div className="rights-stills">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <figure><img src={pair.source_thumbnail} alt="原始视频对应画面" /><figcaption>原片<b>{seconds(pair.source_time)}</b></figcaption></figure>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <figure><img src={pair.suspect_thumbnail} alt="待比对视频对应画面" /><figcaption>对照<b>{seconds(pair.suspect_time)}</b></figcaption></figure>
          </div></section>}
        {current.ai_analysis && <section className="ev-side" data-tone={bandTone(current.ai_analysis.summary.band)} aria-label="AI 合成线索"><h2>{current.ai_analysis.summary.title}</h2>
          <div className="ev-mix push" aria-hidden="true">{([["miss", current.ai_analysis.summary.high], ["near", current.ai_analysis.summary.uncertain], ["ok", current.ai_analysis.summary.low]] as const).map(([tone, count]) => count > 0 && <i key={tone} data-tone={tone} style={{ "--g": count } as CSSProperties} />)}</div>
          <div className="ev-keys"><span>高分 <b>{current.ai_analysis.summary.high}</b></span><span>需复核 <b>{current.ai_analysis.summary.uncertain}</b></span><span>低分 <b>{current.ai_analysis.summary.low}</b></span></div></section>}
      </div>}

      <section className="ev-records" aria-label="证据解释"><LoadEvidenceCards key={complete.id} path={`/vision/comparisons/runs/${complete.id}/explanation`} /></section>

      <section className="ev-stage rights-legal"><header className="ev-head"><div><h2>法律研判与取证</h2></div><Link className="btn quiet sm" href={`/legal-docs?reference=cn-shanghai-ai-face-copyright&comparison=${complete.id}${matterId ? `&matter=${matterId}` : ""}`}>换脸短视频参考判例<ArrowUpRight /></Link></header>
        <div className="rights-legal-grid" data-report={Boolean(report)}>
          <div className="rights-form">
            <label className="field"><span>权利与授权状态</span><select disabled={working} aria-label="权利与授权状态" value={rights} onChange={event => { setRights(event.target.value); setReport(null); }}><option value="unknown">待核对</option><option value="owned">主张拥有作品权利</option><option value="authorized">已取得许可</option><option value="none">尚未取得相关权利</option></select></label>
            <label className="field"><span>归入案件</span><select disabled={working} aria-label="比对归入案件" value={matterId} onChange={event => { setMatterId(event.target.value); setArchived(null); setReport(null); }}><option value="">独立研判</option>{matters.map(item => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}</select></label>
            <label className="field wide"><span>权属、授权与传播事实</span><textarea disabled={working} aria-label="权属授权与传播事实" rows={4} maxLength={30000} value={facts} onChange={event => { setFacts(event.target.value); setReport(null); }} /></label>
            <div className="ev-side-acts wide"><button type="button" className="button-primary" disabled={working} onClick={() => void generate()}>{busy === "report" ? <LoaderCircle className="animate-spin" /> : <Scale />}形成研判文书</button><button type="button" className="button-secondary" disabled={working || !matterId} onClick={() => void archive()}>{busy === "archive" ? <LoaderCircle className="animate-spin" /> : <FolderPlus />}归档比对证据</button>{archived && <Link href={`/cases/${archived}`} className="btn quiet"><Pip tone="ok" />查看案件证据</Link>}</div>
            <details className="ev-more wide"><summary>原件与比对记录</summary><dl className="ev-dl"><div><dt>原件 SHA-256</dt><dd><code>{complete.source.sha256}</code></dd></div>{complete.suspects.map(item => <div key={item.sha256}><dt>{item.filename}</dt><dd><code>{item.sha256}</code></dd></div>)}<div><dt>结果 SHA-256</dt><dd><code>{complete.result_sha256}</code></dd></div></dl></details>
          </div>
          {report && <article className="rights-report" aria-label="视频二创法律研判文书"><header><h3>{report.title}</h3><div className="ev-tools">{(["pdf", "docx"] as const).map(format => <button type="button" key={format} className="button-secondary" disabled={working} onClick={() => void exportReport(format)}><Download />{format.toUpperCase()}</button>)}</div></header>{report.sections.map(section => <section key={section.title}><h4>{section.title}</h4><ul>{section.items.map((item, index) => <li key={index}>{item}</li>)}</ul></section>)}</article>}
        </div>
      </section>
    </>}
    {state !== "idle" && examples}
    {history.length > 0 && <section className="ev-records" aria-label="最近比对"><header><h2>最近比对<small>{Math.min(8, history.length)}</small></h2></header><div className="ev-record-list">{history.slice(0, 8).map(item => <button type="button" key={item.id} className="ev-record" disabled={working} onClick={() => void restoreHistory(item.id)}>
      <Pip tone={item.state === "complete" ? item.comparisons?.some(value => value.matched_samples) ? "miss" : "ok" : item.state === "failed" ? "none" : "draft"} /><strong>{item.source.filename}</strong><em>{item.suspects.length} 份对照 · {item.state === "complete" ? "已完成" : item.state === "failed" ? "未完成" : "处理中"}</em><small>{new Date(item.created_at).toLocaleString("zh-CN")}</small>
    </button>)}</div></section>}
  </div>;
}
