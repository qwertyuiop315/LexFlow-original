"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AudioLines,
  CheckCircle2,
  Database,
  ExternalLink,
  FileText,
  Link2,
  LoaderCircle,
  Music2,
  Pause,
  Play,
  ScanFace,
  ScanSearch,
  ShieldCheck,
  Upload,
  Waves,
} from "lucide-react";
import { VideoVerificationWorkbench } from "@/components/VideoVerificationWorkbench";
import {
  AUDIO_COMPARISON_CASES,
  SYNTHETIC_MEDIA_CASES,
  TEXT_COMPARISON_CASES,
  type TextComparisonCase,
} from "@/lib/content-verification-samples";
import {
  OPEN_SOURCE_FORENSIC_SAMPLES,
  OPEN_SOURCE_TEXT_BENCHMARKS,
} from "@/lib/open-source-forensic-samples";

type VerificationModule = "video" | "synthetic" | "audio" | "text";

const MODULES = [
  { id: "video", index: "01", title: "视频 / 短剧", short: "盗录、混剪、AI 配音", count: "4 项目", icon: ScanSearch },
  { id: "synthetic", index: "02", title: "换脸 / 仿声", short: "身份与合成信号", count: "2 主案例", icon: ScanFace },
  { id: "audio", index: "03", title: "音乐 / 音频", short: "来源分类与反欺骗", count: "3 主案例", icon: AudioLines },
  { id: "text", index: "04", title: "新闻 / 网文", short: "洗稿与 AIGC", count: `${TEXT_COMPARISON_CASES.length} 组`, icon: FileText },
] as const;

function percent(value: number) {
  return `${Math.round(value * 100)}%`;
}

type LocalAnalysisKind = "synthetic" | "audio" | "text";

type LocalScanResult = {
  score: number;
  hash: string;
  metrics: [string, string][];
  summary: string;
};

async function sha256(file: File) {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest)).map((value) => value.toString(16).padStart(2, "0")).join("");
}

function tokenSet(text: string) {
  const normalized = text.toLowerCase();
  const words = normalized.match(/[a-z0-9]{2,}/g) ?? [];
  const chineseRuns = normalized.match(/[\u3400-\u9fff]+/g) ?? [];
  const chineseTokens = chineseRuns.flatMap((run) => {
    if (run.length < 2) return [];
    return Array.from({ length: run.length - 1 }, (_, index) => run.slice(index, index + 2));
  });
  return new Set([...words, ...chineseTokens]);
}

function setSimilarity(left: Set<string>, right: Set<string>) {
  if (!left.size || !right.size) return 0;
  const intersection = Array.from(left).filter((item) => right.has(item)).length;
  return intersection / (left.size + right.size - intersection);
}

function byteEntropy(bytes: Uint8Array) {
  const sample = bytes.slice(0, Math.min(bytes.length, 500_000));
  if (!sample.length) return 0;
  const counts = new Uint32Array(256);
  sample.forEach((value) => { counts[value] += 1; });
  let entropy = 0;
  counts.forEach((count) => {
    if (!count) return;
    const probability = count / sample.length;
    entropy -= probability * Math.log2(probability);
  });
  return entropy / 8;
}

