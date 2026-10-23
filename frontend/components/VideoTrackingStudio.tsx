"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowLeft, ArrowLeftRight, ArrowUpRight, BarChart3, Camera, Check, ChevronRight, CircleStop,
  Cpu, Download, FileText, FileVideo, Focus, Fullscreen, LoaderCircle, Pause, Play,
  ScanFace, Search, ShieldCheck, SlidersHorizontal, Type, Upload, Volume2, VolumeX, X,
} from "lucide-react";
import { API_BASE, apiAccessHeaders } from "@/lib/api";
import {
  canvasBlob, createVisionSession, downloadBlob, drawDetections, percentile, timestamp, trackColor,
  VISION_SAMPLES, visionRequest,
  type Detection, type FrameResult, type VisionMode, type VisionSource, type VisionStatus,
} from "@/lib/local-vision";

type Observation = { time: number; count: number; latency: number; inference: number; detections: Detection[] };
type Evidence = { id: string; url: string; result: FrameResult; blob: Blob };
type Options = { mode: VisionMode; confidence: number; faceConfidence: number; nms: number; fps: number; boxes: boolean; trails: boolean };
type OcrResult = { time: number; text: string; source_sha256: string; processing_ms: number; parsed_json: unknown; terms: { text: string; type: string }[] };
const DEFAULT_OPTIONS: Options = { mode: "combined", confidence: 0.4, faceConfidence: 0.75, nms: 0.4, fps: 8, boxes: true, trails: true };
const LEGAL_TERM_PATTERNS: [RegExp, string][] = [
  [/第[\d一二三四五六七八九十百]+条/g, "法条"],
  [/\d{4}年\d{1,2}月\d{1,2}日/g, "日期"],
  [/[\d,.]+\s*(?:元|万元|亿元)/g, "金额"],
  [/(?:原告|被告|当事人|被害人|犯罪嫌疑人)[：:]?\s*[\u4e00-\u9fff]{2,4}/g, "当事人"],
];

