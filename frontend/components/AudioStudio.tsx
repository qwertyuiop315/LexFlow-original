"use client";

import { useEffect, useRef, useState } from "react";
import { AudioLines, Download, ExternalLink, FileAudio, LoaderCircle, ShieldCheck, Upload } from "lucide-react";
import { AudioDemoShelf, type AudioExample } from "@/components/AudioDemoShelf";
import { ForensicRecords, ForensicReview } from "@/components/ForensicRecords";
import { forensicFile, forensicRequest, submitDetection, type DetectionProgress, type ForensicRun } from "@/lib/forensics";
import { EvidencePageHeader, EvidenceSteps, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";

type AudioStatus = { models: { name: string; installed: boolean }[]; max_seconds: number };
const seconds = (value: number) => `${Math.floor(value / 60).toString().padStart(2, "0")}:${(value % 60).toFixed(1).padStart(4, "0")}`;

export function AudioStudio() {
  const [status, setStatus] = useState<AudioStatus | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [run, setRun] = useState<ForensicRun | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<DetectionProgress | null>(null);
  const controller = useRef<AbortController | null>(null);
  const [refreshKey, setRefreshKey] = useState("");
  const [selectedSegment, setSelectedSegment] = useState(-1);
  const [sample, setSample] = useState<AudioExample | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const previewUrl = useRef("");
  const active = useRef(true);
  const selection = useRef(0);
  const installed = status?.models.every((model) => model.installed);
  const drop = useFileDrop(choose, busy);
  useEffect(() => {
    active.current = true;
    forensicRequest<AudioStatus>("/audio/status").then((value) => { if (active.current) setStatus(value); }).catch((cause) => { if (active.current) setError(cause.message); });
    return () => { active.current = false; selection.current++; controller.current?.abort(); URL.revokeObjectURL(previewUrl.current); };
  }, []);
  function setAudio(blob: Blob) {
    URL.revokeObjectURL(previewUrl.current);
    previewUrl.current = URL.createObjectURL(blob); setPreview(previewUrl.current);
  }
  function choose(next?: File) {
    if (!next || busy) return;
    if (!/\.(wav|flac|mp3|m4a|ogg|webm|mp4)$/i.test(next.name) || !next.size || next.size > 50 * 1024 * 1024) { setError("请选择非空的音频或含音轨视频，最大 50 MB。"); return; }
    selection.current++; setSample(null); setFile(next); setRun(null); setSelectedSegment(-1); setError(""); setAudio(next);
  }
  async function analyze(demo?: AudioExample) {
    if ((!file && !demo) || busy) return;
    const id = ++selection.current;
    setBusy(true); setError(""); setRun(null); setSelectedSegment(-1); setProgress(null);
    const abort = new AbortController(); controller.current = abort;
    try {
      let target = file;
      if (demo) {
        setSample(demo); setFile(null); setPreview("");
        setProgress({ stage: "source", label: "读取公开录音", completed: 0, total: 0 });
        const response = await fetch(demo.path, { signal: abort.signal });
        if (!response.ok) throw new Error("公开录音读取失败");
        const blob = await response.blob();
        const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
        const sha256 = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
        if (!active.current || id !== selection.current || abort.signal.aborted) return;
        if (sha256 !== demo.sha256) throw new Error("公开录音校验失败");
        target = new File([blob], demo.path.split("/").pop()!, { type: "audio/flac" });
        setFile(target); setAudio(target);
      }
      if (!target) return;
      const form = new FormData(); form.append("file", target); form.append("kind", "audio");
      const result = await submitDetection<ForensicRun>(form, { signal: abort.signal, onProgress: (value) => { if (active.current) setProgress(value); } });
      if (demo && result.source_sha256 !== demo.sha256) throw new Error("检测记录原件校验失败");
      if (active.current && id === selection.current) { setRun(result); setRefreshKey(result.id); }
    } catch (cause) { if (active.current) { setError(abort.signal.aborted ? "已停止等待" : cause instanceof Error ? cause.message : "音频检测失败"); setRefreshKey(String(Date.now())); } }
    finally { if (active.current) setBusy(false); }
  }
  const summary = run?.summary;
  return <div className="audio-studio">
    <EvidencePageHeader  title="音频仿声检测"  icon={AudioLines}
      ready={installed} status={installed ? "模型就绪" : status ? "模型未安装" : "检查检测引擎…"} />
    <EvidenceSteps state={busy ? "running" : run?.summary ? "result" : "source"} hasSource={Boolean(preview)} />
    <AudioDemoShelf active={sample?.id} disabled={busy || !installed} onAnalyze={(next) => void analyze(next)} />
    {error && <div className="forensic-message-error" role="alert">{error}</div>}
    <div className="audio-workspace">
      <section className="audio-source-panel" {...drop.handlers} data-dragging={drop.dragging}><FileDropOverlay visible={drop.dragging} /><header><h2><FileAudio size={17} />待检录音</h2><button className="button-secondary" disabled={busy} onClick={() => input.current?.click()}><Upload size={15} />选择文件</button></header>
        <input ref={input} type="file" className="sr-only" aria-label="上传音频检测原件" accept=".wav,.flac,.mp3,.m4a,.ogg,.webm,.mp4" onChange={(event) => { choose(event.target.files?.[0]); event.target.value = ""; }} />
        {!preview ? <button className="audio-dropzone" disabled={busy} onClick={() => input.current?.click()}><FileAudio size={34} /><strong>上传录音或含音轨的视频</strong><span>WAV / FLAC / MP3 / M4A / OGG / WebM / MP4</span><small>最大 50 MB · 最长 {status ? status.max_seconds / 60 : 5} 分钟</small></button>
          : <div className="audio-player"><FileAudio size={36} /><strong>{run?.filename || file?.name}</strong><audio ref={audio} src={preview} controls preload="metadata" aria-label="待检录音播放器" /></div>}
        <ProcessingStatus active={busy} progress={progress} kind="audio" />
        <div className="audio-intake-actions"><button className="button-primary" disabled={!file || busy || !installed} onClick={() => void analyze()}>{busy ? <LoaderCircle className="animate-spin" size={16} /> : <AudioLines size={16} />}{busy ? "正在本地检测…" : "开始本地检测"}</button>
          {busy && <button className="button-secondary" onClick={() => controller.current?.abort()}>停止等待</button>}
          </div>
        {run?.segments && <div className="audio-segments"><h3>分段检测线索</h3><div className="audio-segment-legend">高分 ≥ 0.8 · 低分 ≤ 0.2 · 中间区间待复核 · 灰色为排除片段</div>
          {run.segments.map((segment, index) => <button key={index} data-band={segment.band} aria-pressed={selectedSegment === index} onClick={() => { setSelectedSegment(index); if (audio.current) { audio.current.currentTime = segment.start; void audio.current.play().catch(() => {}); } }}>
            <span><strong>{seconds(segment.start)} – {seconds(segment.end)}</strong><small>语音 {Math.round(segment.speech_fraction * 100)}% · {segment.rms_dbfs} dBFS{segment.repeated_padding ? " · 短片段重复补齐" : ""}</small></span>
            <span><strong>{segment.score === null ? "无法检测" : segment.score.toFixed(3)}</strong><small>{segment.excluded_reason || (segment.band === "high" ? "合成线索较强" : segment.band === "low" ? "未见稳定信号" : "信号不足")}</small></span>
          </button>)}</div>}
      </section>
      <aside className="audio-report-panel" aria-label="音频检测报告" data-result-ready={Boolean(summary)} aria-busy={busy}><header><h2><ShieldCheck size={17} />检测报告</h2><span>{busy ? "处理中" : run?.state === "failed" ? "检测失败" : run?.state === "running" ? "处理中" : run ? "检测完成" : "待检测"}</span></header>
        {busy && <div className="processing-wave" aria-hidden="true">{Array.from({ length: 12 }, (_, index) => <i key={index} style={{ animationDelay: `${index * 80}ms` }} />)}</div>}
        <div className="audio-verdict" data-band={summary?.band}><AudioLines size={28} /><h3>{summary?.band === "high" ? "检出 AI 语音线索" : summary?.band === "low" ? "未检出 AI 语音线索" : summary?.band === "uncertain" ? "需要复核" : summary?.title || (busy ? "正在分析录音" : run?.state === "failed" ? "本次未生成检测结论" : run?.state === "running" ? "正在检测" : "待检测")}</h3><p>{summary ? `${run?.segments?.length || 0} 个窗口 · 有效覆盖 ${Math.round((summary.coverage || 0) * 100)}%` : run?.error || ""}</p></div>
        {sample && <div className="audio-sample-source"><a href={sample.path} download><Download size={13} />原始录音</a><a href={sample.source} target="_blank" rel="noreferrer"><ExternalLink size={13} />来源</a></div>}
        {summary && <div className="audio-summary-metrics"><div><span>中位分数</span><strong>{summary.median === null ? "—" : summary.median.toFixed(3)}</strong></div><div><span>高分片段</span><strong>{summary.high}</strong></div><div><span>排除片段</span><strong>{summary.excluded || 0}</strong></div></div>}
        
        {run && <><ForensicReview key={run.id} run={run} onChange={(updated) => setRun((current) => current?.id === updated.id ? updated : current)} /><details className="audio-integrity"><summary>原件与结果完整性</summary><dl><dt>原件 SHA-256</dt><dd>{run.source_sha256}</dd><dt>结果 SHA-256</dt><dd>{run.result_sha256}</dd><dt>模型版本</dt><dd>{run.model?.revision}</dd><dt>检测时间</dt><dd>{new Date(run.created).toLocaleString("zh-CN")}</dd></dl></details></>}
      </aside>
    </div>
    <ForensicRecords kind="audio" disabled={busy} refreshKey={refreshKey} onOpen={async (result) => {
      const current = ++selection.current;
      setError(""); setRun(result); setSample(null); setFile(null); setSelectedSegment(-1);
      URL.revokeObjectURL(previewUrl.current); previewUrl.current = ""; setPreview("");
      try { const blob = await forensicFile(result.id, "original"); if (active.current && current === selection.current) { setAudio(blob); setFile(new File([blob], result.filename, { type: blob.type })); } }
      catch (cause) { if (active.current && current === selection.current) setError(cause instanceof Error ? cause.message : "原件读取失败"); }
    }} />
  </div>;
}