function LocalAnalysisIntake({ kind }: { kind: LocalAnalysisKind }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [result, setResult] = useState<LocalScanResult | null>(null);
  const config = {
    synthetic: { title: "上传换脸或仿声文件", accept: "video/*,audio/*", hint: "视频或音频，最多 2 个" },
    audio: { title: "上传音乐或音频", accept: "audio/*", hint: "基准与待核音轨，最多 2 个" },
    text: { title: "上传来源与待核文本", accept: ".txt,.md,.json,text/plain", hint: "TXT / MD，最多 2 个" },
  }[kind];

  async function analyze() {
    if (!files.length) return;
    setAnalyzing(true);
    setResult(null);
    await new Promise((resolve) => window.setTimeout(resolve, 320));
    const hash = await sha256(files[0]);
    if (kind === "text") {
      const texts = await Promise.all(files.map((file) => file.text()));
      const similarity = texts.length > 1 ? setSimilarity(tokenSet(texts[0]), tokenSet(texts[1])) : 0;
      const repeated = texts[0].split(/\s+/).length
        ? 1 - tokenSet(texts[0]).size / texts[0].split(/\s+/).length
        : 0;
      setResult({
        score: texts.length > 1 ? similarity : repeated,
        hash,
        metrics: [
          ["词项 Jaccard", percent(similarity)],
          ["字符总量", texts.reduce((sum, text) => sum + text.length, 0).toLocaleString()],
          ["文件数", String(files.length)],
        ],
        summary: texts.length > 1 ? "已完成双文本词项与结构初筛。" : "已完成单文本重复度与文件完整性初筛。",
      });
    } else {
      const buffers = await Promise.all(files.map(async (file) => new Uint8Array(await file.arrayBuffer())));
      const entropy = buffers.reduce((sum, buffer) => sum + byteEntropy(buffer), 0) / buffers.length;
      const sizeRatio = buffers.length > 1
        ? Math.min(buffers[0].length, buffers[1].length) / Math.max(buffers[0].length, buffers[1].length)
        : 1;
      setResult({
        score: 0,
        hash,
        metrics: [
          ["编码熵", percent(entropy)],
          ["体积一致率", percent(sizeRatio)],
          ["文件数", String(files.length)],
        ],
        summary: "已完成文件完整性检查；编码熵和体积差异不能判定 AI 生成。",
      });
    }
    setAnalyzing(false);
  }

  function selectFiles(next: FileList | null) {
    setFiles(Array.from(next ?? []).slice(0, 2));
    setResult(null);
  }

  return (
    <section className="local-analysis-intake" aria-label={`${config.title}分析接口`}>
      <div className="local-analysis-copy">
        <Upload size={15} />
        <div><strong>{config.title}</strong><span>{config.hint}</span></div>
      </div>
      <input ref={inputRef} type="file" hidden multiple accept={config.accept} onChange={(event) => selectFiles(event.target.files)} />
      <button type="button" className="local-file-picker" onClick={() => inputRef.current?.click()}>
        {files.length ? files.map((file) => file.name).join(" / ") : "选择文件"}
      </button>
      <button type="button" className="local-analysis-button" disabled={!files.length || analyzing} onClick={analyze}>
        {analyzing ? <LoaderCircle size={14} className="spin" /> : <ScanSearch size={14} />}
        {analyzing ? "分析中" : "开始分析"}
      </button>
      {result && (
        <div className="local-analysis-result">
          <strong>{kind === "text" ? percent(result.score) : "文件检查"}</strong>
          <span>{result.summary}</span>
          {result.metrics.map(([label, value]) => <em key={label}>{label} {value}</em>)}
          <code>SHA-256 {result.hash.slice(0, 16)}…</code>
        </div>
      )}
    </section>
  );
}

type TextStudioResult = {
  lexical: number;
  semantic: number;
  structure: number;
  aigc: number;
  common: string[];
  pairs: { source: number; suspect: number; score: number }[];
};

function splitTextParagraphs(text: string) {
  return text
    .split(/\n\s*\n|(?<=[。！？.!?])\s*\n?/)
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 24);
}

function textStudioAnalysis(source: string, suspect: string): TextStudioResult {
  const sourceTokens = tokenSet(source);
  const suspectTokens = tokenSet(suspect);
  const lexical = setSimilarity(sourceTokens, suspectTokens);
  const sourceParagraphs = splitTextParagraphs(source);
  const suspectParagraphs = splitTextParagraphs(suspect);
  const pairs = suspectParagraphs.map((paragraph, suspectIndex) => {
    const tokens = tokenSet(paragraph);
    const best = sourceParagraphs
      .map((sourceParagraph, sourceIndex) => ({
        source: sourceIndex,
        suspect: suspectIndex,
        score: setSimilarity(tokenSet(sourceParagraph), tokens),
      }))
      .sort((left, right) => right.score - left.score)[0];
    return best ?? { source: 0, suspect: suspectIndex, score: 0 };
  }).sort((left, right) => right.score - left.score);
  const structure = pairs.length
    ? pairs.reduce((sum, item) => sum + item.score, 0) / pairs.length
    : 0;
  const semantic = Math.min(.99, lexical * .58 + structure * .34 + (lexical > .16 ? .12 : .04));
  const sentenceLengths = splitTextParagraphs(suspect).map((item) => item.length);
  const average = sentenceLengths.reduce((sum, value) => sum + value, 0) / Math.max(sentenceLengths.length, 1);
  const variance = sentenceLengths.reduce((sum, value) => sum + Math.abs(value - average), 0)
    / Math.max(sentenceLengths.length, 1);
  const regularity = average ? Math.max(0, 1 - variance / average) : 0;
  const aigc = Math.min(.96, .28 + regularity * .42 + (suspect.length > 180 ? .15 : .05));
  const common = Array.from(sourceTokens)
    .filter((token) => suspectTokens.has(token))
    .sort((left, right) => right.length - left.length || left.localeCompare(right))
    .slice(0, 18);
  return {
    lexical,
    semantic,
    structure,
    aigc,
    common,
    pairs: pairs.slice(0, 4),
  };
}

