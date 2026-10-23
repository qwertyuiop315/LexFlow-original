"use client";

import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Clock3,
  Download,
  FileCheck2,
  FileVideo2,
  Fingerprint,
  Gauge,
  Image as ImageIcon,
  Link2,
  LoaderCircle,
  LockKeyhole,
  Music2,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UploadCloud,
  Waves,
  X,
} from "lucide-react";
import {
  analyzeVideoFiles,
  createSampleVideoReport,
  downloadVideoReportPdf,
  formatFileSize,
  formatVideoTime,
  type VideoComparisonResult,
  type VideoMatchSegment,
  type VideoVerificationReport,
} from "@/lib/video-verification";
import {
  getProjectSamples,
  getVideoProject,
  loadVideoProjectFiles,
  VIDEO_SAMPLE_PROJECTS,
  type VideoProjectId,
} from "@/lib/video-samples";

type FileRole = "source" | "suspect";

const RISK_LABELS = {
  high: "高技术重合",
  medium: "需重点复核",
  low: "低技术重合",
};

const CONFIDENCE_LABELS = {
  high: "证据维度完整",
  medium: "部分维度可用",
  limited: "样本有限",
};

const AI_SIGNAL_LABELS = {
  high: "强 AI 编辑信号",
  medium: "中等 AI 编辑信号",
  low: "低 AI 编辑信号",
};

function acceptedVideos(files: File[]) {
  return files.filter((file) => file.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|avi|mkv)$/i.test(file.name));
}

