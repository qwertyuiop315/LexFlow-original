"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, ArrowUpRight, Download, Fingerprint, Image as ImageIcon, LoaderCircle, Plus, ScanSearch, ShieldCheck, Square, Upload, Video, X } from "lucide-react";
import { CATALOG, CATALOG_BY_ID, DEMO_CURATED_IDS } from "@/lib/aigc-catalog";
import { API_BASE, apiAccessHeaders } from "@/lib/api";
import { downloadBlob, timestamp, visionRequest } from "@/lib/local-vision";
import { exportableResult, preferredPreview, runAnalysis, uploadSource, validateUpload, type Engine, type Frame, type Model, type Result, type Source } from "@/lib/aigc-analysis";
import { AIGCSampleLibrary } from "@/components/AIGCSampleLibrary";
import { AIGCBatchReview, type BatchItem } from "@/components/AIGCBatchReview";
import { AIGCConclusion } from "@/components/AIGCConclusion";
import { AIGCDemoShelf } from "@/components/AIGCDemoShelf";
import { EvidencePageHeader, EvidenceSteps, EvidenceTabBar, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import type { DetectionProgress } from "@/lib/forensics";

const INITIAL = CATALOG_BY_ID.get(DEMO_CURATED_IDS[0]) || CATALOG[0];
export function AIGCAnalysisStudio() {
  const [source, setSource] = useState<Source>(INITIAL);
  const [engine, setEngine] = useState<Engine>("verify");
  const [models, setModels] = useState<Model[]>([]);
  const [framesCount, setFramesCount] = useState(6);
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [jobProgress, setJobProgress] = useState<DetectionProgress | null>(null);
  const [tab, setTab] = useState<"analysis" | "batch" | "review" | "library">("analysis");
  const [libraryVisited, setLibraryVisited] = useState(false);
  const [batch, setBatch] = useState<BatchItem[]>([]);
  const [pendingSave, setPendingSave] = useState<Result | null>(null);
  const [previewPath, setPreviewPath] = useState(source.path);
  const [previewFailed, setPreviewFailed] = useState(false);
  const [selectedFrame, setSelectedFrame] = useState(0);
  const [sortFrames, setSortFrames] = useState<"time" | "score">("time");
  const [mediaMode, setMediaMode] = useState<"video" | "frame">("video");
  const fileRef = useRef<File | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLVideoElement>(null);
  const controller = useRef<AbortController | null>(null);
  const version = useRef(0);
  const urls = useRef<string[]>([]);
  const batchRef = useRef(batch);
  const drop = useFileDrop(upload, busy || batchBusy);
  batchRef.current = batch;
  const onSaved = useCallback(() => setPendingSave(null), []);
  const onBatchBusy = useCallback((value: boolean) => setBatchBusy(value), []);
  const updateBatch = useCallback((update: (items: BatchItem[]) => BatchItem[]) => setBatch(update), []);

  useEffect(() => {
    let active = true;
    visionRequest<{ engines: Model[] }>("/aigc/status").then((data) => { if (active) setModels(data.engines); })
      .catch(() => { if (active) setError("本地 AI 检测服务尚未就绪。"); });
    return () => {
      active = false; version.current++; controller.current?.abort();
      urls.current.forEach((u) => URL.revokeObjectURL(u));
      batchRef.current.forEach((i) => { if (i.file) URL.revokeObjectURL(i.source.path); });
    };
  }, []);

  function cancel() {
    version.current++; controller.current?.abort(); setBusy(false); setStage("");
  }
  function select(next: Source, file: File | null = null) {
    if (batchBusy) return;
    cancel(); urls.current.forEach((url) => { if (url !== next.path) URL.revokeObjectURL(url); });
    urls.current = next.path.startsWith("blob:") ? [next.path] : [];
    fileRef.current = file; setSource(next); setEngine(next.engine === "face" ? "face" : next.kind === "video" ? "verify" : next.engine as Engine); setResult(null);
    setError(""); setJobProgress(null); setPreviewFailed(false); setPreviewPath(preferredPreview(next)); setSelectedFrame(0); setMediaMode("video");
  }
  useEffect(() => { setPreviewPath(preferredPreview(INITIAL)); }, []);
  function upload(file?: File) {
    if (!file) return;
    try { select(uploadSource(file), file); } catch (e) { setError(e instanceof Error ? e.message : "上传失败"); }
  }
  function queueSources(sources: Source[]) {
    const existing = new Set(batch.map((i) => i.source.id));
    const additions = sources.filter((s) => !existing.has(s.id));
    if (batch.length + additions.length > 8) { setError("批量队列最多 8 项，请先移除已完成任务。"); return; }
    setBatch((items) => [...items, ...additions.map((s): BatchItem => ({ id: crypto.randomUUID(), source: s, status: "queued", progress: 0 }))]);
    setNotice(`已加入 ${additions.length} 项批量任务。`);
  }
  function queueFiles(files: File[]) {
    try {
      if (batch.length + files.length > 8) throw new Error("批量队列最多 8 项。");
      if (files.reduce((sum, f) => sum + f.size, 0) + batch.reduce((sum, i) => sum + (i.file?.size || 0), 0) > 400 * 1024 * 1024) throw new Error("批量上传总量上限 400 MB。");
      files.forEach(validateUpload);
      const additions = files.map((file): BatchItem => ({ id: crypto.randomUUID(), source: uploadSource(file), file, status: "queued", progress: 0 }));
      setBatch((items) => [...items, ...additions]);
    } catch (e) { setError(e instanceof Error ? e.message : "批量上传失败"); }
  }
  function openLibrary() {
    setLibraryVisited(true);
    setTab("library");
  }
  async function convert() {
    const file = fileRef.current;
    if (!file) return;
    cancel(); setBusy(true); setStage("本地兼容转换"); setJobProgress({ stage: "decode", label: "本地兼容转换", completed: 0, total: 0 }); setError("");
    const generation = version.current, abort = new AbortController(); controller.current = abort;
    try {
      const response = await fetch(`${API_BASE}/vision/transcode?extension=${file.name.split(".").pop()?.toLowerCase()}`, { method: "POST", headers: apiAccessHeaders(), body: file, signal: abort.signal });
      if (!response.ok) throw new Error((await response.json()).detail);
      const blob = await response.blob();
      if (generation !== version.current) return;
      const path = URL.createObjectURL(blob); urls.current.push(path); setPreviewPath(path); setPreviewFailed(false); setResult(null);
    } catch (e) { if (generation === version.current) setError(e instanceof Error ? e.message : "转码失败"); }
    finally { if (generation === version.current) { setBusy(false); setStage(""); } }
  }
  async function analyze(demoSource?: Source) {
    if (busy || batchBusy || !models.length) return;
    const target = demoSource || source;
    const targetEngine = demoSource ? "verify" : engine;
    const targetFrames = demoSource ? 12 : framesCount;
    const targetFile = demoSource ? null : fileRef.current;
    if (demoSource) { select(demoSource); setEngine("verify"); setFramesCount(12); }
    cancel(); setBusy(true); setError(""); setResult(null); setJobProgress(null); setSelectedFrame(0); setMediaMode("video");
    preview.current?.pause();
    const generation = version.current, abort = new AbortController(); controller.current = abort;
    try {
      await runAnalysis({ source: target, engine: targetEngine, framesCount: targetFrames, file: targetFile, signal: abort.signal,
        onStage: (stage) => { if (generation === version.current) setStage(stage); },
        onProgress: (value) => { if (generation === version.current) setJobProgress(value); },
        onResult: (value) => { if (generation === version.current) setResult(value); },
      });
    } catch (e) {
      if (generation === version.current) setError(e instanceof Error ? e.message : "分析未完成。");
    }
    finally { if (generation === version.current) { setBusy(false); setStage(""); } }
  }
  function exportResult() {
    if (result) downloadBlob(new Blob([JSON.stringify(exportableResult(result), null, 2)], { type: "application/json" }), `LexFlow-AIGC-${Date.now()}.json`);
  }
  function showFrame(frame: Frame, index: number) {
    setSelectedFrame(index); setMediaMode("frame");
    if (preview.current) { preview.current.currentTime = frame.time; preview.current.pause(); }
  }
  const selectedModel = models.find((m) => m.id === engine);
  const meta = CATALOG_BY_ID.get(source.id);
  const activeFrame = result?.frames[selectedFrame];
  const orderedFrames = (result?.frames || []).map((frame, index) => ({ frame, index })).sort((a, b) => sortFrames === "score" ? b.frame.synthetic_score - a.frame.synthetic_score : a.index - b.index);

  return <div className="aigc-studio lab-studio forensic-studio" data-engine-ready={models.length > 0} data-workspace-version="2">
    <EvidencePageHeader  title="AI / 深伪检测"  icon={ScanSearch}
      status={models.length ? "本地引擎就绪" : "连接检测引擎"} ready={models.length > 0}
      action={<button type="button" className="button-secondary" disabled={busy || batchBusy} onClick={() => { setTab("analysis"); input.current?.click(); }}><Upload size={15} />上传文件</button>} />
    <EvidenceSteps state={busy ? "running" : result ? "result" : "source"} hasSource />
    <div className="forensic-navigation"><EvidenceTabBar label="分析工作区视图" activeIndex={["analysis", "batch", "review", "library"].indexOf(tab)}>
        {([["analysis", "单项分析"], ["batch", "批量任务"], ["review", "复核记录"]] as const).map(([id, name]) => <button key={id} aria-pressed={tab === id} disabled={(busy || batchBusy) && tab !== id} onClick={() => setTab(id)}>{name}{id === "batch" && <span>{batch.length}</span>}</button>)}
        <button aria-pressed={tab === "library"} onClick={openLibrary} disabled={busy || batchBusy}>样本库</button>
      </EvidenceTabBar><section className="lab-stats" aria-label="样本覆盖概览"><span><b>{CATALOG.length}</b> 份可选样本</span></section></div>
    {notice && <div className="lab-notice" role="status">{notice}<button aria-label="关闭提示" onClick={() => setNotice("")}><X size={14} /></button></div>}
    {error && <div className="aigc-error" role="alert">{error}<button aria-label="关闭错误" onClick={() => setError("")}><X size={15} /></button></div>}
    <div hidden={tab !== "analysis"}>
      <AIGCDemoShelf active={source.id} disabled={busy || batchBusy || !models.length} onAnalyze={(next) => void analyze(next)} />
      <div className="forensic-workspace">
        <section className="aigc-input forensic-viewer">
          <header><div><span className="forensic-file-type">{source.kind === "video" ? <Video size={15} /> : <ImageIcon size={15} />}</span><strong title={source.title}>{source.title}</strong></div><span>{meta ? `${meta.width} × ${meta.height}` : "本地上传"}</span></header>
          <div className="aigc-settings">
            <label>检测模型<select value={engine} disabled={busy} onChange={(e) => { setEngine(e.target.value as Engine); setResult(null); setMediaMode("video"); }}><option value="verify">双模型交叉复核</option><option value="general">通用合成检测 · SigLIP</option><option value="community">生成图像复核 · Community Forensics</option><option value="face">人脸深伪初筛</option></select></label>
            <label>视频采样<select value={framesCount} disabled={busy || source.kind !== "video"} onChange={(e) => { setFramesCount(Number(e.target.value)); setResult(null); setSelectedFrame(0); setMediaMode("video"); }}><option value={6}>6 帧 · 快速</option><option value={12}>12 帧 · 标准</option><option value={24}>24 帧 · 细查</option></select></label>
            <button className={busy ? "button-secondary" : "button-primary"} onClick={() => busy ? cancel() : void analyze()} disabled={!models.length}>{busy ? <Square size={15} /> : <Activity size={15} />}{busy ? "停止等待" : "分析 AI 线索"}</button>
          </div>
          <ProcessingStatus active={busy} progress={jobProgress} label={stage} />
          <div className="forensic-viewer-toolbar"><div role="group" aria-label="检验画面视图">
            <button aria-pressed={mediaMode === "video"} onClick={() => setMediaMode("video")}><Video size={13} />原始画面</button>
            <button aria-pressed={mediaMode === "frame"} disabled={!activeFrame} onClick={() => { preview.current?.pause(); setMediaMode("frame"); }}><ImageIcon size={13} />采样帧</button></div>
            <span>{source.kind === "video" ? meta ? timestamp(meta.duration) : "视频" : "静态图像"}</span></div>
          <div className="aigc-media" {...drop.handlers} data-dragging={drop.dragging} data-processing={busy}>
            <FileDropOverlay visible={drop.dragging} />
            {source.kind === "video" ? <video ref={preview} hidden={mediaMode === "frame"} src={previewPath} poster={meta?.poster} controls muted playsInline preload="auto" aria-label="AI分析视频" onError={() => {
              if (source.repository !== "本地上传" && previewPath !== source.path) setPreviewPath(source.path); else setPreviewFailed(true);
            }} /> : mediaMode === "video" && <img src={source.path} alt="待核验图片" />}
            {mediaMode === "frame" && activeFrame && <img className="forensic-selected-frame" src={activeFrame.thumbnail} alt={`检验采样帧 ${selectedFrame + 1}`} />}
            {previewFailed && <div className="aigc-media-error"><span>视频编码不兼容</span>{fileRef.current && <button onClick={() => void convert()} disabled={busy}>本地转换预览</button>}<small>预览最长 3 分钟</small></div>}
            {busy && <div className="media-scan-overlay" aria-hidden="true"><i /><span><LoaderCircle size={16} className="animate-spin" />{jobProgress?.label || stage || "准备检测"}</span></div>}
          </div>
          {mediaMode === "frame" && activeFrame && <div className="forensic-frame-readout"><span>{`采样 ${String(selectedFrame + 1).padStart(2, "0")} · ${timestamp(activeFrame.time)}`}</span><span>{activeFrame.model_scores ? `SigLIP ${activeFrame.model_scores.general.toFixed(3)} · Community ${activeFrame.model_scores.community.toFixed(3)}` : `模型分数 ${activeFrame.synthetic_score.toFixed(3)}`}</span></div>}
          <div className="aigc-intake forensic-intake">
            <input ref={input} type="file" className="sr-only" aria-label="上传AI分析文件" accept="video/*,.jpg,.jpeg,.png,.webp,.mov,.mkv,.avi,.m4v" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
            <span>{meta?.collection || "LOCAL UPLOAD"}</span>
            <button className="forensic-choose-sample" type="button" disabled={busy || batchBusy} onClick={openLibrary}>更换样本</button>
            <a className="icon-button" href={source.original} download aria-label="下载原始文件" title="下载原始文件"><Download size={15} /></a>
            <button className="icon-button" aria-label="当前样本加入队列" title="加入批量队列" disabled={source.repository === "本地上传" || batch.some((i) => i.source.id === source.id)} onClick={() => queueSources([source])}><Plus size={16} /></button>
          </div>

          <section className="aigc-frames"><header><h2>采样时间线 <small>{result?.frames.length || 0} / {source.kind === "video" ? framesCount : 1}</small></h2><select aria-label="采样帧排序" value={sortFrames} onChange={(e) => setSortFrames(e.target.value as "time" | "score")}><option value="time">按时间</option><option value="score">高分优先</option></select></header>
            {result?.frames.length ? <>
              <div className="lab-signal-chart" aria-label="采样模型分数时间线">{result.frames.map((f, i) => <button key={i} aria-label={`时间线帧${i + 1}`} title={`${timestamp(f.time)} · ${f.synthetic_score.toFixed(3)}${f.model_scores ? ` / ${f.model_scores.community.toFixed(3)}` : ""}`} onClick={() => showFrame(f, i)} data-active={selectedFrame === i}><i data-high={f.band === "high"} style={{ height: `${Math.max(3, f.synthetic_score * 100)}%` }} /><small>{i + 1}</small></button>)}</div>
              <div className="aigc-frame-grid" data-cross-check={Boolean(result.cross_check)}>{orderedFrames.map(({ frame, index }) => <button key={index} onClick={() => showFrame(frame, index)} title={frame.model_scores ? `SigLIP ${frame.model_scores.general.toFixed(3)} · Community ${frame.model_scores.community.toFixed(3)} · ${frame.band === "uncertain" ? "需人工复核" : "双模型一致"}` : undefined} aria-label={`定位采样帧${index + 1}`} aria-pressed={selectedFrame === index}><img src={frame.thumbnail} alt={`采样 ${timestamp(frame.time)}`} /><span><small>{timestamp(frame.time)}</small><strong data-high={frame.band === "high"}>{frame.model_scores ? `${frame.model_scores.general.toFixed(2)} / ${frame.model_scores.community.toFixed(2)}` : frame.synthetic_score.toFixed(2)}</strong></span></button>)}</div>
            </> : <div className="forensic-empty-timeline">{Array.from({ length: 6 }, (_, i) => <span key={i}><i /><small>{String(i + 1).padStart(2, "0")}</small></span>)}</div>}
          </section>
          <details className="lab-provenance"><summary><Fingerprint size={14} />文件来源与完整性<span>{result?.sha256 ? "原件已核对" : "来源记录"}</span></summary>
            <dl><div><dt>原件 SHA-256</dt><dd><code>{result?.sha256 || source.sha256 || "分析时计算"}</code></dd></div><div><dt>采样输入 SHA-256</dt><dd><code>{result?.sampling.preview_sha256 || "待分析"}</code></dd></div><div><dt>采样方式</dt><dd>{result?.sampling.decoder?.startsWith("opencv-original-") ? "原件直接解码" : source.kind === "image" ? "原始图片" : "待检验"}</dd></div><div><dt>来源 / 许可</dt><dd>{source.repository} · {source.license}</dd></div><div><dt>版本</dt><dd><code>{source.revision || "用户上传"}</code></dd></div>{source.archive_entry && <div><dt>归档路径</dt><dd>{source.archive_entry}</dd></div>}</dl>

          </details>
        </section>
        <AIGCConclusion key={result?.id || source.id} result={result} busy={busy} model={selectedModel} onExport={exportResult} onSave={() => { if (result) { setPendingSave(result); setTab("review"); } }} onLocate={(index) => { if (result) showFrame(result.frames[index], index); }} />
      </div>
    </div>
    {libraryVisited && <div hidden={tab !== "library"}><AIGCSampleLibrary source={source} onSelect={(next) => { select(next); setTab("analysis"); }} onAnalyze={(next) => { setTab("analysis"); void analyze(next); }} onQueue={queueSources} queueIds={batch.map((i) => i.source.id)} /></div>}
    <div hidden={tab !== "batch" && tab !== "review"}>
      <AIGCBatchReview mode={tab === "review" ? "review" : "batch"} items={batch} setItems={updateBatch} pendingSave={pendingSave} onSaved={onSaved} onAddFiles={queueFiles} onOpenLibrary={openLibrary} onBusyChange={onBatchBusy} />
    </div>
  </div>;
}