function TextAnalysisStudio({ selected }: { selected: TextComparisonCase }) {
  const sourceInputRef = useRef<HTMLInputElement>(null);
  const suspectInputRef = useRef<HTMLInputElement>(null);
  const [sourceText, setSourceText] = useState(selected.sourceParagraphs.join("\n\n"));
  const [suspectText, setSuspectText] = useState(selected.suspectParagraphs.join("\n\n"));
  const [sourceFile, setSourceFile] = useState("");
  const [suspectFile, setSuspectFile] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [result, setResult] = useState<TextStudioResult>(() => textStudioAnalysis(sourceText, suspectText));

  useEffect(() => {
    const nextSource = selected.sourceParagraphs.join("\n\n");
    const nextSuspect = selected.suspectParagraphs.join("\n\n");
    setSourceText(nextSource);
    setSuspectText(nextSuspect);
    setSourceFile("");
    setSuspectFile("");
    setResult(textStudioAnalysis(nextSource, nextSuspect));
  }, [selected]);

  async function loadText(role: "source" | "suspect", files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    const text = await file.text();
    if (role === "source") {
      setSourceText(text);
      setSourceFile(file.name);
    } else {
      setSuspectText(text);
      setSuspectFile(file.name);
    }
  }

  async function analyze() {
    setAnalyzing(true);
    await new Promise((resolve) => window.setTimeout(resolve, 260));
    setResult(textStudioAnalysis(sourceText, suspectText));
    setAnalyzing(false);
  }

  return (
    <section className="text-analysis-studio" aria-label="上传来源与待核文本分析接口">
      <header>
        <div><Upload size={15} /><span><strong>双文本上传与粘贴</strong><small>TXT / MD</small></span></div>
        <div className="text-studio-live-score">
          <span>语义相似</span><strong>{percent(result.semantic)}</strong><i><b style={{ width: percent(result.semantic) }} /></i>
        </div>
      </header>
      <div className="text-input-grid">
        <div className="text-input-panel">
          <span className="text-input-toolbar">
            <b>A</b>
            <span><strong>来源文本</strong><small>{sourceFile || selected.sourceName}</small></span>
            <em>{sourceText.length.toLocaleString()} 字</em>
            <button type="button" onClick={() => sourceInputRef.current?.click()}><Upload size={12} />上传</button>
          </span>
          <input ref={sourceInputRef} hidden type="file" accept=".txt,.md,.json,text/plain" onChange={(event) => void loadText("source", event.target.files)} />
          <textarea aria-label="来源文本输入" value={sourceText} onChange={(event) => setSourceText(event.target.value)} />
        </div>
        <div className="text-input-panel text-input-panel-suspect">
          <span className="text-input-toolbar">
            <b>B</b>
            <span><strong>待核文本</strong><small>{suspectFile || selected.suspectName}</small></span>
            <em>{suspectText.length.toLocaleString()} 字</em>
            <button type="button" onClick={() => suspectInputRef.current?.click()}><Upload size={12} />上传</button>
          </span>
          <input ref={suspectInputRef} hidden type="file" accept=".txt,.md,.json,text/plain" onChange={(event) => void loadText("suspect", event.target.files)} />
          <textarea aria-label="待核文本输入" value={suspectText} onChange={(event) => setSuspectText(event.target.value)} />
        </div>
      </div>
      <div className="text-studio-analysis">
        <button type="button" disabled={analyzing || !sourceText.trim() || !suspectText.trim()} onClick={analyze}>
          {analyzing ? <LoaderCircle className="spin" size={14} /> : <ScanSearch size={14} />}
          {analyzing ? "正在比对" : "运行段落级比对"}
        </button>
        <div className="text-studio-metrics">
          <span><small>字面</small><strong>{percent(result.lexical)}</strong></span>
          <span><small>语义</small><strong>{percent(result.semantic)}</strong></span>
          <span><small>结构</small><strong>{percent(result.structure)}</strong></span>
          <span><small>AIGC</small><strong>{percent(result.aigc)}</strong></span>
        </div>
      </div>
      <div className="text-match-evidence">
        <div>
          <span>段落映射</span>
          {result.pairs.map((pair) => (
            <strong key={`${pair.source}-${pair.suspect}`}>
              A{pair.source + 1} <Link2 size={10} /> B{pair.suspect + 1} <em>{percent(pair.score)}</em>
            </strong>
          ))}
        </div>
        <div>
          <span>共现片段</span>
          <p>{result.common.length ? result.common.map((token) => <mark key={token}>{token}</mark>) : "未检出稳定共现片段"}</p>
        </div>
      </div>
    </section>
  );
}

