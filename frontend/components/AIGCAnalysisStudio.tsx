"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Activity, ChevronLeft, ChevronRight, Download, Plus, RefreshCw, Square, Upload, X } from "lucide-react";
import { CATALOG, CATALOG_BY_ID, DEMO_CURATED_IDS } from "@/lib/aigc-catalog";
import { plainError, API_BASE, apiAccessHeaders } from "@/lib/api";
import { downloadBlob, timestamp, visionRequest } from "@/lib/local-vision";
import { exportableResult, preferredPreview, runAnalysis, uploadSource, validateUpload, type Engine, type Frame, type Model, type Result, type Source } from "@/lib/aigc-analysis";
import { AIGCSampleLibrary } from "@/components/AIGCSampleLibrary";
import { AIGCBatchReview, type BatchItem } from "@/components/AIGCBatchReview";
import { AIGCConclusion } from "@/components/AIGCConclusion";
import { AIGCDemoShelf } from "@/components/AIGCDemoShelf";
import { bandTone, EvidencePageHeader, EvidenceSteps, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
import type { DetectionProgress } from "@/lib/forensics";
import type { Tone } from "@/lib/tone";

const INITIAL = CATALOG_BY_ID.get(DEMO_CURATED_IDS[0]) || CATALOG[0];

function frameScores(frame: Frame) {
  return frame.model_scores
    ? `SigLIP ${frame.model_scores.general.toFixed(3)} · Community ${frame.model_scores.community.toFixed(3)}`
    : `模型分数 ${frame.synthetic_score.toFixed(3)}`;
}

function FaceSamples({ frame }: { frame: Frame }) {
  // Face runs return per-crop scores in addition to the maximum stored on the frame.
  if (!("faces" in frame) || !Array.isArray(frame.faces)) return null;
  return <div className="aigc-faces" aria-label="人脸采样">
    {frame.faces.map((face: { crop: string; synthetic_score: number }, index) => <figure key={index}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={face.crop} alt={`人脸采样 ${index + 1}`} />
      <figcaption>人脸 {index + 1}<strong>{face.synthetic_score.toFixed(3)}</strong></figcaption>
    </figure>)}
  </div>;
}

/** 双模型看一致性判断；单模型按预设区间。 */
function frameTone(frame: Frame, cross: boolean): Tone {
  return cross ? bandTone(frame.band) : frame.synthetic_score >= .8 ? "miss" : frame.synthetic_score <= .2 ? "ok" : "near";
}

function reveal(target: HTMLElement | null) {
  if (!target) return;
  const bounds = target.getBoundingClientRect();
  if (bounds.top >= 80 && bounds.bottom <= window.innerHeight) return;
  target.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}

export function AIGCAnalysisStudio() {
  const [source, setSource] = useState<Source>(INITIAL);
  const [engine, setEngine] = useState<Engine>("verify");
  const [models, setModels] = useState<Model[]>([]);
  const [connectionFailed, setConnectionFailed] = useState(false);
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [framesCount, setFramesCount] = useState(6);
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");
  const [analysisError, setAnalysisError] = useState("");
  const [stopped, setStopped] = useState(false);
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
  const viewer = useRef<HTMLElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const chart = useRef<HTMLDivElement>(null);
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
    const connection = new AbortController();
    visionRequest<{ engines: Model[] }>("/aigc/status", { signal: connection.signal }).then(({ engines }) => {
      if (connection.signal.aborted) return;
      if (Array.isArray(engines) && engines.length) setModels(engines);
      else setConnectionFailed(true);
    }).catch(() => { if (!connection.signal.aborted) setConnectionFailed(true); });
    return () => connection.abort();
  }, [connectionAttempt]);

  useEffect(() => {
    return () => {
      version.current++; controller.current?.abort();
      urls.current.forEach((u) => URL.revokeObjectURL(u));
      batchRef.current.forEach((i) => { if (i.file) URL.revokeObjectURL(i.source.path); });
    };
  }, []);

  function cancel() {
    version.current++; controller.current?.abort(); setBusy(false); setStage(""); setJobProgress(null);
    setAnalysisError(""); setStopped(false);
  }
  function resetAnalysis() {
    setResult(null); setSelectedFrame(0); setMediaMode("video"); setAnalysisError(""); setStopped(false);
  }
  function select(next: Source, file: File | null = null) {
    if (batchBusy) return;
    cancel(); urls.current.forEach((url) => { if (url !== next.path) URL.revokeObjectURL(url); });
    urls.current = next.path.startsWith("blob:") ? [next.path] : [];
    fileRef.current = file; setSource(next); setEngine(next.engine === "face" ? "face" : next.kind === "video" ? "verify" : next.engine as Engine);
    setError(""); setNotice(""); setPreviewFailed(false); setPreviewPath(preferredPreview(next)); resetAnalysis();
    requestAnimationFrame(() => reveal(viewer.current));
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
    requestAnimationFrame(() => reveal(document.getElementById("aigc-library")));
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
      const path = URL.createObjectURL(blob); urls.current.push(path); setPreviewPath(path); setPreviewFailed(false);
    } catch (e) { if (generation === version.current) setAnalysisError(e instanceof Error ? e.message : "转码失败"); }
    finally { if (generation === version.current) { setBusy(false); setStage(""); } }
  }
  async function analyze(demoSource?: Source) {
    if (busy || batchBusy) return;
    if (!models.length) {
      if (demoSource) select(demoSource);
      return;
    }
    const target = demoSource || source;
    const targetEngine = demoSource ? "verify" : engine;
    const targetFrames = demoSource ? 12 : framesCount;
    const targetFile = demoSource ? null : fileRef.current;
    if (demoSource) { select(demoSource); setEngine("verify"); setFramesCount(12); }
    cancel(); setBusy(true); setError(""); setNotice(""); resetAnalysis();
    preview.current?.pause();
    const generation = version.current, abort = new AbortController(); controller.current = abort;
    try {
      await runAnalysis({ source: target, engine: targetEngine, framesCount: targetFrames, file: targetFile, signal: abort.signal,
        onStage: (stage) => { if (generation === version.current) setStage(stage); },
        onProgress: (value) => { if (generation === version.current) setJobProgress(value); },
        onResult: (value) => { if (generation === version.current) setResult(value); },
      });
    } catch (e) {
      if (generation === version.current) setAnalysisError(e instanceof Error ? e.message : "分析未完成。");
    }
    finally { if (generation === version.current) { setBusy(false); setStage(""); } }
  }
  function exportResult() {
    if (result) downloadBlob(new Blob([JSON.stringify(exportableResult(result), null, 2)], { type: "application/json" }), `LexFlow-AIGC-${Date.now()}.json`);
  }
  function showFrame(index: number, locate = false) {
    const frame = result?.frames[index];
    if (!frame) return;
    setSelectedFrame(index); setMediaMode("frame");
    if (preview.current) { preview.current.currentTime = frame.time; preview.current.pause(); }
    if (locate) {
      toolbar.current?.focus({ preventScroll: true });
      reveal(toolbar.current);
    }
  }
  function navigateFrame(event: KeyboardEvent<HTMLDivElement>, mode: "viewer" | "timeline" | "grid") {
    if (!result?.frames.length || event.altKey || event.ctrlKey || event.metaKey) return;
    const current = mode === "grid" ? orderedFrames.findIndex(item => item.index === selectedFrame) : selectedFrame;
    const last = result.frames.length - 1;
    const next = event.key === "ArrowLeft" ? Math.max(0, current - 1) : event.key === "ArrowRight" ? Math.min(last, current + 1)
      : event.key === "Home" ? 0 : event.key === "End" ? last : null;
    if (next === null) return;
    event.preventDefault();
    showFrame(mode === "grid" ? orderedFrames[next].index : next);
    if (mode !== "viewer") event.currentTarget.querySelectorAll("button")[next]?.focus();
  }
  const selectedModel = models.find((m) => m.id === engine);
  const meta = CATALOG_BY_ID.get(source.id);
  const activeFrame = result?.frames[selectedFrame];
  const sampleCount = source.kind === "video" ? framesCount : 1;
  const processed = jobProgress?.stage === "inference" ? jobProgress.completed : jobProgress?.stage === "save" ? sampleCount : 0;
  const orderedFrames = (result?.frames || []).map((frame, index) => ({ frame, index })).sort((a, b) => sortFrames === "score" ? b.frame.synthetic_score - a.frame.synthetic_score : a.index - b.index);

  useEffect(() => {
    const bar = chart.current?.querySelector<HTMLButtonElement>('[data-active="true"]');
    const viewport = chart.current?.parentElement;
    if (!bar || !viewport) return;
    const selected = bar.getBoundingClientRect(), bounds = viewport.getBoundingClientRect();
    if (selected.left < bounds.left || selected.right > bounds.right) {
      viewport.scrollLeft += selected.left - bounds.left - (bounds.width - selected.width) / 2;
    }
  }, [selectedFrame, result]);

  const provenance = <details className="ev-more"><summary>文件来源与完整性</summary>
    <dl className="ev-dl"><dt>原件 SHA-256</dt><dd><code>{result?.sha256 || source.sha256 || "分析时计算"}</code></dd><dt>采样输入 SHA-256</dt><dd><code>{result?.sampling.preview_sha256 || "待分析"}</code></dd><dt>采样方式</dt><dd>{result?.sampling.decoder?.startsWith("opencv-original-") ? "原件直接解码" : source.kind === "image" ? "原始图片" : "待检验"}</dd><dt>来源 / 许可</dt><dd>{source.repository} · {source.license}</dd><dt>版本</dt><dd><code>{source.revision || "用户上传"}</code></dd>{source.archive_entry && <><dt>归档路径</dt><dd>{source.archive_entry}</dd></>}</dl>
  </details>;
  const frames = result?.frames || [];

  return <div className="ev aigc aigc-studio lab-studio forensic-studio" data-state={busy ? "running" : result ? "result" : "ready"} data-engine-ready={models.length > 0} data-workspace-version="2">
    <EvidencePageHeader title="AI / 深伪检测" status={models.length ? "检测引擎就绪" : connectionFailed ? "检测引擎离线" : "连接检测引擎"} ready={models.length > 0}
      action={<button type="button" className="button-secondary" disabled={busy || batchBusy} onClick={() => { setTab("analysis"); input.current?.click(); }}><Upload />上传文件</button>}>
      <EvidenceSteps state={busy ? "running" : result ? "result" : "source"} hasSource />
      <Seg label="分析工作区视图" value={tab} onChange={(id) => id === "library" ? openLibrary() : setTab(id)} options={[
        { value: "analysis", label: "单项分析", disabled: (busy || batchBusy) && tab !== "analysis" },
        { value: "batch", label: <>批量任务{batch.length > 0 && <small>{batch.length}</small>}</>, disabled: (busy || batchBusy) && tab !== "batch" },
        { value: "review", label: "复核记录", disabled: (busy || batchBusy) && tab !== "review" },
        { value: "library", label: <>样本库<small className="lab-stats" aria-label={`${CATALOG.length} 份可选样本`}>{CATALOG.length}</small></>, disabled: busy || batchBusy },
      ]} />
    </EvidencePageHeader>
    <input ref={input} type="file" className="sr-only" aria-label="上传AI分析文件" accept="video/*,.jpg,.jpeg,.png,.webp,.mov,.mkv,.avi,.m4v" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
    {notice && <div className="ban ok" role="status"><span className="flex-1">{notice}</span><button type="button" className="x" aria-label="关闭提示" onClick={() => setNotice("")}><X /></button></div>}
    {error && <div className="ban bad aigc-error" role="alert"><span className="flex-1">{plainError(error)}</span><button type="button" className="x" aria-label="关闭错误" onClick={() => setError("")}><X /></button></div>}

    <div className="aigc-view" hidden={tab !== "analysis"}>
      <div className="ev-board forensic-workspace">
        <section className="ev-stage aigc-input forensic-viewer" ref={viewer} aria-label="待检原件">
          <header className="ev-head">
            <div><h2 title={source.title}>{source.title}</h2><p>{source.kind === "video" ? "视频" : "图片"} · {meta ? `${meta.width} × ${meta.height}${source.kind === "video" ? ` · ${timestamp(meta.duration)}` : ""} · ${meta.collection || meta.repository}` : "本地上传"}</p></div>
            <div className="ev-tools">
              <Seg small label="检验画面视图" value={mediaMode} onChange={(mode) => mode === "video" ? setMediaMode("video") : showFrame(selectedFrame)}
                options={[{ value: "video", label: "原始画面" }, { value: "frame", label: "采样帧", disabled: !activeFrame }]} />
              <button className="btn sm" type="button" disabled={busy || batchBusy} onClick={openLibrary}>更换样本</button>
              <a className="icon-button" href={source.original} download aria-label="下载原始文件" title="下载原始文件"><Download /></a>
              <button type="button" className="icon-button" aria-label="当前样本加入队列" title="加入批量队列" disabled={source.repository === "本地上传" || batch.some((i) => i.source.id === source.id)} onClick={() => queueSources([source])}><Plus /></button>
            </div>
          </header>
          <div className="aigc-media" role="group" aria-label="检验画面与采样定位" ref={toolbar} tabIndex={-1} onKeyDown={event => navigateFrame(event, "viewer")} {...drop.handlers} data-dragging={drop.dragging} data-processing={busy}>
            <FileDropOverlay visible={drop.dragging} />
            {source.kind === "video" ? <video ref={preview} hidden={mediaMode === "frame"} src={previewPath} poster={meta?.poster} controls muted playsInline preload="auto" aria-label="AI分析视频" onError={() => {
              if (source.repository !== "本地上传" && previewPath !== source.path) setPreviewPath(source.path); else setPreviewFailed(true);
            // eslint-disable-next-line @next/next/no-img-element
            }} /> : mediaMode === "video" && <img src={source.path} alt="待核验图片" />}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {mediaMode === "frame" && activeFrame && <img className="forensic-selected-frame" src={activeFrame.thumbnail} alt={`检验采样帧 ${selectedFrame + 1}`} />}
            {previewFailed && mediaMode === "video" && <div className="aigc-media-error"><strong>视频预览不可用</strong>{fileRef.current && <><button type="button" className="btn sm" onClick={() => void convert()} disabled={busy}>本地转换预览</button><small>预览最长 3 分钟</small></>}</div>}
            {busy && <i className="ev-beam" aria-hidden="true" />}
            {frames.length > 1 && mediaMode === "frame" && <>
              <button type="button" className="aigc-step" aria-label="上一采样帧" title="上一采样帧（←）" disabled={!selectedFrame} onClick={() => showFrame(selectedFrame - 1)}><ChevronLeft /></button>
              <button type="button" className="aigc-step" aria-label="下一采样帧" title="下一采样帧（→）" disabled={selectedFrame === frames.length - 1} onClick={() => showFrame(selectedFrame + 1)}><ChevronRight /></button>
            </>}
            {mediaMode === "frame" && activeFrame && <div className="forensic-frame-readout" role="status">
              <Pip tone={frameTone(activeFrame, Boolean(result?.cross_check))} /><b>{selectedFrame + 1} / {frames.length}</b><span>{timestamp(activeFrame.time)}{activeFrame.band === "uncertain" && " · 待复核"}</span><span>{frameScores(activeFrame)}</span>
            </div>}
          </div>
          <div className="aigc-strip">
            <div className="aigc-strip-top"><b>采样 <span>{result ? frames.length : busy ? processed : 0} / {result?.sampling.requested ?? sampleCount}</span></b>
              {result && frames.length > 1 && <select className="pick" aria-label="采样帧排序" value={sortFrames} onChange={(e) => setSortFrames(e.target.value as "time" | "score")}>
                <option value="time">按时间</option><option value="score">{result.cross_check ? "SigLIP 高分优先" : "高分优先"}</option>
              </select>}
            </div>
            {frames.length ? <div className="aigc-frame-grid" role="group" aria-label="采样帧列表" style={{ "--n": frames.length } as CSSProperties} data-cross-check={Boolean(result?.cross_check)} onKeyDown={event => navigateFrame(event, "grid")}>
              {orderedFrames.map(({ frame, index }) => <button type="button" key={index} onClick={() => showFrame(index, true)} data-tone={frameTone(frame, Boolean(result?.cross_check))}
                tabIndex={index === selectedFrame ? 0 : -1} title={`${frameScores(frame)}${frame.band === "uncertain" ? " · 待复核" : ""}`}
                aria-label={`定位采样帧${index + 1}`} aria-description={`${timestamp(frame.time)} · ${frameScores(frame)}`} aria-pressed={selectedFrame === index}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={frame.thumbnail} alt={`采样 ${timestamp(frame.time)}`} />
                <i /><small>{timestamp(frame.time)}</small>
              </button>)}
            </div> : <div className="aigc-frame-grid is-blank" aria-hidden="true" style={{ "--n": sampleCount } as CSSProperties}>
              {Array.from({ length: sampleCount }, (_, i) => <span key={i} data-on={busy && i < processed} data-now={busy && jobProgress?.stage === "inference" && i === processed}><small>{i + 1}</small></span>)}
            </div>}
          </div>
          <div className="ev-foot aigc-settings">
            <select className="pick" aria-label="检测模型" value={engine} disabled={busy} onChange={(e) => { setEngine(e.target.value as Engine); resetAnalysis(); }}><option value="verify">双模型交叉复核</option><option value="general">通用合成检测 · SigLIP</option><option value="community">生成图像复核 · Community Forensics</option><option value="face">人脸深伪初筛</option></select>
            {source.kind === "video" ? <select className="pick" aria-label="视频采样" value={framesCount} disabled={busy} onChange={(e) => { setFramesCount(Number(e.target.value)); resetAnalysis(); }}><option value={6}>6 帧 · 快速</option><option value={12}>12 帧 · 标准</option><option value={24}>24 帧 · 细查</option></select>
              : <select className="pick" aria-label="图片采样" disabled><option>单张图片</option></select>}
            <span className="grow">{stopped && <span role="status" className="chip near">已停止等待</span>}</span>
            {connectionFailed ? <button type="button" className="button-secondary" onClick={() => { setConnectionFailed(false); setConnectionAttempt(value => value + 1); }}><RefreshCw />重新连接</button>
              : <button type="button" className={busy ? "button-secondary" : "button-primary"} onClick={() => { if (busy) { cancel(); setStopped(true); } else void analyze(); }} disabled={!busy && !models.length}>
                {busy ? <Square /> : <Activity />}{busy ? "停止等待" : stopped || analysisError || result ? "重新分析" : "分析 AI 线索"}
              </button>}
            {analysisError && <div role="alert" className="ban bad aigc-error w-full"><span className="flex-1">{plainError(analysisError)}</span><button type="button" className="x" aria-label="关闭分析错误" onClick={() => setAnalysisError("")}><X /></button></div>}
          </div>
        </section>

        <ProcessingStatus active={busy} progress={jobProgress} label={stage} />

        {result && (frames.length > 1 || Boolean(result.excluded_samples?.length) || result.engine === "face") && <section className="ev-stage aigc-line" aria-label="采样时间线">
          <header className="ev-head"><div><h2>采样时间线</h2></div>
            <div className="ev-keys">{result.cross_check && <><span><i className="aigc-dot" />SigLIP</span><span><i className="aigc-dot is-second" />Community</span></>}</div></header>
          {frames.length > 1 && <div className="aigc-chart-scroll">
            <div className="lab-signal-chart" role="group" aria-label="采样模型分数时间线" ref={chart} style={{ "--n": frames.length } as CSSProperties} onKeyDown={event => navigateFrame(event, "timeline")}>
              {frames.map((frame, index) => <button type="button" key={index} aria-label={`时间线帧${index + 1}`}
                title={`${timestamp(frame.time)} · ${frameScores(frame)}`} aria-description={frameScores(frame)} data-tone={frameTone(frame, Boolean(result?.cross_check))}
                tabIndex={index === selectedFrame ? 0 : -1} onClick={() => showFrame(index, true)}
                aria-pressed={index === selectedFrame} data-active={index === selectedFrame} style={{ "--i": index, "--a": frame.synthetic_score, "--b": frame.model_scores?.community ?? frame.synthetic_score } as CSSProperties}>
                <span><i className="link" /><i className="aigc-dot" />{frame.model_scores && <i className="aigc-dot is-second" />}</span>
                <small>{timestamp(frame.time)}</small>
              </button>)}
            </div>
          </div>}
          {mediaMode === "frame" && activeFrame && result.engine === "face" && <FaceSamples frame={activeFrame} />}
          {result.excluded_samples?.length ? <details className="ev-more aigc-excluded">
            <summary>已排除 {result.excluded_samples.length} 个采样</summary>
            {result.excluded_samples.map((entry, index) => <p key={index}>{timestamp(entry.time)} · {entry.reason}</p>)}
          </details> : null}
        </section>}

        <AIGCConclusion key={result?.id || source.id} result={result} busy={busy} model={selectedModel}
          selectedFrame={selectedFrame} sampleCount={sampleCount} onExport={exportResult} provenance={provenance}
          onSave={() => { if (result) { setPendingSave(result); setTab("review"); } }}
          onReviewed={run => setResult(current => current?.id === run.id ? { ...current, reviews: run.reviews } : current)}
          onLocate={(index) => showFrame(index, true)} />
      </div>
      <AIGCDemoShelf active={source.id} running={busy} completed={Boolean(result?.complete)} disabled={busy || batchBusy || !models.length} onAnalyze={(next) => void analyze(next)} />
    </div>
    {libraryVisited && <div hidden={tab !== "library"}><AIGCSampleLibrary source={source} onSelect={(next) => { select(next); setTab("analysis"); }} onAnalyze={(next) => { setTab("analysis"); void analyze(next); }} onQueue={queueSources} queueIds={batch.map((i) => i.source.id)} /></div>}
    <div hidden={tab !== "batch" && tab !== "review"}>
      <AIGCBatchReview mode={tab === "review" ? "review" : "batch"} items={batch} setItems={updateBatch} pendingSave={pendingSave} onSaved={onSaved} onAddFiles={queueFiles} onOpenLibrary={openLibrary} onBusyChange={onBatchBusy} />
    </div>
  </div>;
}