export function VideoTrackingStudio() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const screenRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const sessionRef = useRef<string | null>(null);
  const generation = useRef(0);
  const seeking = useRef(0);
  const sequence = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const runningRef = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const objectUrls = useRef<string[]>([]);
  const sourceFile = useRef<File | null>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  const [source, setSource] = useState<VisionSource>(VISION_SAMPLES[0]);
  const [camera, setCamera] = useState(false);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<VisionStatus | null>(null);
  const [error, setError] = useState("");
  const [options, setOptions] = useState<Options>(DEFAULT_OPTIONS);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  const [result, setResult] = useState<FrameResult | null>(null);
  const [observations, setObservations] = useState<Observation[]>([]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const evidenceRef = useRef(evidence);
  evidenceRef.current = evidence;
  const [preview, setPreview] = useState<Evidence | null>(null);
  const previewClose = useRef<HTMLButtonElement>(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [dimensions, setDimensions] = useState({ width: 16, height: 9 });
  const [targetQuery, setTargetQuery] = useState("");
  const [selectedTarget, setSelectedTarget] = useState("");
  const [skipped, setSkipped] = useState(0);
  const [mediaFailed, setMediaFailed] = useState(false);
  const [sourceHash, setSourceHash] = useState("");
  const [fallback, setFallback] = useState(false);
  const [frameCount, setFrameCount] = useState(0);
  const [sampleQuery, setSampleQuery] = useState("");
  const [ocrResults, setOcrResults] = useState<OcrResult[]>([]);
  const [ocrBusy, setOcrBusy] = useState(false);
  const [ocrError, setOcrError] = useState("");
  const ocrController = useRef<AbortController | null>(null);
  const ocrGeneration = useRef(0);
  const [compareA, setCompareA] = useState<string | null>(null);
  const [compareB, setCompareB] = useState<string | null>(null);
  const [compareAnnotations, setCompareAnnotations] = useState<{ a: string; b: string }>({ a: "", b: "" });
  const playbackPath = fallback && source.previewPath ? source.previewPath : source.path;

  function syncMetadata(video: HTMLVideoElement) {
    if (video.videoWidth && video.videoHeight) {
      setDimensions({ width: video.videoWidth, height: video.videoHeight });
    }
    setDuration(Number.isFinite(video.duration) ? video.duration : 0);
  }

  useEffect(() => {
    const video = videoRef.current;
    if (video && video.readyState >= 1) syncMetadata(video);
  }, [playbackPath, camera]);

  useEffect(() => {
    const video = videoRef.current;
    if (video && !camera && source.previewPath && video.canPlayType('video/mp4; codecs="avc1.42E01E"')) {
      setFallback(true);
    }
  }, [source.id, source.previewPath, camera]);

  function releaseCamera() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  function stop() {
    generation.current += 1;
    runningRef.current = false;
    window.clearTimeout(timer.current);
    controller.current?.abort();
    controller.current = null;
    const id = sessionRef.current;
    sessionRef.current = null;
    if (id) void visionRequest(`/sessions/${id}`, { method: "DELETE" }).catch(() => {});
    videoRef.current?.pause();
    setRunning(false);
    setBusy(false);
  }

  useEffect(() => {
    let active = true;
    const leavePage = () => {
      generation.current += 1;
      const id = sessionRef.current;
      sessionRef.current = null;
      if (id) {
        const url = `${API_BASE}/vision/sessions/${id}/close`;
        const headers = apiAccessHeaders();
        const queued = !Object.keys(headers).length && navigator.sendBeacon?.(url, "");
        if (!queued) void fetch(url, { method: "POST", headers, keepalive: true }).catch(() => {});
      }
      runningRef.current = false;
      window.clearTimeout(timer.current);
      controller.current?.abort();
      ocrGeneration.current++;
      ocrController.current?.abort();
      streamRef.current?.getTracks().forEach((track) => track.stop());
      videoRef.current?.pause();
      if (videoRef.current) videoRef.current.srcObject = null;
      setRunning(false);
      setBusy(false);
      setCamera(false);
    };
    window.addEventListener("pagehide", leavePage);
    visionRequest<VisionStatus>("/status").then((value) => { if (active) setStatus(value); })
      .catch(() => { if (active) setStatus(null); });
    return () => {
      active = false;
      window.removeEventListener("pagehide", leavePage);
      generation.current += 1;
      runningRef.current = false;
      window.clearTimeout(timer.current);
      controller.current?.abort();
      ocrGeneration.current++;
      ocrController.current?.abort();
      if (sessionRef.current) void visionRequest(`/sessions/${sessionRef.current}`, { method: "DELETE" }).catch(() => {});
      streamRef.current?.getTracks().forEach((track) => track.stop());
      objectUrls.current.forEach((url) => URL.revokeObjectURL(url));
      evidenceRef.current.forEach((item) => URL.revokeObjectURL(item.url));
    };
  }, []);

  useEffect(() => {
    if (!preview) return;
    previousFocus.current = document.activeElement as HTMLElement;
    previewClose.current?.focus();
    return () => previousFocus.current?.focus();
  }, [preview]);

  function clearRecords(keepEvidence = false) {
    ocrGeneration.current++;
    ocrController.current?.abort();
    setOcrBusy(false);
    setOcrError("");
    setResult(null);
    setObservations([]);
    setSelectedTarget("");
    setFrameCount(0);
    setSkipped(0);
    setOcrResults([]);
    if (!keepEvidence) {
      evidenceRef.current.forEach((item) => URL.revokeObjectURL(item.url));
      evidenceRef.current = [];
      setEvidence([]);
      setCompareA(null);
      setCompareB(null);
      setCompareAnnotations({ a: "", b: "" });
    }
  }

  function selectSource(next: VisionSource, file: File | null = null) {
    stop();
    releaseCamera();
    clearRecords();
    objectUrls.current.forEach((url) => { if (url !== next.path) URL.revokeObjectURL(url); });
    objectUrls.current = next.path.startsWith("blob:") ? [next.path] : [];
    sourceFile.current = file;
    setCamera(false);
    setFallback(false);
    setSource(next);
    setSourceHash(next.sha256);
    setCurrentTime(0);
    setDuration(0);
    setError("");
    setMediaFailed(false);
  }

  async function upload(file?: File) {
    if (!file) return;
    if (!/\.(mp4|m4v|mov|webm|mkv|avi)$/i.test(file.name)) {
      setError("支持 MP4、WebM、MOV、M4V、MKV 和 AVI。");
      return;
    }
    if (file.size > 200 * 1024 * 1024) {
      setError("单文件上限为 200 MB，请选择较短片段。");
      return;
    }
    const url = URL.createObjectURL(file);
    selectSource({ id: `file-${Date.now()}`, path: url, title: file.name,
                   repository: "本地文件", license: "使用者提供", sha256: "" }, file);
    // Native Web Crypto hashes the original, not the transcoded preview.
    const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    if (sourceFile.current === file) setSourceHash(Array.from(new Uint8Array(digest), (v) => v.toString(16).padStart(2, "0")).join(""));
  }

  async function useCamera() {
    stop();
    releaseCamera();
    clearRecords();
    setError("");
    const version = generation.current;
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("摄像头不可用。请使用 localhost 或 HTTPS，并检查浏览器权限。");
      return;
    }
    setBusy(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 960 }, height: { ideal: 540 }, frameRate: { ideal: 24, max: 30 } }, audio: false });
      if (version !== generation.current) { stream.getTracks().forEach((t) => t.stop()); return; }
      streamRef.current = stream;
      sourceFile.current = null;
      setCamera(true);
      setMediaFailed(false);
      setSourceHash("");
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
    } catch (cause) {
      if (version === generation.current) setError(cause instanceof DOMException && cause.name === "NotAllowedError" ? "摄像头权限未获允许。可以继续使用本地视频。" : "摄像头未连接或正被其他应用占用。");
    } finally { if (version === generation.current) setBusy(false); }
  }

  async function transcode() {
    const file = sourceFile.current;
    if (!file) return;
    stop();
    setBusy(true);
    setError("");
    const version = generation.current;
    const abort = new AbortController();
    controller.current = abort;
    try {
      const ext = file.name.split(".").pop()!.toLowerCase();
      const response = await fetch(`${API_BASE}/vision/transcode?extension=${ext}`, {
        method: "POST", headers: { ...apiAccessHeaders(), "Content-Type": "application/octet-stream" },
        body: file, signal: abort.signal,
      });
      if (!response.ok) throw new Error((await response.json()).detail || "视频转码失败。");
      const blob = await response.blob();
      if (version !== generation.current) return;
      const url = URL.createObjectURL(blob);
      objectUrls.current.push(url);
      setSource((value) => ({ ...value, path: url }));
      setMediaFailed(false);
    } catch (cause) { if (version === generation.current) setError(cause instanceof Error ? cause.message : "视频转码失败。"); }
    finally { if (version === generation.current) setBusy(false); }
  }

  async function captureFrame(id: string, signal: AbortSignal) {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth) return null;
    const started = performance.now();
    const frameTime = video.currentTime;
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.max(32, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(32, Math.round(video.videoHeight * scale));
    canvas.getContext("2d")!.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await canvasBlob(canvas);
    const settings = optionsRef.current;
    const params = new URLSearchParams({
      timestamp: String(frameTime), sequence: String(sequence.current++),
      mode: settings.mode, confidence: String(settings.confidence),
      face_confidence: String(settings.faceConfidence), nms: String(settings.nms),
    });
    const payload = await visionRequest<FrameResult>(`/sessions/${id}/frames?${params}`, {
      method: "POST", body: blob, signal, headers: { "Content-Type": "image/jpeg" },
    });
    return { payload, canvas, latency: performance.now() - started };
  }

  async function start() {
    if (busy || runningRef.current || mediaFailed) return;
    setBusy(true);
    setError("");
    const version = ++generation.current;
    sequence.current = 0;
    try {
      const session = await createVisionSession();
      if (version !== generation.current) {
        void visionRequest(`/sessions/${session.session_id}`, { method: "DELETE" }).catch(() => {});
        return;
      }
      sessionRef.current = session.session_id;
      setStatus(session);
      clearRecords(true);
      const video = videoRef.current!;
      if (video.ended) video.currentTime = 0;
      await video.play();
      if (version !== generation.current) return;
      runningRef.current = true;
      setRunning(true);
      setBusy(false);
      const loop = async () => {
        if (!runningRef.current || version !== generation.current) return;
        const began = performance.now();
        if (!video.paused && !video.ended && !video.seeking && !document.hidden) {
          const seekVersion = seeking.current;
          const abort = new AbortController();
          controller.current = abort;
          try {
            const frame = await captureFrame(session.session_id, abort.signal);
            if (frame && version === generation.current && seekVersion === seeking.current) {
              setResult(frame.payload);
              setFrameCount((v) => v + 1);
              setObservations((items) => [...items.slice(-239), {
                time: frame.payload.timestamp, count: frame.payload.detections.filter((d) => !d.predicted).length,
                latency: frame.latency, inference: frame.payload.timing.inference_ms, detections: frame.payload.detections,
              }]);
            }
          } catch (cause) {
            if (version !== generation.current) return;
            if ((cause as { status?: number }).status === 429) setSkipped((v) => v + 1);
            else if ((cause as Error).name !== "AbortError") {
              setError(cause instanceof Error ? cause.message : "本地检测失败。");
              stop();
              return;
            }
          }
        }
        if (version === generation.current && runningRef.current) {
          timer.current = window.setTimeout(loop, Math.max(0, 1000 / optionsRef.current.fps - (performance.now() - began)));
        }
      };
      void loop();
    } catch (cause) {
      if (version === generation.current) {
        setError(cause instanceof Error ? cause.message : "本地引擎未启动。");
        stop();
      }
    }
  }

  async function pinFrame() {
    if (busy || mediaFailed || evidence.length >= 8 || !videoRef.current) return;
    // Freeze the decoded frame first; the exported pixels and detections share one timestamp.
    videoRef.current.pause();
    stop();
    const version = generation.current;
    setBusy(true);
    try {
      const session = await createVisionSession();
      if (version !== generation.current) {
        void visionRequest(`/sessions/${session.session_id}`, { method: "DELETE" }).catch(() => {});
        return;
      }
      sessionRef.current = session.session_id;
      setStatus(session);
      const frame = await captureFrame(session.session_id, new AbortController().signal);
      if (!frame || version !== generation.current) return;
      drawDetections(frame.canvas.getContext("2d")!, frame.payload);
      const blob = await canvasBlob(frame.canvas);
      if (version !== generation.current) return;
      const item = { id: crypto.randomUUID(), url: URL.createObjectURL(blob), blob, result: frame.payload };
      setResult(frame.payload);
      setEvidence((items) => [...items, item]);
    } catch (cause) { if (version === generation.current) setError(cause instanceof Error ? cause.message : "取证失败。"); }
    finally {
      if (version === generation.current) {
        if (sessionRef.current) void visionRequest(`/sessions/${sessionRef.current}`, { method: "DELETE" }).catch(() => {});
        sessionRef.current = null;
        setBusy(false);
      }
    }
  }

  function exportRecord() {
    const record = {
      schema: "lexflow.local-vision.v1", created_at: new Date().toISOString(),
      source: camera ? { type: "camera", audio_captured: false } : { name: source.title, repository: source.repository, sha256: sourceHash || source.sha256, license: source.license },
      preview: fallback ? { format: "H.264", sha256: source.previewSha256 } : { format: "source_or_local_transcode" },
      engine: status, options, sampled_frames: frameCount, retained_frames: observations.length, skipped_frames: skipped,
      latency_p95_ms: percentile(observations.map((o) => o.latency)),
      measurement: "Browser JPEG capture + encoding + loopback HTTP + inference + response. Decode/playback and display vsync excluded.",
      accuracy: "Not independently validated. Confidence is not accuracy.",
      observations, evidence: evidence.map((item) => ({ id: item.id, ...item.result })),
      boundary: "Detection and short-term spatial tracking only; no identity recognition or legal conclusion.",
    };
    downloadBlob(new Blob([JSON.stringify(record, null, 2)], { type: "application/json" }), `LexFlow-vision-${Date.now()}.json`);
  }

  async function extractOcrFromFrame() {
    const video = videoRef.current;
    if (ocrBusy || !video || video.readyState < 2 || !video.videoWidth || video.seeking) return;
    const requestId = ++ocrGeneration.current;
    const abort = new AbortController();
    ocrController.current = abort;
    setOcrBusy(true); setOcrError("");
    try {
      const time = video.currentTime;
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth; canvas.height = video.videoHeight;
      canvas.getContext("2d")!.drawImage(video, 0, 0);
      const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob(value => value ? resolve(value) : reject(new Error("当前帧提取失败")), "image/png"));
      const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
      if (requestId !== ocrGeneration.current || abort.signal.aborted) return;
      const data = new FormData(); data.append("file", new File([blob], `video-frame-${time.toFixed(3)}.png`, { type: "image/png" }));
      const recognition = await visionRequest<{ raw_text: string; source_sha256: string; processing_ms: number; parsed_json: unknown }>("/ocr/recognize", { method: "POST", body: data, signal: abort.signal });
      if (requestId !== ocrGeneration.current || abort.signal.aborted) return;
      if (recognition.source_sha256 !== sha256) throw new Error("识别帧原件校验失败");
      const terms: { text: string; type: string }[] = [];
      for (const [pattern, type] of LEGAL_TERM_PATTERNS) {
        pattern.lastIndex = 0;
        let match;
        while ((match = pattern.exec(recognition.raw_text)) !== null) terms.push({ text: match[0], type });
      }
      setOcrResults(prev => [...prev.slice(-49), { time, text: recognition.raw_text, source_sha256: sha256, processing_ms: recognition.processing_ms, parsed_json: recognition.parsed_json, terms }]);
    } catch (cause) {
      if (requestId === ocrGeneration.current && !abort.signal.aborted) setOcrError(cause instanceof Error ? cause.message : "当前帧文字识别失败");
    } finally { if (requestId === ocrGeneration.current) setOcrBusy(false); }
  }

  function exportOcrData() {
    const data = { schema: "lexflow.ocr-extraction.v1", created_at: new Date().toISOString(), source: camera ? "camera" : source.title, results: ocrResults };
    downloadBlob(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), `LexFlow-ocr-${Date.now()}.json`);
  }

  function exportDetectionStats() {
    const data = {
      schema: "lexflow.detection-stats.v1", created_at: new Date().toISOString(),
      total_frames: frameCount, skipped_frames: skipped,
      categories: detectionStats.categories.map(([label, count]) => ({ label, count })),
      timeline: detectionStats.timelineBuckets,
    };
    downloadBlob(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), `LexFlow-detection-stats-${Date.now()}.json`);
  }

  function selectForCompare(evidenceId: string) {
    if (compareA === evidenceId) { setCompareA(null); return; }
    if (compareB === evidenceId) { setCompareB(null); return; }
    if (!compareA) setCompareA(evidenceId);
    else if (!compareB) setCompareB(evidenceId);
    else setCompareB(evidenceId);
  }

  const tracks = useMemo(() => {
    const values = new Map<string, { id: string; label: string; name: string; first: number; last: number; hits: number }>();
    for (const observation of observations) {
      for (const detection of observation.detections.filter((d) => !d.predicted)) {
        const current = values.get(detection.track_id);
        if (current) { current.last = observation.time; current.hits++; }
        else values.set(detection.track_id, { id: detection.track_id, label: detection.label, name: detection.label_zh, first: observation.time, last: observation.time, hits: 1 });
      }
    }
    const tokens = targetQuery.toLowerCase().trim().split(/\s+/).filter(Boolean);
    return Array.from(values.values()).filter((item) => tokens.every((q) => `${item.id} ${item.name} ${item.label}`.toLowerCase().includes(q)));
  }, [observations, targetQuery]);
  const trails = useMemo(() => {
    const values = new Map<string, { label: string; points: string[] }>();
    for (const item of observations.slice(-12)) for (const d of item.detections.filter((v) => !v.predicted)) {
      const value = values.get(d.track_id) || { label: d.label, points: [] };
      value.points.push(`${(d.box[0] + d.box[2]) / 2 * dimensions.width},${(d.box[1] + d.box[3]) / 2 * dimensions.height}`);
      values.set(d.track_id, value);
    }
    return Array.from(values, ([id, value]) => ({ id, ...value }));
  }, [observations, dimensions]);
  const detectionStats = useMemo(() => {
    const categoryCount = new Map<string, number>();
    const timelineBuckets: { time: number; faces: number; persons: number; objects: number }[] = [];
    for (const obs of observations) {
      let faces = 0, persons = 0, objects = 0;
      for (const d of obs.detections.filter((det) => !det.predicted)) {
        categoryCount.set(d.label_zh, (categoryCount.get(d.label_zh) || 0) + 1);
        if (d.label === "face") faces++;
        else if (d.label === "person") persons++;
        else objects++;
      }
      timelineBuckets.push({ time: obs.time, faces, persons, objects });
    }
    const categories = Array.from(categoryCount.entries()).sort((a, b) => b[1] - a[1]);
    const maxCount = Math.max(1, ...categories.map((c) => c[1]));
    return { categories, maxCount, timelineBuckets };
  }, [observations]);
  const latencies = observations.map((o) => o.latency);
  const latest = observations[observations.length - 1];
  const visibleDetections = result?.detections.filter((d) => !selectedTarget || d.track_id === selectedTarget) ?? [];
  const durationMax = duration || Math.max(1, currentTime);
  const fontSize = Math.max(14, dimensions.width / 65);

  return (
    <div className="vision-studio">
      <header className="vision-heading">
        <div>
          <Link href="/copyright/video-verification" className="vision-breadcrumb"><ArrowLeft size={13} />内容核验 <ChevronRight size={12} />视觉证据</Link>
          <h1>视频证据定位</h1>
        </div>
        <div className="vision-actions">

          <button className="button-secondary" onClick={exportRecord} disabled={!observations.length && !evidence.length}><Download size={15} />导出记录</button>
        </div>
      </header>

      <section className="vision-metrics" aria-label="实时推理指标">
        <div><span>检测耗时 P95 <small>ms</small></span><strong data-ok={latencies.length > 0 && percentile(latencies) < 200}>{latencies.length ? percentile(latencies).toFixed(0) : "—"}</strong><small>最近 {observations.length} 帧</small></div>
        <div><span>模型推理 <small>ms</small></span><strong>{latest?.inference.toFixed(0) ?? "—"}</strong><small>YOLOX + YuNet</small></div>
        <div><span>当前观测目标</span><strong>{result?.detections.filter((d) => !d.predicted).length ?? 0}<small> / {tracks.length} 条轨迹</small></strong></div>
        <div><span>已处理帧</span><strong>{frameCount}<small> / {options.fps} fps 上限</small></strong><small>跳过 {skipped} 帧</small></div>
      </section>

      <div className="vision-grid">
        <section className="vision-main">
          <div className="vision-source-bar">
            <div><FileVideo size={16} /><strong>{camera ? "实时摄像头" : source.title}</strong><span>{camera ? "LIVE" : source.repository}</span></div>
            <div>
              <input ref={inputRef} type="file" accept="video/*,.mkv,.avi,.mov,.m4v" className="sr-only" aria-label="选择案件视频文件" onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ""; }} />
              <button className="vision-upload" title="上传案件视频" aria-label="上传案件视频" onClick={() => inputRef.current?.click()}><Upload size={16} />上传视频</button>
              <button className="vision-tool" title="全屏视频" aria-label="全屏视频" onClick={() => screenRef.current?.requestFullscreen().catch(() => setError("此浏览器不支持全屏模式。"))}><Fullscreen size={17} /></button>
            </div>
          </div>
          <div className="vision-screen" ref={screenRef} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void upload(e.dataTransfer.files[0]); }}>
            <video ref={videoRef} src={camera ? undefined : playbackPath} muted={muted} playsInline preload="auto"
              onLoadedMetadata={(e) => syncMetadata(e.currentTarget)}
              onLoadedData={(e) => syncMetadata(e.currentTarget)}
              onCanPlay={(e) => syncMetadata(e.currentTarget)}
              onDurationChange={(e) => syncMetadata(e.currentTarget)}
              onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
              onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
              onEnded={() => stop()} onError={() => {
                stop();
                if (!camera && source.previewPath && !fallback) { setFallback(true); setMediaFailed(false); }
                else setMediaFailed(true);
              }}
              onSeeking={() => { seeking.current++; setResult(null); setObservations([]); setSelectedTarget(""); }}
              aria-label="目标追踪视频"
            />
            <svg className="vision-overlay" viewBox={`0 0 ${dimensions.width} ${dimensions.height}`} preserveAspectRatio="xMidYMid meet" aria-label="实时目标标记" data-count={visibleDetections.length}>
              {options.trails && trails.filter((t) => !selectedTarget || t.id === selectedTarget).map((trail) => (
                <polyline key={trail.id} points={trail.points.join(" ")} stroke={trackColor(trail.label)} strokeWidth="2" fill="none" opacity=".65" vectorEffect="non-scaling-stroke" />
              ))}
              {options.boxes && visibleDetections.map((detection) => {
                const [x1, y1, x2, y2] = detection.box;
                const label = `${detection.label_zh} #${detection.track_id} · ${detection.predicted ? "预测" : `${Math.round(detection.score * 100)}%`}`;
                const textWidth = Math.min(dimensions.width, fontSize * (label.length * .62 + 1.5));
                const left = Math.max(0, Math.min(x1 * dimensions.width, dimensions.width - textWidth));
                const top = Math.max(fontSize + 10, y1 * dimensions.height);
                return <g key={detection.track_id} data-label={detection.label}>
                  <rect x={x1 * dimensions.width} y={y1 * dimensions.height} width={(x2 - x1) * dimensions.width} height={(y2 - y1) * dimensions.height}
                    fill="none" stroke={trackColor(detection.label)} strokeWidth="2" strokeDasharray={detection.predicted ? "5 4" : undefined} vectorEffect="non-scaling-stroke" />
                  <rect x={left} y={top - fontSize - 10} width={textWidth} height={fontSize + 10} fill={trackColor(detection.label)} rx="2" />
                  <text x={left + 5} y={top - 6} fill="#12251c" fontSize={fontSize} fontWeight="600">{label}</text>
                </g>;
              })}
            </svg>
            <div className="vision-screen-status"><span className={running && playing ? "is-live" : ""} />{busy ? "引擎准备中" : running ? playing ? "实时推理" : "追踪暂停" : "视频就绪"}<span>{camera ? "CAMERA" : fallback ? "H.264" : "FILE"}</span></div>
            <div className="vision-screen-corner">{dimensions.width > 16 ? `${dimensions.width} × ${dimensions.height}` : ""}</div>
            {mediaFailed && <div className="vision-media-error"><FileVideo size={28} /><strong>浏览器无法解码此视频</strong>{sourceFile.current && <button className="button-secondary" disabled={busy} onClick={() => void transcode()}>{busy ? <LoaderCircle size={15} className="animate-spin" /> : <Cpu size={15} />}本地转为 WebM</button>}<small>预览最长 3 分钟</small></div>}
          </div>
          <div className="vision-transport">
            <button className="icon-button" title={playing ? "暂停视频" : "播放视频"} aria-label={playing ? "暂停视频" : "播放视频"} disabled={mediaFailed} onClick={() => { if (playing) videoRef.current?.pause(); else void videoRef.current?.play().catch(() => setError("视频暂时无法播放。")); }}>{playing ? <Pause size={17} /> : <Play size={17} />}</button>
            <span className="vision-time">{timestamp(currentTime)}</span>
            <input type="range" min="0" max={durationMax} step=".05" value={Math.min(currentTime, durationMax)} disabled={camera || !duration} aria-label="视频时间位置" onChange={(e) => { if (videoRef.current) videoRef.current.currentTime = Number(e.target.value); }} />
            <span className="vision-time">{camera ? "LIVE" : timestamp(duration)}</span>
            <button className="icon-button" title={muted ? "开启声音" : "关闭声音"} aria-label={muted ? "开启声音" : "关闭声音"} disabled={camera} onClick={() => setMuted((v) => !v)}>{muted ? <VolumeX size={16} /> : <Volume2 size={16} />}</button>
          </div>
          <div className="vision-runbar">
            <div><span className="vision-legend-face" />人脸 <span className="vision-legend-person" />人物 <span className="vision-legend-object" />物体</div>
            <button className="button-secondary" disabled={busy || mediaFailed || evidence.length >= 8} onClick={() => void pinFrame()}><Focus size={15} />固定关键帧</button>
            <button className={running ? "button-secondary" : "button-primary"} disabled={busy || mediaFailed} onClick={() => running ? stop() : void start()}>
              {busy ? <LoaderCircle size={16} className="animate-spin" /> : running ? <CircleStop size={16} /> : <Play size={16} />}{busy ? "准备中" : running ? "停止追踪" : "开始追踪"}
            </button>
          </div>
          {error && <div className="vision-error" role="alert"><span>{error}</span><button aria-label="关闭错误提示" onClick={() => setError("")}><X size={15} /></button></div>}

          <section className="vision-timeline" aria-label="目标出现时间轴">
            <header><h2><Activity size={16} />目标时间轴</h2><span>最近 {observations.length} 帧 · {tracks.length} 条轨迹</span></header>
            <div className="vision-timeline-ruler"><span>00:00</span><span>{timestamp(durationMax / 2)}</span><span>{timestamp(durationMax)}</span></div>
            {tracks.slice(0, 8).map((t) => <div className="vision-timeline-row" key={t.id}>
              <button title={`定位 ${t.name} ${t.id}`} onClick={() => { if (!camera && videoRef.current) { videoRef.current.currentTime = t.first; videoRef.current.pause(); } }}>{t.name}<small>#{t.id}</small></button>
              <div><span style={{ left: `${t.first / durationMax * 100}%`, width: `${Math.max(.8, (t.last - t.first) / durationMax * 100)}%`, backgroundColor: trackColor(t.label) }} /></div>
            </div>)}
            {!tracks.length && <div className="vision-empty">暂无目标轨迹</div>}
          </section>
          <section className="vision-evidence" aria-label="关键帧证据">
            <header><h2><Focus size={16} />关键帧证据</h2><span>{evidence.length} / 8</span></header>
            <div className="vision-evidence-list">
              {evidence.map((item, index) => <button key={item.id} onClick={() => setPreview(item)} aria-label={`查看关键帧 ${index + 1}`}>
                {/* Captured source pixels, not a generated or placeholder image. */}
                <img src={item.url} alt={`关键帧 ${timestamp(item.result.timestamp)}`} />
                <span><strong>EV-{String(index + 1).padStart(3, "0")}</strong>{timestamp(item.result.timestamp)}</span>
                <small>{item.result.frame_sha256.slice(0, 16)}</small>
              </button>)}
              {!evidence.length && <div className="vision-empty">尚未固定关键帧</div>}
            </div>
          </section>
          <section className="vision-compare" aria-label="帧对比分析">
            <header><h2><ArrowLeftRight size={16} />帧对比分析</h2><span>{[compareA, compareB].filter(Boolean).length} / 2 已选</span></header>
            {evidence.length >= 2 ? (<>
              <div className="vision-compare-select">
                {evidence.map((item, i) => (
                  <button key={item.id} aria-pressed={compareA === item.id || compareB === item.id} title={`EV-${String(i + 1).padStart(3, "0")}`} onClick={() => selectForCompare(item.id)}>
                    <img src={item.url} alt={`选择帧 ${i + 1}`} />
                  </button>
                ))}
              </div>
              {compareA && compareB ? (
                <div className="vision-compare-grid">
                  {[compareA, compareB].map((id, i) => {
                    const item = evidence.find((e) => e.id === id);
                    if (!item) return null;
                    return (
                      <div key={id} className="vision-compare-slot">
                        <img src={item.url} alt={`对比帧 ${i === 0 ? "A" : "B"}`} />
                        <span>{i === 0 ? "A" : "B"} · {timestamp(item.result.timestamp)} · {item.result.detections.length} 目标</span>
                        <textarea value={i === 0 ? compareAnnotations.a : compareAnnotations.b} onChange={(e) => setCompareAnnotations((prev) => i === 0 ? { ...prev, a: e.target.value } : { ...prev, b: e.target.value })} placeholder="添加批注..." />
                        <button onClick={() => i === 0 ? setCompareA(null) : setCompareB(null)}><X size={12} />移除</button>
                      </div>
                    );
                  })}
                </div>
              ) : <div className="vision-empty">选择两个关键帧进行对比</div>}
            </>) : <div className="vision-empty">至少需要 2 个关键帧才能对比</div>}
          </section>
        </section>

        <aside className="vision-inspector">
          <section>
            <header><h2><SlidersHorizontal size={16} />识别参数</h2><button onClick={() => setOptions(DEFAULT_OPTIONS)}>重置</button></header>
            <div className="vision-segments" role="group" aria-label="检测模式">
              {([["combined", "联合检测"], ["faces", "人脸"], ["objects", "物体"]] as const).map(([value, label]) => <button key={value} aria-pressed={options.mode === value} onClick={() => { setOptions((o) => ({ ...o, mode: value })); setResult(null); setObservations([]); setSelectedTarget(""); }}>{label}</button>)}
            </div>
            <Parameter label="物体置信度阈值" value={options.confidence} min={.1} max={.95} step={.05} disabled={options.mode === "faces"} onChange={(v) => setOptions((o) => ({ ...o, confidence: v }))} />
            <Parameter label="人脸置信度阈值" value={options.faceConfidence} min={.5} max={.99} step={.01} disabled={options.mode === "objects"} onChange={(v) => setOptions((o) => ({ ...o, faceConfidence: v }))} />
            <Parameter label="重叠抑制 IoU" value={options.nms} min={.1} max={.8} step={.05} onChange={(v) => setOptions((o) => ({ ...o, nms: v }))} />
            <label className="vision-select"><span>处理帧率上限</span><select value={options.fps} onChange={(e) => setOptions((o) => ({ ...o, fps: Number(e.target.value) }))}><option value={4}>4 fps · 节能</option><option value={8}>8 fps · 均衡</option><option value={12}>12 fps · 流畅</option></select></label>
            <div className="vision-toggles">
              <label><input type="checkbox" checked={options.boxes} onChange={(e) => setOptions((o) => ({ ...o, boxes: e.target.checked }))} />检测框与标签</label>
              <label><input type="checkbox" checked={options.trails} onChange={(e) => setOptions((o) => ({ ...o, trails: e.target.checked }))} />运动轨迹</label>
            </div>
          </section>
          <section className="vision-targets">
            <header><h2><ScanFace size={16} />目标索引</h2><span>{tracks.length}</span></header>
            <label className="vision-search"><Search size={14} /><input value={targetQuery} onChange={(e) => setTargetQuery(e.target.value)} placeholder="人物、人脸、ID…" aria-label="搜索追踪目标" /></label>
            <div className="vision-target-list">
              {tracks.slice(-30).reverse().map((t) => <button key={t.id} aria-pressed={selectedTarget === t.id} onClick={() => setSelectedTarget(selectedTarget === t.id ? "" : t.id)}>
                <span className="vision-target-swatch" style={{ background: trackColor(t.label) }} />
                <span><strong>{t.name} <small>#{t.id}</small></strong><small>{timestamp(t.first)} — {timestamp(t.last)}</small></span>
                {selectedTarget === t.id ? <Check size={14} /> : <small>{t.hits} 帧</small>}
              </button>)}
              {!tracks.length && <div className="vision-empty">未发现匹配目标</div>}
            </div>
          </section>
          <section className="vision-models">
            <header><h2><Cpu size={16} />本地引擎</h2><span className={status?.ready ? "is-ready" : ""}>{status?.ready ? "已加载" : "待加载"}</span></header>
            <dl><div><dt>物体检测</dt><dd>YOLOX-Nano <small>0.91M</small></dd></div><div><dt>人脸检测</dt><dd>YuNet <small>FP32</small></dd></div><div><dt>轨迹关联</dt><dd>Norfair / Kalman</dd></div><div><dt>人脸准确率验收</dt><dd className="vision-pending">待独立标注集验证</dd></div></dl>
            <details><summary>模型来源与测量口径</summary><a href="https://github.com/Megvii-BaseDetection/YOLOX" target="_blank" rel="noreferrer">YOLOX 来源<ArrowUpRight size={12} /></a><a href="https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet" target="_blank" rel="noreferrer">YuNet 来源<ArrowUpRight size={12} /></a></details>
          </section>
          <section className="vision-ocr" aria-busy={ocrBusy}>
            <header><h2><Type size={16} />文字提取 OCR</h2><span>{ocrResults.length} 条</span></header>
            <div className="vision-ocr-actions">
              <button disabled={ocrBusy || mediaFailed || busy || !videoRef.current || videoRef.current.readyState < 2} onClick={() => void extractOcrFromFrame()}>{ocrBusy ? <LoaderCircle size={13} className="animate-spin" /> : <FileText size={13} />}{ocrBusy ? "正在识别当前帧" : "提取当前帧"}</button>
              <button disabled={!ocrResults.length} onClick={exportOcrData}><Download size={13} />导出文字</button>
            </div>
            {ocrError && <p role="alert">{ocrError}</p>}
            <div className="vision-ocr-list" aria-live="polite">
              {ocrResults.slice().reverse().slice(0, 20).map((item, i) => (
                <div key={i} className="vision-ocr-item">
                  <strong>{timestamp(item.time)} · {(item.processing_ms / 1000).toFixed(2)} 秒</strong>
                  <p>{item.text || "当前帧未识别到文字"}</p>
                  {item.terms.length > 0 && (
                    <div style={{ marginTop: 4 }}>
                      {item.terms.map((term, j) => (
                        <span key={j} className="vision-ocr-term" data-type={term.type}>{term.type}:{term.text}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              {!ocrResults.length && <div className="vision-empty">暂无提取文字</div>}
            </div>
            <details style={{ marginTop: 12 }}>
              <summary style={{ fontSize: 10, color: "#6f7c73", cursor: "pointer" }}>关键法律术语高亮</summary>
              <p style={{ fontSize: 10, color: "#6f7c73", lineHeight: 1.8, marginTop: 6 }}>自动识别：<span className="vision-ocr-term" data-type="法条">法条</span> <span className="vision-ocr-term" data-type="日期">日期</span> <span className="vision-ocr-term" data-type="金额">金额</span> <span className="vision-ocr-term" data-type="当事人">当事人</span></p>
            </details>
          </section>
          <section className="vision-advanced">
            <details>
              <summary><SlidersHorizontal size={14} />高级设置 · 实验</summary>

              <div className="vision-advanced-camera">
                <div><strong>实时摄像头采集</strong></div>
                <button className={`vision-tool-wide ${camera ? "is-active" : ""}`} title={camera ? "关闭摄像头" : "开启摄像头"} aria-label={camera ? "关闭摄像头" : "开启摄像头"} disabled={busy} onClick={() => camera ? selectSource(source) : void useCamera()}><Camera size={15} />{camera ? "关闭摄像头" : "开启摄像头"}</button>
              </div>
            </details>
          </section>
        </aside>
      </div>

      <section className="vision-stats" aria-label="检测统计">
        <header><div><h2><BarChart3 size={16} />检测统计</h2></div><button className="button-secondary" disabled={!observations.length} onClick={exportDetectionStats}><Download size={15} />导出统计</button></header>
        {observations.length > 0 ? (
          <div className="vision-stats-grid">
            <div className="vision-stats-panel">
              <h3>目标类别分布</h3>
              <div className="vision-stats-bars">
                {detectionStats.categories.slice(0, 8).map(([label, count]) => (
                  <div key={label} className="vision-stats-bar">
                    <span>{label}</span>
                    <div><span style={{ width: `${(count / detectionStats.maxCount) * 100}%`, backgroundColor: label === "人脸" ? "#71e6bc" : label === "人物" ? "#f0ce75" : "#7fc4f5" }} /></div>
                    <span>{count}</span>
                  </div>
                ))}
                {!detectionStats.categories.length && <div className="vision-stats-empty">暂无分类数据</div>}
              </div>
            </div>
            <div className="vision-stats-panel">
              <h3>检测数量时间线</h3>
              <div className="vision-stats-timeline">
                {detectionStats.timelineBuckets.slice(-60).map((bucket, i) => {
                  const maxVal = Math.max(1, ...detectionStats.timelineBuckets.slice(-60).map((b) => b.faces + b.persons + b.objects));
                  return (
                    <div key={i} title={`${timestamp(bucket.time)}: ${bucket.faces}F ${bucket.persons}P ${bucket.objects}O`}>
                      <span style={{ height: `${(bucket.objects / maxVal) * 72}px`, background: "#7fc4f5" }} />
                      <span style={{ height: `${(bucket.persons / maxVal) * 72}px`, background: "#f0ce75" }} />
                      <span style={{ height: `${(bucket.faces / maxVal) * 72}px`, background: "#71e6bc" }} />
                    </div>
                  );
                })}
              </div>
              <div className="vision-stats-timeline-legend"><span>人脸</span><span>人物</span><span>物体</span></div>
            </div>
            <div className="vision-stats-panel">
              <h3>人脸检测频率</h3>
              <div className="vision-stats-bars">
                {(() => {
                  const faceFreq = new Map<string, number>();
                  for (const obs of observations) {
                    for (const d of obs.detections.filter((det) => det.label === "face" && !det.predicted)) {
                      faceFreq.set(d.track_id, (faceFreq.get(d.track_id) || 0) + 1);
                    }
                  }
                  const entries = Array.from(faceFreq.entries()).sort((a, b) => b[1] - a[1]).slice(0, 6);
                  const max = Math.max(1, ...entries.map((e) => e[1]));
                  return entries.length ? entries.map(([id, count]) => (
                    <div key={id} className="vision-stats-bar">
                      <span>#{id}</span>
                      <div><span style={{ width: `${(count / max) * 100}%`, backgroundColor: "#71e6bc" }} /></div>
                      <span>{count}</span>
                    </div>
                  )) : <div className="vision-stats-empty">暂无人脸数据</div>;
                })()}
              </div>
            </div>
            <div className="vision-stats-panel">
              <h3>检测摘要</h3>
              <dl className="vision-stats-summary">
                <div><dt>总帧数</dt><dd>{frameCount}</dd></div>
                <div><dt>丢弃帧</dt><dd>{skipped}</dd></div>
                <div><dt>目标类别</dt><dd>{detectionStats.categories.length}</dd></div>
                <div><dt>活跃轨迹</dt><dd>{tracks.length}</dd></div>
                <div><dt>总检测次数</dt><dd>{detectionStats.categories.reduce((s, [, c]) => s + c, 0)}</dd></div>
              </dl>
            </div>
          </div>
        ) : <div className="vision-stats-empty">开始追踪后显示检测统计</div>}
      </section>

      <section className="vision-library" aria-label="追踪视频样本库">
        <header><div><h2>本地基准视频</h2></div><label className="vision-search"><Search size={15} /><input value={sampleQuery} onChange={(e) => setSampleQuery(e.target.value)} placeholder="搜索素材或来源" aria-label="搜索追踪素材" /></label></header>
        <div className="vision-library-grid">
          {VISION_SAMPLES.filter((s) => `${s.title} ${s.repository}`.toLowerCase().includes(sampleQuery.toLowerCase())).map((sample, index) => <button key={sample.id} aria-pressed={!camera && sample.id === source.id} onClick={() => selectSource(sample)}>
            <span className="vision-clip-number">{String(index + 1).padStart(2, "0")}</span><FileVideo size={20} /><span><strong>{sample.title}</strong><small>{sample.repository} · {sample.license.split("·")[0]}</small></span><ChevronRight size={15} />
          </button>)}
        </div>
      </section>

      {preview && <div className="vision-modal" role="dialog" aria-modal="true" aria-label="关键帧预览" onClick={(e) => { if (e.target === e.currentTarget) setPreview(null); }} onKeyDown={(e) => { if (e.key === "Escape") setPreview(null); if (e.key === "Tab") { const buttons = e.currentTarget.querySelectorAll<HTMLButtonElement>("button"); const first = buttons[0], last = buttons[buttons.length - 1]; if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); } } }}>
        <div><header><strong>关键帧 · {timestamp(preview.result.timestamp)}</strong><button ref={previewClose} aria-label="关闭关键帧预览" onClick={() => setPreview(null)}><X size={18} /></button></header><img src={preview.url} alt="检测标记关键帧" /><p>原始采样帧 SHA-256：{preview.result.frame_sha256}</p><button className="button-primary" onClick={() => downloadBlob(preview.blob, `LexFlow-EV-${preview.id.slice(0, 8)}.jpg`)}><Download size={16} />导出标记图</button></div>
      </div>}
    </div>
  );
}

function Parameter({ label, value, min, max, step, disabled, onChange }: { label: string; value: number; min: number; max: number; step: number; disabled?: boolean; onChange: (value: number) => void }) {
  return <label className="vision-parameter" data-disabled={disabled}><span>{label}<span className="vision-parameter-value">{value.toFixed(2)}</span></span><input type="range" aria-label={label} min={min} max={max} step={step} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} /></label>;
}