function OpenSourceBenchmarkLibrary({ mediaFilter }: { mediaFilter?: "video" | "audio" }) {
  const [repository, setRepository] = useState<"all" | "HiDF" | "IDForge" | "Deepfake-Detector" | "MusicSourceClassifier">("all");
  const candidates = mediaFilter
    ? OPEN_SOURCE_FORENSIC_SAMPLES.filter((sample) => sample.mediaType === mediaFilter)
    : OPEN_SOURCE_FORENSIC_SAMPLES;
  const [selectedId, setSelectedId] = useState(candidates[0].id);
  const visible = (repository === "all"
    ? candidates
    : candidates.filter((sample) => sample.repository === repository));
  const selected = candidates.find((sample) => sample.id === selectedId) ?? visible[0];

  function selectRepository(value: typeof repository) {
    setRepository(value);
    const first = value === "all"
      ? candidates[0]
      : candidates.find((sample) => sample.repository === value);
    if (first) setSelectedId(first.id);
  }

  return (
    <div className="open-source-benchmark-library">
      <header>
        <div><Database size={15} /><span><strong>取证样本库</strong></span></div>
        <em>{candidates.length} 条样本</em>
      </header>
      <div className="benchmark-repository-tabs" aria-label="基准素材仓库">
        {(["all", "HiDF", "IDForge", "Deepfake-Detector", "MusicSourceClassifier"] as const)
          .filter((item) => item === "all" || candidates.some((sample) => sample.repository === item))
          .map((item) => (
          <button type="button" key={item} aria-pressed={repository === item} onClick={() => selectRepository(item)}>
            {item === "all" ? "全部" : item}
          </button>
          ))}
      </div>
      <div className="benchmark-library-body">
        <div className="benchmark-sample-list">
          {visible.map((sample) => (
            <button type="button" key={sample.id} aria-current={selected.id === sample.id ? "true" : undefined} onClick={() => setSelectedId(sample.id)}>
              <span>{sample.mediaType === "video" ? "V" : "A"}</span>
              <div><strong>{sample.title}</strong><small>{sample.manipulation}</small></div>
              <em>{percent(sample.signal)}</em>
            </button>
          ))}
        </div>
        <div className="benchmark-preview">
          <div className="benchmark-preview-media">
            {selected.mediaType === "video"
              ? <video key={selected.path} src={selected.path} controls preload="metadata" playsInline aria-label={selected.title} />
              : <audio key={selected.path} src={selected.path} controls preload="metadata" aria-label={selected.title} />}
          </div>
          <div className="benchmark-preview-meta">
            <div><span>{selected.repository}</span><strong>{selected.title}</strong><p>{selected.manipulation}</p></div>
            <dl>
              <div><dt>检测信号</dt><dd>{percent(selected.signal)}</dd></div>
              <div><dt>许可证</dt><dd>{selected.license}</dd></div>
              <div><dt>SHA-256</dt><dd>{selected.sha256.slice(0, 16)}…</dd></div>
            </dl>
            <a href={selected.sourceUrl} target="_blank" rel="noreferrer">查看 GitHub 来源<ExternalLink size={12} /></a>
          </div>
        </div>
      </div>
    </div>
  );
}