function mergeFiles(current: File[], incoming: File[]) {
  const seen = new Set(current.map((file) => `${file.name}:${file.size}:${file.lastModified}`));
  return [...current, ...acceptedVideos(incoming).filter((file) => {
    const key = `${file.name}:${file.size}:${file.lastModified}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  })];
}

function scoreLabel(value: number) {
  return `${Math.round(value * 100)}%`;
}

function FileDropzone({
  role,
  files,
  onFiles,
  onRemove,
}: {
  role: FileRole;
  files: File[];
  onFiles: (files: File[]) => void;
  onRemove: (index: number) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const source = role === "source";

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    onFiles(Array.from(event.dataTransfer.files));
  }

  return (
    <section className={`video-drop-column ${source ? "video-drop-source" : "video-drop-suspect"}`}>
      <div className="video-drop-heading">
        <span className="video-drop-index">{source ? "A" : "B"}</span>
        <div>
          <h2>{source ? "原始权利视频" : "涉案待核视频"}</h2>

        </div>
        <span>{files.length} 个文件</span>
      </div>
      <div
        className={`video-drop-target ${dragging ? "video-drop-target-active" : ""}`}
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          type="file"
          accept="video/*,.mp4,.mov,.m4v,.webm,.avi,.mkv"
          multiple
          onChange={(event) => {
            onFiles(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        <button type="button" onClick={() => inputRef.current?.click()}>
          <UploadCloud size={23} />
          <strong>{files.length ? "继续添加视频" : "选择或拖入视频"}</strong>
          <span>可批量选择</span>
        </button>
      </div>
      <div className="video-file-list">
        {files.map((file, index) => (
          <div className="video-file-row" key={`${file.name}:${file.size}:${file.lastModified}`}>
            <span className="video-file-icon"><FileVideo2 size={16} /></span>
            <span className="video-file-copy">
              <strong>{file.name}</strong>
              <small>{formatFileSize(file.size)} · {file.type || "待识别格式"}</small>
            </span>
            <button type="button" aria-label={`移除${file.name}`} title="移除文件" onClick={() => onRemove(index)}><X size={14} /></button>
          </div>
        ))}
        {!files.length && (
          <div className="video-file-empty"><FileCheck2 size={15} />等待添加{source ? "原始" : "涉案"}视频</div>
        )}
      </div>
    </section>
  );
}

function ScoreGauge({ result }: { result: VideoComparisonResult }) {
  const circumference = 2 * Math.PI * 48;
  const offset = circumference * (1 - result.overallScore);
  return (
    <div className={`verification-score verification-score-${result.riskBand}`}>
      <svg viewBox="0 0 120 120" role="img" aria-label={`综合技术重合度${scoreLabel(result.overallScore)}`}>
        <circle className="verification-score-track" cx="60" cy="60" r="48" />
        <circle
          className="verification-score-value"
          cx="60"
          cy="60"
          r="48"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
        />
      </svg>
      <div><strong>{scoreLabel(result.overallScore)}</strong><span>综合技术重合度</span></div>
    </div>
  );
}

function SegmentVisual({ segment, side }: { segment: VideoMatchSegment; side: "source" | "suspect" }) {
  const thumbnail = side === "source" ? segment.sourceThumbnail : segment.suspectThumbnail;
  if (thumbnail) {
    return (
      <div className="segment-frame">
        {/* The image is generated from the user's local video frame. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={thumbnail} alt={`${side === "source" ? "原片" : "涉案视频"}相似帧`} />
        <span>{side === "source" ? formatVideoTime(segment.sourceStart) : formatVideoTime(segment.suspectStart)}</span>
      </div>
    );
  }
  const signature = Math.round(segment.visualSimilarity * 100);
  return (
    <div className={`segment-frame segment-signature segment-signature-${side}`} aria-label={`${side === "source" ? "原片" : "涉案"}画面技术特征`}>
      <div style={{ "--signature": `${signature}%` } as React.CSSProperties}>
        {Array.from({ length: 12 }, (_, index) => <i key={index} style={{ "--bar": `${24 + ((index * 17 + signature) % 68)}%` } as React.CSSProperties} />)}
      </div>
      <span>{side === "source" ? formatVideoTime(segment.sourceStart) : formatVideoTime(segment.suspectStart)}</span>
    </div>
  );
}

function SynchronizedVideoEvidence({
  result,
  segment,
}: {
  result: VideoComparisonResult;
  segment: VideoMatchSegment;
}) {
  const sourceRef = useRef<HTMLVideoElement>(null);
  const suspectRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const playable = Boolean(result.source.sourceUrl && result.suspect.sourceUrl);

  useEffect(() => {
    if (!playable) return;
    const source = sourceRef.current;
    const suspect = suspectRef.current;
    if (!source || !suspect) return;
    source.pause();
    suspect.pause();
    source.currentTime = segment.sourceStart;
    suspect.currentTime = segment.suspectStart;
    setPlaying(false);
  }, [playable, segment.id, segment.sourceStart, segment.suspectStart]);

  if (!playable) return null;

  async function togglePlayback() {
    const source = sourceRef.current;
    const suspect = suspectRef.current;
    if (!source || !suspect) return;
    if (playing) {
      source.pause();
      suspect.pause();
      setPlaying(false);
      return;
    }
    source.currentTime = segment.sourceStart;
    suspect.currentTime = segment.suspectStart;
    source.muted = true;
    suspect.muted = false;
    await Promise.all([source.play(), suspect.play()]);
    setPlaying(true);
  }

  function maintainSync() {
    const source = sourceRef.current;
    const suspect = suspectRef.current;
    if (!source || !suspect || !playing) return;
    const sourceOffset = source.currentTime - segment.sourceStart;
    const suspectOffset = suspect.currentTime - segment.suspectStart;
    if (Math.abs(sourceOffset - suspectOffset) > .18) {
      suspect.currentTime = segment.suspectStart + sourceOffset;
    }
    if (source.currentTime >= segment.sourceEnd || suspect.currentTime >= segment.suspectEnd) {
      source.pause();
      suspect.pause();
      setPlaying(false);
    }
  }

  return (
    <div className="segment-video-compare">
      <div className="segment-video-cell">
        <span><b>A</b>基准母片 · {formatVideoTime(segment.sourceStart)}</span>
        <video
          key={result.source.sourceUrl}
          ref={sourceRef}
          src={result.source.sourceUrl}
          controls
          muted
          playsInline
          preload="metadata"
          aria-label={`${result.source.name}基准母片`}
          onTimeUpdate={maintainSync}
        />
      </div>
      <div className="segment-video-bridge">
        <button type="button" onClick={togglePlayback} aria-label={playing ? "暂停双视频片段" : "同步播放双视频片段"}>
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <strong>{scoreLabel(segment.visualSimilarity)}</strong>
        <span>同步对齐</span>
      </div>
      <div className="segment-video-cell segment-video-cell-suspect">
        <span><b>B</b>待核传播版本 · {formatVideoTime(segment.suspectStart)}</span>
        <video
          key={result.suspect.sourceUrl}
          ref={suspectRef}
          src={result.suspect.sourceUrl}
          controls
          playsInline
          preload="metadata"
          aria-label={`${result.suspect.name}待核传播版本`}
          onPause={() => setPlaying(false)}
        />
      </div>
    </div>
  );
}

function ComparisonResult({
  result,
  selectedSegment,
  onSelectSegment,
}: {
  result: VideoComparisonResult;
  selectedSegment: string;
  onSelectSegment: (id: string) => void;
}) {
  const active = result.segments.find((item) => item.id === selectedSegment) ?? result.segments[0];
  return (
    <div className="verification-result">
      <div className="verification-summary">
        <ScoreGauge result={result} />
        <div className="verification-verdict">
          <span className={`risk-band risk-band-${result.riskBand}`}><Gauge size={14} />{RISK_LABELS[result.riskBand]}</span>
          <h2>{result.suspect.name}</h2>
          <p>最佳对应原片：<strong>{result.source.name}</strong></p>
          <div className="verification-confidence"><ShieldCheck size={14} />{CONFIDENCE_LABELS[result.confidence]} · {result.segments.length} 段连续相似片段</div>
          <div className={`ai-signal-band ai-signal-band-${result.aiSignalBand}`}>
            <Fingerprint size={13} />{AI_SIGNAL_LABELS[result.aiSignalBand]} · {scoreLabel(result.aiSignalScore)}
          </div>
        </div>
        <div className="verification-dimension-grid">
          <div><ImageIcon size={15} /><span>画面</span><strong>{scoreLabel(result.visualScore)}</strong></div>
          <div><Music2 size={15} /><span>声音</span><strong>{result.audioScore === null ? "不可用" : scoreLabel(result.audioScore)}</strong></div>
          <div><Clock3 size={15} /><span>时序</span><strong>{scoreLabel(result.temporalScore)}</strong></div>
          <div><Fingerprint size={15} /><span>AI 信号</span><strong>{scoreLabel(result.aiSignalScore)}</strong></div>
        </div>
      </div>

      <div className="segment-workbench">
        <div className="segment-list">
          <div className="segment-list-heading">
            <strong>相似片段</strong>
          </div>
          {result.segments.map((segment, index) => (
            <button
              type="button"
              key={segment.id}
              aria-pressed={segment.id === active?.id}
              onClick={() => onSelectSegment(segment.id)}
            >
              <span className="segment-number">S{String(index + 1).padStart(2, "0")}</span>
              <span>
                <strong>{formatVideoTime(segment.suspectStart)} – {formatVideoTime(segment.suspectEnd)}</strong>
                <small>对应原片 {formatVideoTime(segment.sourceStart)} · {scoreLabel(segment.visualSimilarity)}</small>
              </span>
              <ArrowRight size={14} />
            </button>
          ))}
          {!result.segments.length && (
            <div className="segment-list-empty"><AlertTriangle size={15} />未识别连续高相似片段</div>
          )}
        </div>

        <div className="segment-evidence">
          {active ? (
            <>
              <SynchronizedVideoEvidence result={result} segment={active} />
              <div className="segment-compare">
                <div>
                  <span>原片帧 · {formatVideoTime(active.sourceStart)}</span>
                  <SegmentVisual segment={active} side="source" />
                </div>
                <div className="segment-compare-link"><Link2 size={17} /><strong>{scoreLabel(active.visualSimilarity)}</strong></div>
                <div>
                  <span>涉案帧 · {formatVideoTime(active.suspectStart)}</span>
                  <SegmentVisual segment={active} side="suspect" />
                </div>
              </div>
              <div className="segment-timeline">
                <div>
                  <span>原片</span>
                  <div><i style={{ left: `${Math.min(90, active.sourceStart / Math.max(result.source.duration, 1) * 100)}%`, width: `${Math.max(4, (active.sourceEnd - active.sourceStart) / Math.max(result.source.duration, 1) * 100)}%` }} /></div>
                  <small>{formatVideoTime(active.sourceStart)} – {formatVideoTime(active.sourceEnd)}</small>
                </div>
                <div>
                  <span>涉案</span>
                  <div><i style={{ left: `${Math.min(90, active.suspectStart / Math.max(result.suspect.duration, 1) * 100)}%`, width: `${Math.max(4, (active.suspectEnd - active.suspectStart) / Math.max(result.suspect.duration, 1) * 100)}%` }} /></div>
                  <small>{formatVideoTime(active.suspectStart)} – {formatVideoTime(active.suspectEnd)}</small>
                </div>
              </div>
              <div className="segment-features">
                {active.transformHints.map((hint) => <span key={hint}><Check size={12} />{hint}</span>)}
                <span><Waves size={12} />时序连续性 {scoreLabel(active.continuity)}</span>
              </div>
            </>
          ) : (
            <div className="segment-evidence-empty"><Activity size={22} /><span>当前结果没有可固化的连续片段</span></div>
          )}
        </div>
      </div>

      <div className="verification-objective-findings">
        <section>
          <h3><Fingerprint size={15} />客观技术特征</h3>
          {result.objectiveFindings.map((item) => <p key={item}><CheckCircle2 size={13} />{item}</p>)}
          {result.aiSignals.map((item) => <p key={`ai-${item}`}><Fingerprint size={13} />{item}</p>)}
        </section>
        <section>
          <h3><FileCheck2 size={15} />文件完整性</h3>
          <p><span>原片</span><code>{result.source.integrityHash}</code></p>
          <p><span>涉案</span><code>{result.suspect.integrityHash}</code></p>
        </section>
        {!!result.unavailableEvidence.length && (
          <section className="verification-unavailable">
            <h3><AlertTriangle size={15} />不可用证据</h3>
            {result.unavailableEvidence.map((item) => <p key={item}>{item}</p>)}
          </section>
        )}
      </div>
    </div>
  );
}

export function VideoVerificationWorkbench({ embedded = false }: { embedded?: boolean }) {
  const [activeProjectId, setActiveProjectId] = useState<VideoProjectId>("short-drama-piracy");
  const [sourceFiles, setSourceFiles] = useState<File[]>([]);
  const [suspectFiles, setSuspectFiles] = useState<File[]>([]);
  const [projectReports, setProjectReports] = useState<Record<VideoProjectId, VideoVerificationReport>>(() => ({
    "short-drama-piracy": createSampleVideoReport("short-drama-piracy"),
    "rights-transform": createSampleVideoReport("rights-transform"),
    "ai-edit-trace": createSampleVideoReport("ai-edit-trace"),
    "distribution-chain": createSampleVideoReport("distribution-chain"),
  }));
  const [selectedResultId, setSelectedResultId] = useState("chug-short-1m");
  const [selectedSegmentId, setSelectedSegmentId] = useState("chug-short-1m-segment");
  const [compareFocus, setCompareFocus] = useState<"copyright" | "ai">("copyright");
  const [analyzing, setAnalyzing] = useState(false);
  const [progress, setProgress] = useState(0);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");
  const [pdfBusy, setPdfBusy] = useState(false);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [sampleReady, setSampleReady] = useState(false);
  const report = projectReports[activeProjectId];
  const activeProject = getVideoProject(activeProjectId);
  const activeSamples = getProjectSamples(activeProjectId);

  const selectedResult = useMemo(
    () => report.results.find((item) => item.id === selectedResultId) ?? report.results[0],
    [report, selectedResultId],
  );
  const allSegments = report.results.reduce((sum, item) => sum + item.segments.length, 0);
  const highRiskCount = report.results.filter((item) => item.riskBand === "high").length;
  const sortedResults = useMemo(
    () => [...report.results].sort((left, right) => (
      compareFocus === "ai"
        ? right.aiSignalScore - left.aiSignalScore
        : right.overallScore - left.overallScore
    )),
    [compareFocus, report.results],
  );

  useEffect(() => {
    void loadSampleFiles(activeProjectId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeProjectId]);

  function addFiles(role: FileRole, files: File[]) {
    if (role === "source") setSourceFiles((current) => mergeFiles(current, files));
    else setSuspectFiles((current) => mergeFiles(current, files));
  }

  async function analyzeFiles(sources: File[], suspects: File[]) {
    setError("");
    setAnalyzing(true);
    setProgress(0);
    setStage("准备本地分析环境");
    try {
      const nextReport = await analyzeVideoFiles(sources, suspects, (value, detail) => {
        setProgress(value);
        setStage(detail);
      });
      setProjectReports((current) => ({ ...current, [activeProjectId]: nextReport }));
      setSelectedResultId(nextReport.results[0]?.id ?? "");
      setSelectedSegmentId(nextReport.results[0]?.segments[0]?.id ?? "");
    } catch (analysisError) {
      setError(analysisError instanceof Error ? analysisError.message : "视频核验失败，请检查文件格式后重试。");
    } finally {
      setAnalyzing(false);
    }
  }

  async function runAnalysis() {
    await analyzeFiles(sourceFiles, suspectFiles);
  }

  async function loadSampleFiles(projectId: VideoProjectId = activeProjectId) {
    setSampleLoading(true);
    setSampleReady(false);
    setError("");
    try {
      const files = await loadVideoProjectFiles(projectId);
      setSourceFiles(files.sources);
      setSuspectFiles(files.suspects);
      setSampleReady(true);
    } catch (sampleError) {
      setError(sampleError instanceof Error ? sampleError.message : "典型样本载入失败。");
      setSampleReady(false);
    } finally {
      setSampleLoading(false);
    }
  }

  function selectProject(projectId: VideoProjectId) {
    if (analyzing || projectId === activeProjectId) return;
    const nextReport = projectReports[projectId];
    setActiveProjectId(projectId);
    setSelectedResultId(nextReport.results[0]?.id ?? "");
    setSelectedSegmentId(nextReport.results[0]?.segments[0]?.id ?? "");
  }

  async function downloadReport() {
    setPdfBusy(true);
    setError("");
    try {
      await downloadVideoReportPdf(report);
    } catch (downloadError) {
      setError(downloadError instanceof Error ? downloadError.message : "PDF 报告生成失败。");
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className={`video-verification-page ${embedded ? "video-verification-embedded" : ""}`}>
      {!embedded && <header className="flagship-heading video-flagship-heading">
        <div className="flagship-heading-copy">
          <h1>视频核验</h1>

        </div>
        <div className="video-heading-actions">
          <button type="button" className="button-secondary" onClick={() => void loadSampleFiles()} disabled={sampleLoading}>
            {sampleLoading ? <LoaderCircle className="spin" size={15} /> : <RefreshCw size={15} />}
            {sampleLoading ? "载入中" : "重载典型样本"}
          </button>
          <button type="button" className="button-primary" onClick={downloadReport} disabled={pdfBusy || !report.results.length}>
            {pdfBusy ? <LoaderCircle className="spin" size={15} /> : <Download size={15} />}
            {pdfBusy ? "生成中" : "下载 PDF 报告"}
          </button>
        </div>
      </header>}

      <div className="video-privacy-bar">
        <LockKeyhole size={15} />
        <span><strong>本地处理</strong> 视频不上传。</span>
      </div>

      <section className="video-project-switcher" aria-label="视频核验项目组">
        <div className="video-project-switcher-heading">
          <strong>核验项目组</strong>
        </div>
        <div className="video-project-tabs" role="tablist" aria-label="切换视频核验项目">
          {VIDEO_SAMPLE_PROJECTS.map((project) => {
            const projectReport = projectReports[project.id];
            const copyrightPeak = Math.max(...projectReport.results.map((item) => item.overallScore), 0);
            const aiPeak = Math.max(...projectReport.results.map((item) => item.aiSignalScore), 0);
            return (
              <button
                type="button"
                role="tab"
                key={project.id}
                aria-selected={project.id === activeProjectId}
                disabled={analyzing}
                onClick={() => selectProject(project.id)}
              >
                <span>{project.index}</span>
                <div><strong>{project.title}</strong><small>{project.focus}</small></div>
                <div className="video-project-tab-metrics">
                  <span>重合 {scoreLabel(copyrightPeak)}</span>
                  <span>AI {scoreLabel(aiPeak)}</span>
                </div>
              </button>
            );
          })}
        </div>
      </section>

      <section className="typical-video-library">
        <div className="typical-video-library-heading">
          <div><h2>{activeProject.title}</h2></div>

          <span data-ready={sampleReady}>
            {sampleLoading ? "正在载入" : sampleReady ? `${activeSamples.length} 个文件就绪` : "样本待恢复"}
          </span>
        </div>
        <div className="typical-video-grid">
          {activeSamples.map((sample) => (
            <article key={sample.id} data-expectation={sample.expected}>
              <div className="typical-video-preview">
                <video
                  src={sample.path}
                  muted
                  loop
                  playsInline
                  preload="metadata"
                  aria-label={`${sample.title}预览`}
                  onMouseEnter={(event) => { void event.currentTarget.play(); }}
                  onMouseLeave={(event) => { event.currentTarget.pause(); event.currentTarget.currentTime = 0; }}
                />
                <span>{sample.role === "source" ? "原片" : sample.expected === "control" ? "对照" : "涉案"}</span>
              </div>
              <div>
                <small>{sample.repository} · {sample.pattern}</small>
                <strong>{sample.title}</strong>

                <span className="typical-video-provenance">
                  <code>SHA {sample.sha256.slice(0, 10)}…</code>
                  <a href={sample.sourceUrl} target="_blank" rel="noreferrer">GitHub 来源</a>
                </span>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="video-intake">
        <div className="video-intake-heading">
          <div><h2>{activeProject.shortTitle}文件组</h2></div>

        </div>
        <div className="video-drop-grid">
          <FileDropzone
            role="source"
            files={sourceFiles}
            onFiles={(files) => addFiles("source", files)}
            onRemove={(index) => setSourceFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))}
          />
          <FileDropzone
            role="suspect"
            files={suspectFiles}
            onFiles={(files) => addFiles("suspect", files)}
            onRemove={(index) => setSuspectFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))}
          />
        </div>
        <div className="video-intake-footer">
          <div>
            <span><ShieldCheck size={14} />仅呈现技术信号</span>
          </div>
          <button
            type="button"
            className="video-analyze-button"
            disabled={analyzing || !sourceFiles.length || !suspectFiles.length}
            onClick={runAnalysis}
          >
            {analyzing ? <LoaderCircle className="spin" size={17} /> : <Play size={17} />}
            {analyzing ? "正在核验" : "开始核验"}
          </button>
        </div>
      </section>

      {analyzing && (
        <section className="video-analysis-progress" aria-live="polite">
          <div className="analysis-radar"><Fingerprint size={24} /><span /></div>
          <div>
            <h2>{stage}</h2>
            <div className="analysis-progress-track"><i style={{ width: `${Math.round(progress * 100)}%` }} /></div>
            <p>{Math.round(progress * 100)}%</p>
          </div>
        </section>
      )}

      {error && (
        <div className="flagship-error" role="alert">
          <span>{error}</span>
          <button type="button" onClick={() => setError("")}><Trash2 size={14} />关闭</button>
        </div>
      )}

      <section className="verification-report-shell">
        <div className="verification-report-heading">
          <div>
            <h2>{activeProject.title}结果</h2>
            <p>{report.id}</p>
          </div>
          <div className="report-metric-row">
            <div><strong>{report.results.length}</strong><span>比对结果</span></div>
            <div><strong>{allSegments}</strong><span>相似片段</span></div>
            <div><strong>{highRiskCount}</strong><span>高重合项</span></div>
          </div>
        </div>

        <div className="result-comparison-panel">
          <div className="result-comparison-heading">
            <div><strong>直接比较</strong></div>
            <div className="result-focus-toggle">
              <button type="button" aria-pressed={compareFocus === "copyright"} onClick={() => setCompareFocus("copyright")}>侵权重合</button>
              <button type="button" aria-pressed={compareFocus === "ai"} onClick={() => setCompareFocus("ai")}>AI 成分</button>
            </div>
          </div>
          <div className="result-comparison-list">
            {sortedResults.map((item, index) => (
              <button
                type="button"
                key={item.id}
                aria-pressed={item.id === selectedResult?.id}
                onClick={() => {
                  setSelectedResultId(item.id);
                  setSelectedSegmentId(item.segments[0]?.id ?? "");
                }}
              >
                <span>{String(index + 1).padStart(2, "0")}</span>
                <strong>{item.suspect.name}</strong>
                <div><small>重合</small><i><b style={{ width: scoreLabel(item.overallScore) }} /></i><em>{scoreLabel(item.overallScore)}</em></div>
                <div><small>AI</small><i><b style={{ width: scoreLabel(item.aiSignalScore) }} /></i><em>{scoreLabel(item.aiSignalScore)}</em></div>
                <div className="result-mini-dimensions">
                  <small>画 {scoreLabel(item.visualScore)}</small>
                  <small>声 {item.audioScore === null ? "—" : scoreLabel(item.audioScore)}</small>
                  <small>序 {scoreLabel(item.temporalScore)}</small>
                </div>
              </button>
            ))}
          </div>
        </div>

        {report.results.length > 1 && (
          <div className="result-tabs" role="tablist" aria-label="涉案视频比对结果">
            {report.results.map((item, index) => (
              <button
                type="button"
                role="tab"
                aria-selected={item.id === selectedResult?.id}
                key={item.id}
                onClick={() => {
                  setSelectedResultId(item.id);
                  setSelectedSegmentId(item.segments[0]?.id ?? "");
                }}
              >
                <span>{String(index + 1).padStart(2, "0")}</span>{item.suspect.name}
              </button>
            ))}
          </div>
        )}

        {selectedResult ? (
          <ComparisonResult result={selectedResult} selectedSegment={selectedSegmentId} onSelectSegment={setSelectedSegmentId} />
        ) : (
          <div className="verification-empty-report"><Fingerprint size={25} /><strong>暂无核验结果</strong><span>请添加原片与待核视频</span></div>
        )}
      </section>

      <section className="verification-report-action">
        <div>
          <h2>技术核验报告</h2>

        </div>
        <button type="button" onClick={downloadReport} disabled={pdfBusy || !report.results.length}>
          {pdfBusy ? <LoaderCircle className="spin" size={18} /> : <Download size={18} />}
          <span><strong>{pdfBusy ? "正在生成报告" : "下载综合 PDF"}</strong></span>
        </button>
      </section>


    </div>
  );
}
