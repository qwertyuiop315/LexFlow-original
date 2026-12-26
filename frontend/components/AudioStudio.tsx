"use client";

import { useEffect, useRef, useState } from "react";
import { AudioLines, ExternalLink, Pause, Play, Square, Upload } from "lucide-react";
import { AudioDemoShelf, type AudioExample } from "@/components/AudioDemoShelf";
import { ForensicRecords, ForensicReview } from "@/components/ForensicRecords";
import { forensicFile, forensicRequest, submitDetection, type DetectionProgress, type ForensicRun } from "@/lib/forensics";
import { bandTone, EvidenceDrop, EvidencePageHeader, EvidenceSteps, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { Pip } from "@/components/ui/Display";
import { ErrorState } from "@/components/ui/ReasoningUI";

type AudioStatus = { models: { name: string; installed: boolean }[]; max_seconds: number };
const seconds = (value: number) => `${Math.floor(value / 60).toString().padStart(2, "0")}:${(value % 60).toFixed(1).padStart(4, "0")}`;
const BARS = 132;

/** 从原件算出波形高度；浏览器解不开的格式返回 null，界面改画平直的基线。 */
async function readPeaks(blob: Blob): Promise<number[] | null> {
  try {
    const context = new OfflineAudioContext(1, 1, 16000);
    const samples = (await context.decodeAudioData(await blob.arrayBuffer())).getChannelData(0);
    const size = Math.max(1, Math.floor(samples.length / BARS));
    const peaks = Array.from({ length: BARS }, (_, bar) => {
      let sum = 0;
      for (let at = bar * size; at < Math.min(samples.length, (bar + 1) * size); at++) sum += samples[at] * samples[at];
      return Math.sqrt(sum / size);
    });
    const top = Math.max(...peaks) || 1;
    return peaks.map((value) => Math.sqrt(value / top));
  } catch { return null; }
}

/** 上传口插图：一段声音，几处带着状态色。 */
function WaveArt() {
  return <span className="wave-art">{Array.from({ length: 46 }, (_, index) => {
    const height = .1 + Math.abs(Math.sin(index * .43) * Math.cos(index * .17 + .6)) * .9;
    return <i key={index} data-tone={index > 9 && index < 15 ? "ok" : index > 21 && index < 26 ? "near" : index > 33 && index < 40 ? "miss" : undefined} style={{ "--h": height, "--i": index } as React.CSSProperties} />;
  })}</span>;
}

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
  const [peaks, setPeaks] = useState<number[] | null>(null);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [length, setLength] = useState(0);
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
    const url = previewUrl.current = URL.createObjectURL(blob); setPreview(url);
    setPeaks(null); setPosition(0); setLength(0); setPlaying(false);
    void readPeaks(blob).then((value) => { if (active.current && previewUrl.current === url) setPeaks(value); });
  }
  function playFrom(time?: number) {
    const player = audio.current;
    if (!player) return;
    if (time !== undefined) { player.currentTime = time; setPosition(time); }
    void player.play().catch(() => {});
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
  const segments = run?.segments || [];
  const total = run?.duration || length || 0;
  const chosen = segments[selectedSegment];
  // 窗口之间有重叠：每一格波形归到中心离它最近的窗口
  const barTone = (bar: number) => {
    if (!segments.length || !total) return undefined;
    const at = (bar + .5) / BARS * total;
    return bandTone(segments.reduce((best, segment) => Math.abs((segment.start + segment.end) / 2 - at) < Math.abs((best.start + best.end) / 2 - at) ? segment : best).band);
  };
  return <div className="ev audio" data-state={busy ? "running" : run ? "result" : preview ? "ready" : "idle"}>
    <EvidencePageHeader title="音频仿声检测" ready={installed} status={installed ? "模型就绪" : status ? "模型未安装" : "检查检测引擎…"}
      action={(preview || busy || run) && <button type="button" className="button-secondary" disabled={busy} onClick={() => input.current?.click()}><Upload />换一份</button>}>
      <EvidenceSteps state={busy ? "running" : run?.summary ? "result" : "source"} hasSource={Boolean(preview)} />
    </EvidencePageHeader>
    <input ref={input} type="file" className="sr-only" aria-label="上传音频检测原件" accept=".wav,.flac,.mp3,.m4a,.ogg,.webm,.mp4" onChange={(event) => { choose(event.target.files?.[0]); event.target.value = ""; }} />
    {error && <ErrorState message={error} />}

    <div className="ev-board">
      {!preview && !busy && !run ? <>
        <div className="grid" {...drop.handlers}>
          <EvidenceDrop title="上传录音或含音轨的视频" dragging={drop.dragging} onPick={() => input.current?.click()} art={<WaveArt />}
            hint={<>WAV / FLAC / MP3 / M4A / OGG / WebM / MP4，最大 50 MB，最长 {status ? status.max_seconds / 60 : 5} 分钟</>} />
        </div>
        <AudioDemoShelf active={sample?.id} disabled={busy || !installed} onAnalyze={(next) => void analyze(next)} />
      </> : <>
        {busy ? <ProcessingStatus active progress={progress} kind="audio">
          <button type="button" className="btn" onClick={() => controller.current?.abort()}><Square />停止等待</button>
        </ProcessingStatus> : run ? <aside key={run.id} className="ev-side" data-tone={bandTone(summary?.band)} aria-label="音频检测报告" data-result-ready={Boolean(summary)}>
          <h2>{summary?.band === "high" ? "检出 AI 语音线索" : summary?.band === "low" ? "未检出 AI 语音线索" : summary?.band === "uncertain" ? "需要复核" : summary?.title || (run.state === "failed" ? "本次未生成检测结论" : run.state === "running" ? "正在检测" : "待检测")}</h2>
          {summary ? <>
            <p className="ev-score"><b>{summary.median === null ? "—" : summary.median.toFixed(3)}</b><span>中位分数</span></p>
            <div className="grid gap-2.5">
              <div className="ev-mix" role="img" aria-label={`高分 ${summary.high}，待复核 ${summary.uncertain}，低分 ${summary.low}，排除 ${summary.excluded || 0}`}>
                {([["miss", summary.high], ["near", summary.uncertain], ["ok", summary.low], ["none", summary.excluded || 0]] as const).map(([tone, count]) => count > 0 && <i key={tone} data-tone={tone} style={{ "--g": count } as React.CSSProperties} />)}
              </div>
              <div className="ev-keys"><span>高分 <b>{summary.high}</b></span><span>待复核 <b>{summary.uncertain}</b></span><span>低分 <b>{summary.low}</b></span><span>排除 <b>{summary.excluded || 0}</b></span></div>
            </div>
            <dl className="ev-facts"><div><dt>检测窗口</dt><dd>{segments.length}</dd></div><div><dt>有效覆盖</dt><dd>{Math.round((summary.coverage || 0) * 100)}<small>%</small></dd></div></dl>
          </> : <p>{run.error}</p>}
          <details className="ev-more push"><summary>原件与结果完整性</summary><dl className="ev-dl"><dt>原件 SHA-256</dt><dd><code>{run.source_sha256}</code></dd><dt>结果 SHA-256</dt><dd><code>{run.result_sha256}</code></dd><dt>模型版本</dt><dd>{run.model?.revision}</dd><dt>检测时间</dt><dd>{new Date(run.created).toLocaleString("zh-CN")}</dd></dl></details>
        </aside> : <aside className="ev-side" aria-label="音频检测报告">
          <h2>{file?.name}</h2>
          <p>{((file?.size || 0) / 1024 / 1024).toFixed(2)} MB{length > 0 && ` · ${seconds(length)}`}</p>
          <button type="button" className="button-primary push" disabled={!file || !installed} onClick={() => void analyze()}><AudioLines />开始本地检测</button>
        </aside>}

        <section className="ev-stage audio-stage" {...drop.handlers} data-dragging={drop.dragging} aria-label="待检录音">
          <FileDropOverlay visible={drop.dragging} />
          <header className="ev-head"><div><h2 title={run?.filename || file?.name}>{run?.filename || file?.name || sample?.title || "正在读取"}</h2></div>
            {sample && <div className="ev-tools"><a className="btn sm" href={sample.path} download>原始录音</a><a className="btn sm quiet" href={sample.source} target="_blank" rel="noreferrer">来源<ExternalLink /></a></div>}
          </header>
          <audio ref={audio} src={preview || undefined} preload="metadata" aria-label="待检录音播放器" onLoadedMetadata={(event) => setLength(Number.isFinite(event.currentTarget.duration) ? event.currentTarget.duration : 0)}
            onTimeUpdate={(event) => setPosition(event.currentTarget.currentTime)} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} />
          <div className="wave" data-flat={!peaks} data-busy={busy}>
            <div className="wave-bars" aria-hidden="true">{Array.from({ length: BARS }, (_, bar) => <i key={bar} data-tone={barTone(bar)}
              data-on={Boolean(chosen && total && (bar + .5) / BARS * total >= chosen.start && (bar + .5) / BARS * total <= chosen.end)} data-dim={Boolean(chosen)}
              style={{ "--h": peaks ? Math.max(.03, peaks[bar]) : .03, "--i": bar } as React.CSSProperties} />)}</div>
            {total > 0 && <i className="wave-head" aria-hidden="true" style={{ left: `${Math.min(1, position / total) * 100}%` }} />}
            <input type="range" min={0} max={total || 1} step={.01} value={Math.min(position, total || 1)} disabled={!preview || !total} aria-label="播放位置" aria-valuetext={seconds(position)}
              onChange={(event) => { const time = Number(event.target.value); setPosition(time); if (audio.current) audio.current.currentTime = time; }} />
          </div>
          <div className="wave-ctl">
            <button type="button" className="wave-play" disabled={!preview} aria-label={playing ? "暂停录音" : "播放录音"} onClick={() => playing ? audio.current?.pause() : playFrom()}>{playing ? <Pause /> : <Play />}</button>
            <span><b>{seconds(position)}</b> / {seconds(total)}</span>
            {segments.length > 0 && <div className="ev-keys"><span><Pip tone="miss" />高分 ≥ 0.8</span><span><Pip tone="near" />待复核</span><span><Pip tone="ok" />低分 ≤ 0.2</span><span><Pip tone="none" />已排除</span></div>}
          </div>
          {segments.length > 0 ? <div className="audio-lane">
            <div className="audio-cols" role="group" aria-label="分段检测线索">{segments.map((segment, index) => <button type="button" key={index} data-tone={bandTone(segment.band)} aria-pressed={selectedSegment === index}
              aria-label={`${seconds(segment.start)} – ${seconds(segment.end)}，${segment.score === null ? "无法检测" : segment.score.toFixed(3)}`}
              style={{ "--h": segment.score ?? 0, "--i": index } as React.CSSProperties} onClick={() => { setSelectedSegment(index); playFrom(segment.start); }}>
              <span><b>{segment.score === null ? "—" : segment.score.toFixed(2)}</b><i /></span><small>{seconds(segment.start)}</small>
            </button>)}</div>
            <p className="audio-read" role="status">{chosen ? <><b>{seconds(chosen.start)} – {seconds(chosen.end)}</b><span>{chosen.excluded_reason || (chosen.band === "high" ? "合成线索较强" : chosen.band === "low" ? "未见稳定信号" : "信号不足")}</span><span>语音 {Math.round(chosen.speech_fraction * 100)}%</span><span>{chosen.rms_dbfs} dBFS</span>{chosen.repeated_padding && <span>短片段重复补齐</span>}</> : "点一段，从那里开始听"}</p>
          </div> : busy ? <div className="audio-lane"><div className="audio-cols is-wait" aria-hidden="true">{Array.from({ length: progress?.total && progress.total <= 40 ? progress.total : 12 }, (_, index) => <button type="button" tabIndex={-1} key={index} disabled style={{ "--h": .35, "--i": index } as React.CSSProperties}><span><i /></span></button>)}</div></div> : null}
        </section>
      </>}
    </div>
    {run && !busy && <section className="ev-records" aria-label="导出与复核"><ForensicReview key={run.id} run={run} onChange={(updated) => setRun((current) => current?.id === updated.id ? updated : current)} /></section>}
    {(preview || busy || run) && <AudioDemoShelf active={sample?.id} disabled={busy || !installed} onAnalyze={(next) => void analyze(next)} />}
    <ForensicRecords kind="audio" disabled={busy} refreshKey={refreshKey} onOpen={async (result) => {
      const current = ++selection.current;
      setError(""); setRun(result); setSample(null); setFile(null); setSelectedSegment(-1);
      URL.revokeObjectURL(previewUrl.current); previewUrl.current = ""; setPreview(""); setPeaks(null); setPosition(0); setLength(0); setPlaying(false);
      try { const blob = await forensicFile(result.id, "original"); if (active.current && current === selection.current) { setAudio(blob); setFile(new File([blob], result.filename, { type: blob.type })); } }
      catch (cause) { if (active.current && current === selection.current) setError(cause instanceof Error ? cause.message : "原件读取失败"); }
    }} />
  </div>;
}