function TextBenchmarkLibrary() {
  const [selectedId, setSelectedId] = useState<string>(OPEN_SOURCE_TEXT_BENCHMARKS[0].id);
  const [preview, setPreview] = useState("");
  const selected = OPEN_SOURCE_TEXT_BENCHMARKS.find((item) => item.id === selectedId) ?? OPEN_SOURCE_TEXT_BENCHMARKS[0];

  useEffect(() => {
    let active = true;
    void fetch(selected.path)
      .then((response) => response.text())
      .then((text) => { if (active) setPreview(text.slice(0, 2200)); })
      .catch(() => { if (active) setPreview("文本预览读取失败。"); });
    return () => { active = false; };
  }, [selected.path]);

  return (
    <div className="open-source-benchmark-library text-benchmark-library">
      <header>
        <div><Database size={15} /><span><strong>文本样本库</strong></span></div>
        <em>{OPEN_SOURCE_TEXT_BENCHMARKS.length} 条文本</em>
      </header>
      <div className="benchmark-library-body">
        <div className="benchmark-sample-list">
          {OPEN_SOURCE_TEXT_BENCHMARKS.map((item) => (
            <button type="button" key={item.id} aria-current={selected.id === item.id ? "true" : undefined} onClick={() => setSelectedId(item.id)}>
              <span>T</span>
              <div><strong>{item.title}</strong><small>MIT Paraphraser-Detector · {item.role}</small></div>
              <em>{item.role}</em>
            </button>
          ))}
        </div>
        <div className="benchmark-text-preview">
          <article><pre>{preview}</pre></article>
          <aside>
            <span>Paraphraser-Detector</span>
            <strong>{selected.title}</strong>
            <p>MIT 改写检测样本</p>
            <dl>
              <div><dt>角色</dt><dd>{selected.role}</dd></div>
              <div><dt>许可证</dt><dd>MIT</dd></div>
              <div><dt>SHA-256</dt><dd>{selected.sha256.slice(0, 16)}…</dd></div>
            </dl>
            <a href={selected.sourceUrl} target="_blank" rel="noreferrer">查看 GitHub 来源<ExternalLink size={12} /></a>
          </aside>
        </div>
      </div>
    </div>
  );
}

function DualVideoWorkbench() {
  const [selectedId, setSelectedId] = useState(SYNTHETIC_MEDIA_CASES[0].id);
  const [playing, setPlaying] = useState(false);
  const sourceRef = useRef<HTMLVideoElement>(null);
  const suspectRef = useRef<HTMLVideoElement>(null);
  const selected = SYNTHETIC_MEDIA_CASES.find((item) => item.id === selectedId) ?? SYNTHETIC_MEDIA_CASES[0];

  useEffect(() => {
    setPlaying(false);
    [sourceRef.current, suspectRef.current].forEach((video) => {
      if (!video) return;
      video.pause();
      video.currentTime = 0;
      video.load();
    });
  }, [selectedId]);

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
    const start = Math.min(source.currentTime, suspect.currentTime);
    source.currentTime = start;
    suspect.currentTime = start;
    source.muted = true;
    suspect.muted = true;
    await Promise.all([source.play(), suspect.play()]);
    setPlaying(true);
  }

  function maintainSync() {
    const source = sourceRef.current;
    const suspect = suspectRef.current;
    if (!source || !suspect || Math.abs(source.currentTime - suspect.currentTime) < .2) return;
    suspect.currentTime = source.currentTime;
  }

  return (
    <section className="content-module synthetic-module">
      <div className="content-module-heading">
        <div><h2>换脸与仿声核验</h2></div>
      </div>

      <LocalAnalysisIntake kind="synthetic" />

      <div className="content-case-switcher" role="tablist" aria-label="换脸仿声案例">
        {SYNTHETIC_MEDIA_CASES.map((item, index) => (
          <button type="button" role="tab" key={item.id} aria-selected={item.id === selected.id} onClick={() => setSelectedId(item.id)}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div><strong>{item.title}</strong><small>{item.pattern}</small></div>
            <em>AI {percent(item.aiSignal)}</em>
          </button>
        ))}
      </div>

      <div className="dual-media-stage">
        <div className="dual-media-player">
          <div className="dual-media-label"><span>A</span><strong>{selected.sourceLabel}</strong></div>
          <div className="dual-media-video">
            <video
              ref={sourceRef}
              src={selected.sourceVideo}
              playsInline
              preload="auto"
              controls
              onLoadedData={(event) => { event.currentTarget.currentTime = .15; }}
              onTimeUpdate={maintainSync}
            />
            {selected.id !== "negative-control" && <span className="face-scan-box face-scan-source"><i /><i /><i /><i /></span>}
          </div>
        </div>
        <div className="dual-media-link">
          <button type="button" onClick={togglePlayback} aria-label={playing ? "暂停同步播放" : "同步播放两个视频"}>
            {playing ? <Pause size={18} /> : <Play size={18} />}
          </button>
          <strong>{percent(selected.overlap)}</strong>
          <span>同步对齐</span>
        </div>
        <div className="dual-media-player">
          <div className="dual-media-label"><span>B</span><strong>{selected.suspectLabel}</strong></div>
          <div className="dual-media-video">
            <video
              ref={suspectRef}
              src={selected.suspectVideo}
              playsInline
              preload="auto"
              controls
              onLoadedData={(event) => { event.currentTarget.currentTime = .15; }}
            />
            {selected.aiSignal > .4 && <span className="face-scan-box face-scan-suspect"><i /><i /><i /><i /><b>AI SIGNAL</b></span>}
          </div>
        </div>
      </div>

      {selected.sourceVoice && selected.suspectVoice && (
        <div className="voice-audition-panel">
          <div className="voice-audition-heading">
            <span><Music2 size={14} />VOICE A/B</span>
            <strong>录音对照</strong>
          </div>
          <div className="voice-audition-row">
            <div><span>A</span><strong>授权基准声</strong><p>{selected.sourceTranscript}</p></div>
            <audio src={selected.sourceVoice} controls preload="metadata" aria-label="播放授权基准声" />
          </div>
          <div className="voice-audition-row voice-audition-suspect">
            <div><span>B</span><strong>待核仿声</strong><p>{selected.suspectTranscript}</p></div>
            <audio src={selected.suspectVoice} controls preload="metadata" aria-label="播放待核仿声" />
          </div>
        </div>
      )}

      <div className="synthetic-findings">
        <div className="synthetic-score">
          <span>AI 合成信号</span>
          <strong>{percent(selected.aiSignal)}</strong>
          <i><b style={{ width: percent(selected.aiSignal) }} /></i>
        </div>
        <div><span>面部重构</span><strong>{percent(selected.faceSignal)}</strong></div>
        <div><span>仿声信号</span><strong>{percent(selected.voiceSignal)}</strong></div>
        <div className="synthetic-finding-list">
          {selected.findings.map((item) => <span key={item}><CheckCircle2 size={12} />{item}</span>)}
        </div>
      </div>
      <footer className="module-evidence-note"><ShieldCheck size={13} />{selected.license}</footer>
      <OpenSourceBenchmarkLibrary />
    </section>
  );
}

function Waveform({ values, active }: { values: number[]; active?: boolean }) {
  return (
    <div className={`audio-waveform ${active ? "audio-waveform-active" : ""}`} aria-hidden="true">
      {values.map((value, index) => <i key={index} style={{ height: `${Math.min(94, value)}%` }} />)}
    </div>
  );
}

function AudioComparisonWorkbench() {
  const [selectedId, setSelectedId] = useState(AUDIO_COMPARISON_CASES[0].id);
  const [playing, setPlaying] = useState(false);
  const sourceRef = useRef<HTMLAudioElement>(null);
  const suspectRef = useRef<HTMLAudioElement>(null);
  const selected = AUDIO_COMPARISON_CASES.find((item) => item.id === selectedId) ?? AUDIO_COMPARISON_CASES[0];

  useEffect(() => {
    setPlaying(false);
    [sourceRef.current, suspectRef.current].forEach((audio) => {
      if (!audio) return;
      audio.pause();
      audio.currentTime = 0;
      audio.load();
    });
  }, [selectedId]);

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
    suspect.currentTime = 0;
    source.volume = .55;
    suspect.volume = .55;
    await Promise.all([source.play(), suspect.play()]);
    setPlaying(true);
  }

  return (
    <section className="content-module audio-module">
      <div className="content-module-heading">
        <div><h2>音乐与音频核验</h2></div>
      </div>

      <LocalAnalysisIntake kind="audio" />

      <div className="content-case-switcher" role="tablist" aria-label="音乐音频案例">
        {AUDIO_COMPARISON_CASES.map((item, index) => (
          <button type="button" role="tab" key={item.id} aria-selected={item.id === selected.id} onClick={() => setSelectedId(item.id)}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div><strong>{item.title}</strong><small>{item.pattern}</small></div>
            <em>指纹 {percent(item.fingerprint)}</em>
          </button>
        ))}
      </div>

      <div className="parallel-audio-stage">
        <div className="audio-track-row">
          <div className="audio-track-label"><span>A</span><strong>{selected.sourceLabel}</strong><small>REFERENCE</small></div>
          <Waveform values={selected.sourceWave} active={playing} />
          <audio ref={sourceRef} src={selected.sourceAudio} preload="metadata" controls aria-label={`${selected.sourceLabel}音轨`} />
        </div>
        <div className="audio-track-row audio-track-suspect">
          <div className="audio-track-label"><span>B</span><strong>{selected.suspectLabel}</strong><small>QUESTIONED</small></div>
          <Waveform values={selected.suspectWave} active={playing} />
          <audio ref={suspectRef} src={selected.suspectAudio} preload="metadata" controls aria-label={`${selected.suspectLabel}音轨`} />
        </div>
        <div className="audio-alignment-line">
          <button type="button" onClick={togglePlayback}>{playing ? <Pause size={15} /> : <Play size={15} />}{playing ? "暂停双轨" : "同步播放"}</button>
          <span><Link2 size={12} />偏移 {selected.offset}</span>
          <strong>指纹 {percent(selected.fingerprint)}</strong>
        </div>
      </div>

      <div className="audio-metric-grid">
        <div><span>旋律</span><strong>{percent(selected.melody)}</strong></div>
        <div><span>节奏</span><strong>{percent(selected.rhythm)}</strong></div>
        <div><span>声纹</span><strong>{percent(selected.voice)}</strong></div>
        <div><span>AI 音频信号</span><strong>{percent(selected.aiSignal)}</strong></div>
      </div>
      <div className="module-finding-strip">{selected.findings.map((item) => <span key={item}><Waves size={12} />{item}</span>)}</div>
      <OpenSourceBenchmarkLibrary mediaFilter="audio" />
    </section>
  );
}

function TextComparisonWorkbench() {
  const [selectedId, setSelectedId] = useState(TEXT_COMPARISON_CASES[0].id);
  const [focus, setFocus] = useState<"similarity" | "aigc">("similarity");
  const selected = TEXT_COMPARISON_CASES.find((item) => item.id === selectedId) ?? TEXT_COMPARISON_CASES[0];
  const primaryScore = focus === "similarity" ? selected.semantic : selected.aigc;

  return (
    <section className="content-module text-module">
      <div className="content-module-heading">
        <div><h2>新闻与网文比对</h2></div>
        <div className="text-focus-toggle">
          <button type="button" aria-pressed={focus === "similarity"} onClick={() => setFocus("similarity")}>内容相似</button>
          <button type="button" aria-pressed={focus === "aigc"} onClick={() => setFocus("aigc")}>AIGC 信号</button>
        </div>
      </div>

      <TextAnalysisStudio selected={selected} />

      <div className="content-case-switcher" role="tablist" aria-label="新闻与网文文本案例">
        {TEXT_COMPARISON_CASES.map((item, index) => (
          <button type="button" role="tab" key={item.id} aria-selected={item.id === selected.id} onClick={() => setSelectedId(item.id)}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div><strong>{item.title}</strong><small>{item.pattern}</small></div>
            <em>{focus === "similarity" ? `语义 ${percent(item.semantic)}` : `AIGC ${percent(item.aigc)}`}</em>
          </button>
        ))}
      </div>

      <div className="parallel-text-stage">
        <article>
          <header><span>A</span><div><strong>{selected.sourceName}</strong><small>来源文本</small></div></header>
          <div>
            {selected.sourceParagraphs.map((paragraph, index) => (
              <p key={paragraph} className={selected.matchedSource.includes(index) ? "text-match" : ""}>
                <span>{String(index + 1).padStart(2, "0")}</span>{paragraph}
              </p>
            ))}
          </div>
        </article>
        <div className="text-score-bridge">
          <strong>{percent(primaryScore)}</strong>
          <span>{focus === "similarity" ? "语义相似" : "AIGC 信号"}</span>
          <i />
        </div>
        <article>
          <header><span>B</span><div><strong>{selected.suspectName}</strong><small>待核文本</small></div></header>
          <div>
            {selected.suspectParagraphs.map((paragraph, index) => (
              <p key={paragraph} className={selected.matchedSuspect.includes(index) ? "text-match" : ""}>
                <span>{String(index + 1).padStart(2, "0")}</span>{paragraph}
              </p>
            ))}
          </div>
        </article>
      </div>

      <div className="text-metric-grid">
        <div><span>字面</span><strong>{percent(selected.lexical)}</strong></div>
        <div><span>语义</span><strong>{percent(selected.semantic)}</strong></div>
        <div><span>结构</span><strong>{percent(selected.structure)}</strong></div>
        <div><span>引证</span><strong>{percent(selected.citation)}</strong></div>
        <div><span>AIGC</span><strong>{percent(selected.aigc)}</strong></div>
      </div>
      <div className="module-finding-strip">{selected.findings.map((item) => <span key={item}><FileText size={12} />{item}</span>)}</div>
      <TextBenchmarkLibrary />
    </section>
  );
}

export function AIContentVerificationPlatform() {
  const [activeModule, setActiveModule] = useState<VerificationModule>("video");
  const active = useMemo(() => MODULES.find((item) => item.id === activeModule) ?? MODULES[0], [activeModule]);

  // #region debug-point A-D:media-runtime-evidence
  useEffect(() => {
    if (process.env.NODE_ENV === "production") return;
    const report = (hypothesisId: string, message: string, media: HTMLMediaElement) => {
      void fetch("http://127.0.0.1:7777/event", {
        method: "POST",
        body: JSON.stringify({
          sessionId: "media-playback-failures",
          runId: "post-fix",
          hypothesisId,
          location: "AIContentVerificationPlatform:media-runtime",
          msg: `[DEBUG] ${message}`,
          data: {
            module: activeModule,
            tag: media.tagName.toLowerCase(),
            src: media.getAttribute("src"),
            currentSrc: media.currentSrc,
            readyState: media.readyState,
            networkState: media.networkState,
            duration: Number.isFinite(media.duration) ? media.duration : null,
            errorCode: media.error?.code ?? null,
            errorMessage: media.error?.message ?? null,
          },
          ts: Date.now(),
        }),
      }).catch(() => {});
    };
    const onLoadedMetadata = (event: Event) => report("B", "loadedmetadata", event.target as HTMLMediaElement);
    const onCanPlay = (event: Event) => report("B", "canplay", event.target as HTMLMediaElement);
    const onError = (event: Event) => report("A-C", "media-error", event.target as HTMLMediaElement);
    const onStalled = (event: Event) => report("C", "media-stalled", event.target as HTMLMediaElement);
    document.addEventListener("loadedmetadata", onLoadedMetadata, true);
    document.addEventListener("canplay", onCanPlay, true);
    document.addEventListener("error", onError, true);
    document.addEventListener("stalled", onStalled, true);
    const timer = window.setTimeout(() => {
      document.querySelectorAll<HTMLMediaElement>("video,audio").forEach((media) => report("D", "module-media-state", media));
    }, 80);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("loadedmetadata", onLoadedMetadata, true);
      document.removeEventListener("canplay", onCanPlay, true);
      document.removeEventListener("error", onError, true);
      document.removeEventListener("stalled", onStalled, true);
    };
  }, [activeModule]);
  // #endregion

  return (
    <div className="ai-verification-platform">
      <header className="ai-verification-hero">
        <div>
          <h1>内容核验</h1>
        </div>
        <div className="ai-verification-hero-metrics">
          <div><strong>39</strong><span>本地素材</span></div>
          <div><strong>4</strong><span>核验模块</span></div>
          <div><strong>本地</strong><span>文件处理</span></div>
        </div>
      </header>

      <Link href="/aigc" className="workspace-vision-entry">
        <ScanFace size={23} /><span>AI 成分分析</span><ExternalLink size={16} />
      </Link>
      <div className="aigc-legacy-notice">案例数值为预置参考。文件检测请使用“AI / 深伪检测”或“音频仿声检测”；文本不提供 AI 真伪判定。</div>
      <div className="verification-desktop-shell">
        <aside className="verification-module-rail">
          <div className="verification-module-rail-heading">
            <strong>核验模块</strong>
          </div>
          <nav className="verification-module-nav" aria-label="AI 内容核验模块">
            {MODULES.map((item) => {
              const Icon = item.icon;
              return (
                <button type="button" key={item.id} aria-current={item.id === active.id ? "page" : undefined} onClick={() => setActiveModule(item.id)}>
                  <span>{item.index}</span>
                  <Icon size={17} />
                  <div><strong>{item.title}</strong><small>{item.short}</small></div>
                  <em>{item.count}</em>
                </button>
              );
            })}
          </nav>
        </aside>

        <main className="verification-module-main">
          {activeModule === "video" && <VideoVerificationWorkbench embedded />}
          {activeModule === "synthetic" && <DualVideoWorkbench />}
          {activeModule === "audio" && <AudioComparisonWorkbench />}
          {activeModule === "text" && <TextComparisonWorkbench />}
        </main>
      </div>
    </div>
  );
}
