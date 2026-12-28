"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  ArrowUpRight, Camera, Check, CircleStop, Cpu, Download, FileText, Focus, Fullscreen, LoaderCircle, Pause, Play,
  Plus, Search, Upload, Volume2, VolumeX, X,
} from "lucide-react";
import { EvidencePageHeader, FileDropOverlay, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { Count, Nil, Pip, Trio } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
import { plainError, API_BASE, apiAccessHeaders } from "@/lib/api";
import {
  canvasBlob, createVisionSession, downloadBlob, drawDetections, percentile, timestamp,
  VISION_SAMPLES, visionRequest,
  type Detection, type FrameResult, type VisionMode, type VisionSource, type VisionStatus,
} from "@/lib/local-vision";

type Observation = { time: number; count: number; latency: number; inference: number; detections: Detection[] };
type Evidence = { id: string; url: string; result: FrameResult; blob: Blob };
type Options = { mode: VisionMode; confidence: number; faceConfidence: number; nms: number; fps: number; boxes: boolean; trails: boolean };
type OcrResult = { time: number; text: string; source_sha256: string; processing_ms: number; parsed_json: unknown; terms: { text: string; type: string }[] };
const DEFAULT_OPTIONS: Options = { mode: "combined", confidence: 0.4, faceConfidence: 0.75, nms: 0.4, fps: 8, boxes: true, trails: true };
const MODES = [{ value: "combined", label: "联合检测" }, { value: "faces", label: "人脸" }, { value: "objects", label: "物体" }] as const;
/** 三类目标的固定标记色：人脸蓝、人物黄、其余物体白（白底上用墨色）。 */
const kindOf = (label: string) => label === "face" ? "face" : label === "person" ? "person" : "object";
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
    // 没接摄像头时别碰 srcObject：一赋值浏览器就重新加载。放不出来的视频会再报一次错，把正在打开的摄像头取消掉。
    if (videoRef.current?.srcObject) videoRef.current.srcObject = null;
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
    const faces = new Map<string, number>();
    for (const obs of observations) for (const d of obs.detections) if (d.label === "face" && !d.predicted) faces.set(d.track_id, (faces.get(d.track_id) || 0) + 1);
    const faceFrequency = Array.from(faces.entries()).sort((a, b) => b[1] - a[1]).slice(0, 6);
    return { categories, maxCount, timelineBuckets, faceFrequency };
  }, [observations]);
  const latencies = observations.map((o) => o.latency);
  const latest = observations[observations.length - 1];
  const visibleDetections = result?.detections.filter((d) => !selectedTarget || d.track_id === selectedTarget) ?? [];
  const durationMax = duration || Math.max(1, currentTime);
  const fontSize = Math.max(14, dimensions.width / 65);

  const buckets = detectionStats.timelineBuckets.slice(-60);
  const peak = Math.max(1, ...buckets.map((b) => b.faces + b.persons + b.objects));
  const seen = result?.detections.filter((d) => !d.predicted).length ?? 0;
  const live = running && playing;
  const drop = useFileDrop((file) => { void upload(file); });

  return <div className="ev vision-studio" data-state="result">
    <EvidencePageHeader title="视频证据定位" status={status?.ready ? "本地引擎已加载" : "本地引擎待加载"} ready={status?.ready}
      action={<>
        <button type="button" className="button-secondary" onClick={exportRecord} disabled={!observations.length && !evidence.length}><Download />导出记录</button>
        <button type="button" className="button-primary" aria-label="上传案件视频" onClick={() => inputRef.current?.click()}><Upload />上传视频</button>
      </>} />
    <input ref={inputRef} type="file" accept="video/*,.mkv,.avi,.mov,.m4v" className="sr-only" aria-label="选择案件视频文件" onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ""; }} />
    {error && <div className="ban bad vision-error" role="alert"><span className="flex-1">{plainError(error)}</span><button type="button" className="x" aria-label="关闭错误提示" onClick={() => setError("")}><X /></button></div>}

    <div className="ev-board">
      <aside className="ev-side vision-targets" data-tone={live ? "ok" : "none"} aria-label="目标索引">
        <p className="ev-count"><b>{seen}</b>个目标</p>
        <div className="vision-kinds" aria-hidden="true">{(["face", "person", "object"] as const).map((kind) => {
          const count = result?.detections.filter((d) => !d.predicted && kindOf(d.label) === kind).length ?? 0;
          return <span key={kind} data-kind={kind}><i />{{ face: "人脸", person: "人物", object: "物体" }[kind]}<b>{count}</b></span>;
        })}</div>
        <div className="vision-target-head"><h2>{tracks.length} 条轨迹</h2>
          <label className="find"><Search /><input value={targetQuery} onChange={(e) => setTargetQuery(e.target.value)} placeholder="名称或 ID" aria-label="搜索追踪目标" /></label></div>
        <div className="vision-target-list">
          {tracks.slice(-30).reverse().map((t) => <button type="button" key={t.id} aria-pressed={selectedTarget === t.id} onClick={() => setSelectedTarget(selectedTarget === t.id ? "" : t.id)}>
            <i data-kind={kindOf(t.label)} />
            <span><strong>{t.name} <small>#{t.id}</small></strong><small>{timestamp(t.first)} – {timestamp(t.last)}</small></span>
            {selectedTarget === t.id ? <Check /> : <small>{t.hits} 帧</small>}
          </button>)}
          {!tracks.length && <p>{targetQuery ? "没有匹配的目标" : running ? "正在找目标" : "开始追踪后，目标列在这里"}</p>}
        </div>
        <section className="ev-facts vision-metrics" aria-label="实时推理指标">
          <div><span>耗时 P95</span><strong>{latencies.length ? percentile(latencies).toFixed(0) : "—"}<small> ms</small></strong></div>
          <div><span>模型推理</span><strong>{latest?.inference.toFixed(0) ?? "—"}<small> ms</small></strong></div>
          <div><span>已处理帧</span><strong>{frameCount}</strong></div>
          <div><span>跳过</span><strong>{skipped}</strong></div>
        </section>
      </aside>

      <section className="ev-stage vision-main" aria-label="视频" {...drop.handlers}>
        <FileDropOverlay visible={drop.dragging} />
        <header className="ev-head vision-source-bar"><div><h2><strong>{camera ? "实时摄像头" : source.title}</strong></h2><p>{camera ? "画面不上传、不录音" : source.repository}{dimensions.width > 16 && ` · ${dimensions.width} × ${dimensions.height}`}</p></div>
          <div className="ev-tools"><span className="chip vision-live" role="status">{busy || live ? <Trio small /> : <Pip tone={running ? "near" : "none"} />}{busy ? "引擎准备中" : running ? playing ? "实时推理" : "追踪暂停" : "视频就绪"}</span>
            <button type="button" className="icon-button" title="全屏视频" aria-label="全屏视频" onClick={() => screenRef.current?.requestFullscreen().catch(() => setError("此浏览器不支持全屏模式。"))}><Fullscreen /></button></div>
        </header>
        <div className="vision-screen" ref={screenRef}>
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
              <polyline key={trail.id} data-kind={kindOf(trail.label)} points={trail.points.join(" ")} vectorEffect="non-scaling-stroke" />
            ))}
            {options.boxes && visibleDetections.map((detection) => {
              const [x1, y1, x2, y2] = detection.box;
              const label = `${detection.label_zh} #${detection.track_id} · ${detection.predicted ? "预测" : `${Math.round(detection.score * 100)}%`}`;
              const textWidth = Math.min(dimensions.width, fontSize * (label.length * .62 + 1.9));
              const left = Math.max(0, Math.min(x1 * dimensions.width, dimensions.width - textWidth));
              const top = Math.max(fontSize * 1.8, y1 * dimensions.height);
              return <g key={detection.track_id} data-label={detection.label} data-kind={kindOf(detection.label)}>
                <rect className="box" x={x1 * dimensions.width} y={y1 * dimensions.height} width={(x2 - x1) * dimensions.width} height={(y2 - y1) * dimensions.height}
                  rx={fontSize * .5} strokeDasharray={detection.predicted ? "7 6" : undefined} vectorEffect="non-scaling-stroke" />
                <rect className="tag" x={left} y={top - fontSize * 1.8} width={textWidth} height={fontSize * 1.8} rx={fontSize * .5} />
                <text x={left + fontSize * .7} y={top - fontSize * .55} fontSize={fontSize} fontWeight="600">{label}</text>
              </g>;
            })}
          </svg>
          {mediaFailed && <div className="vision-media-error"><Trio quiet /><strong>浏览器无法解码此视频</strong>{sourceFile.current && <button type="button" className="btn glass" disabled={busy} onClick={() => void transcode()}>{busy ? <LoaderCircle className="animate-spin" /> : <Cpu />}本地转为 WebM</button>}<small>预览最长 3 分钟</small></div>}
        </div>
        <div className="vision-transport">
          <button type="button" className="vision-play" title={playing ? "暂停视频" : "播放视频"} aria-label={playing ? "暂停视频" : "播放视频"} disabled={mediaFailed} onClick={() => { if (playing) videoRef.current?.pause(); else void videoRef.current?.play().catch(() => setError("视频暂时无法播放。")); }}>{playing ? <Pause /> : <Play />}</button>
          <span>{timestamp(currentTime)}</span>
          <input type="range" min="0" max={durationMax} step=".05" value={Math.min(currentTime, durationMax)} disabled={camera || !duration} aria-label="视频时间位置" style={{ "--v": `${Math.min(100, currentTime / durationMax * 100)}%` } as CSSProperties} onChange={(e) => { if (videoRef.current) videoRef.current.currentTime = Number(e.target.value); }} />
          <span>{camera ? "LIVE" : timestamp(duration)}</span>
          <button type="button" className="icon-button" title={muted ? "开启声音" : "关闭声音"} aria-label={muted ? "开启声音" : "关闭声音"} disabled={camera} onClick={() => setMuted((v) => !v)}>{muted ? <VolumeX /> : <Volume2 />}</button>
        </div>
        <div className="ev-foot vision-runbar">
          <Seg small label="检测模式" options={MODES} value={options.mode} onChange={(value) => { setOptions((o) => ({ ...o, mode: value })); setResult(null); setObservations([]); setSelectedTarget(""); }} />
          <span className="grow" />
          <button type="button" className="button-secondary" disabled={busy || mediaFailed || evidence.length >= 8} onClick={() => void pinFrame()}><Focus />固定关键帧</button>
          <button type="button" className={running ? "button-danger" : "button-primary"} disabled={busy || mediaFailed} onClick={() => running ? stop() : void start()}>
            {busy ? <LoaderCircle className="animate-spin" /> : running ? <CircleStop /> : <Play />}{busy ? "准备中" : running ? "停止追踪" : "开始追踪"}
          </button>
        </div>
      </section>
    </div>

    <div className="vision-cards">
      <section className="ev-stage vision-timeline" aria-label="目标出现时间轴">
        <header className="ev-head"><div><h2>目标时间轴</h2></div><span className="text-ink-3">最近 {observations.length} 帧 · {tracks.length} 条轨迹</span></header>
        {tracks.length > 0 ? <div className="vision-lanes" style={{ "--at": `${Math.min(100, currentTime / durationMax * 100)}%` } as CSSProperties}>
          <div className="vision-timeline-ruler"><span /><div><span>00:00</span><span>{timestamp(durationMax / 2)}</span><span>{timestamp(durationMax)}</span></div></div>
          {tracks.slice(0, 8).map((t) => <div className="vision-timeline-row" key={t.id}>
            <button type="button" title={`定位 ${t.name} ${t.id}`} onClick={() => { if (!camera && videoRef.current) { videoRef.current.currentTime = t.first; videoRef.current.pause(); } }}>{t.name}<small>#{t.id}</small></button>
            <div><span data-kind={kindOf(t.label)} style={{ left: `${t.first / durationMax * 100}%`, width: `${Math.max(1, (t.last - t.first) / durationMax * 100)}%` }} /></div>
          </div>)}
        </div> : <Nil title="暂无目标轨迹" />}
      </section>

      <section className="ev-stage vision-params" aria-label="识别参数">
        <header className="ev-head"><div><h2>识别参数</h2></div><button type="button" className="btn quiet sm" onClick={() => setOptions(DEFAULT_OPTIONS)}>重置</button></header>
        <div className="vision-pad">
          <Parameter label="物体置信度阈值" value={options.confidence} min={.1} max={.95} step={.05} disabled={options.mode === "faces"} onChange={(v) => setOptions((o) => ({ ...o, confidence: v }))} />
          <Parameter label="人脸置信度阈值" value={options.faceConfidence} min={.5} max={.99} step={.01} disabled={options.mode === "objects"} onChange={(v) => setOptions((o) => ({ ...o, faceConfidence: v }))} />
          <Parameter label="重叠抑制 IoU" value={options.nms} min={.1} max={.8} step={.05} onChange={(v) => setOptions((o) => ({ ...o, nms: v }))} />
          <label className="vision-line"><span>处理帧率上限</span><select className="pick" value={options.fps} onChange={(e) => setOptions((o) => ({ ...o, fps: Number(e.target.value) }))}><option value={4}>4 fps · 节能</option><option value={8}>8 fps · 均衡</option><option value={12}>12 fps · 流畅</option></select></label>
          <label className="vision-line"><span>检测框与标签</span><input type="checkbox" checked={options.boxes} onChange={(e) => setOptions((o) => ({ ...o, boxes: e.target.checked }))} /></label>
          <label className="vision-line"><span>运动轨迹</span><input type="checkbox" checked={options.trails} onChange={(e) => setOptions((o) => ({ ...o, trails: e.target.checked }))} /></label>
          <details className="ev-more"><summary>本地引擎</summary>
            <dl className="vision-engine"><div><dt>物体检测</dt><dd>YOLOX-Nano · 0.91M</dd></div><div><dt>人脸检测</dt><dd>YuNet · FP32</dd></div><div><dt>轨迹关联</dt><dd>Norfair / Kalman</dd></div><div><dt>人脸准确率验收</dt><dd>待独立标注集验证</dd></div></dl>
            <div className="ev-side-acts"><a className="btn quiet sm" href="https://github.com/Megvii-BaseDetection/YOLOX" target="_blank" rel="noreferrer">YOLOX 来源<ArrowUpRight /></a><a className="btn quiet sm" href="https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet" target="_blank" rel="noreferrer">YuNet 来源<ArrowUpRight /></a></div>
          </details>
          <details className="ev-more"><summary>高级设置 · 实验</summary>
            <div className="vision-line"><span>实时摄像头采集</span><button type="button" className={camera ? "button-danger" : "btn sm"} title={camera ? "关闭摄像头" : "开启摄像头"} aria-label={camera ? "关闭摄像头" : "开启摄像头"} disabled={busy} onClick={() => camera ? selectSource(source) : void useCamera()}><Camera />{camera ? "关闭摄像头" : "开启摄像头"}</button></div>
          </details>
        </div>
      </section>

      <section className="ev-stage vision-evidence" aria-label="关键帧证据">
        <header className="ev-head"><div><h2>关键帧证据</h2></div><span className="text-ink-3">{evidence.length} / 8</span></header>
        <div className="vision-evidence-list">
          {evidence.map((item, index) => <button type="button" key={item.id} onClick={() => setPreview(item)} aria-label={`查看关键帧 ${index + 1}`}>
            {/* Captured source pixels, not a generated or placeholder image. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={item.url} alt={`关键帧 ${timestamp(item.result.timestamp)}`} />
            <span><strong>EV-{String(index + 1).padStart(3, "0")}</strong>{timestamp(item.result.timestamp)}</span>
          </button>)}
          {Array.from({ length: 8 - evidence.length }, (_, index) => <i key={index}>{evidence.length + index + 1}</i>)}
        </div>
      </section>

      <section className="ev-stage vision-compare" aria-label="帧对比分析">
        <header className="ev-head"><div><h2>帧对比分析</h2></div>
          {evidence.length >= 2 ? <div className="vision-compare-select" role="group" aria-label="选择对比帧">
            {evidence.map((item, i) => <button type="button" key={item.id} aria-label={`对比 EV-${String(i + 1).padStart(3, "0")}`} aria-pressed={compareA === item.id || compareB === item.id} onClick={() => selectForCompare(item.id)}>{i + 1}</button>)}
          </div> : <span className="text-ink-3">至少需要 2 个关键帧才能对比</span>}
        </header>
        <div className="vision-compare-grid">
          {[compareA, compareB].map((id, i) => {
            const item = evidence.find((e) => e.id === id);
            const name = i === 0 ? "A" : "B";
            if (!item) return <div key={name} className="vision-compare-slot is-blank"><b>{name}</b></div>;
            return <div key={name} className="vision-compare-slot">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <figure><img src={item.url} alt={`对比帧 ${name}`} /><b>{name}</b><button type="button" className="x" aria-label={`移除对比帧 ${name}`} title="移除" onClick={() => i === 0 ? setCompareA(null) : setCompareB(null)}><X /></button></figure>
              <p>{timestamp(item.result.timestamp)} · {item.result.detections.length} 个目标</p>
              <textarea className="in" rows={2} aria-label={`对比帧 ${name} 批注`} value={i === 0 ? compareAnnotations.a : compareAnnotations.b} onChange={(e) => setCompareAnnotations((prev) => i === 0 ? { ...prev, a: e.target.value } : { ...prev, b: e.target.value })} placeholder="添加批注" />
            </div>;
          })}
        </div>
      </section>

      <section className="ev-stage vision-stats" aria-label="检测统计">
        <header className="ev-head"><div><h2>检测统计</h2></div><button type="button" className="button-secondary" disabled={!observations.length} onClick={exportDetectionStats}><Download />导出统计</button></header>
        {observations.length > 0 ? <div className="vision-stats-grid">
          <dl className="vision-stats-summary">
            <div><dt>总帧数</dt><dd><Count value={frameCount} /></dd></div>
            <div><dt>总检测次数</dt><dd><Count value={detectionStats.categories.reduce((sum, [, c]) => sum + c, 0)} /></dd></div>
            <div><dt>活跃轨迹</dt><dd>{tracks.length}</dd></div>
            <div><dt>目标类别</dt><dd>{detectionStats.categories.length}</dd></div>
            <div><dt>丢弃帧</dt><dd>{skipped}</dd></div>
          </dl>
          <figure className="vision-flow"><figcaption>检测数量时间线</figcaption>
            <div role="img" aria-label={`最近 ${buckets.length} 帧的目标数量，最多 ${peak} 个`}>{buckets.map((bucket, i) => <span key={i} title={`${timestamp(bucket.time)} · 人脸 ${bucket.faces} 人物 ${bucket.persons} 物体 ${bucket.objects}`}>
              {(["objects", "persons", "faces"] as const).map((key) => bucket[key] > 0 && <i key={key} data-kind={{ objects: "object", persons: "person", faces: "face" }[key]} style={{ height: `${bucket[key] / peak * 100}%` }} />)}
            </span>)}</div>
          </figure>
          <figure className="vision-bars"><figcaption>目标类别分布</figcaption>
            {detectionStats.categories.slice(0, 6).map(([label, count]) => <p key={label}><span>{label}</span><i data-kind={label === "人脸" ? "face" : label === "人物" ? "person" : "object"} style={{ "--g": count / detectionStats.maxCount } as CSSProperties} /><b>{count}</b></p>)}
          </figure>
          <figure className="vision-bars"><figcaption>人脸检测频率</figcaption>
            {detectionStats.faceFrequency.map(([id, count]) => <p key={id}><span>#{id}</span><i data-kind="face" style={{ "--g": count / Math.max(1, detectionStats.faceFrequency[0][1]) } as CSSProperties} /><b>{count}</b></p>)}
            {!detectionStats.faceFrequency.length && <p className="text-ink-3">暂无人脸数据</p>}
          </figure>
        </div> : <Nil title="开始追踪后显示检测统计" />}
      </section>

      <section className="ev-stage vision-ocr" aria-busy={ocrBusy} aria-label="文字提取 OCR">
        <header className="ev-head"><div><h2>画面文字</h2></div><div className="ev-tools">
          <button type="button" className="icon-button" title="导出文字" aria-label="导出文字" disabled={!ocrResults.length} onClick={exportOcrData}><Download /></button>
          <button type="button" className="button-secondary" disabled={ocrBusy || mediaFailed || busy || !videoRef.current || videoRef.current.readyState < 2} onClick={() => void extractOcrFromFrame()}>{ocrBusy ? <LoaderCircle className="animate-spin" /> : <FileText />}{ocrBusy ? "正在识别当前帧" : "提取当前帧"}</button></div>
        </header>
        {ocrError && <p className="ban bad mx-4" role="alert">{plainError(ocrError)}</p>}
        <div className="vision-ocr-list" aria-live="polite">
          {ocrResults.slice().reverse().slice(0, 20).map((item, i) => <article key={i}>
            <header><b>{timestamp(item.time)}</b><small>{(item.processing_ms / 1000).toFixed(2)} 秒</small></header>
            <p>{item.text || "当前帧未识别到文字"}</p>
            {item.terms.length > 0 && <div>{item.terms.map((term, j) => <span key={j} className="chip" data-type={term.type}><small>{term.type}</small>{term.text}</span>)}</div>}
          </article>)}
          {!ocrResults.length && <Nil title="暂无提取文字"><span>会标出法条、日期、金额和当事人</span></Nil>}
        </div>
      </section>
    </div>

    <section className="ev-shelf vision-library" aria-label="追踪视频样本库">
      <header><h2>本地基准视频<small>{VISION_SAMPLES.length}</small></h2><label className="find ml-auto"><Search /><input value={sampleQuery} onChange={(e) => setSampleQuery(e.target.value)} placeholder="搜索素材或来源" aria-label="搜索追踪素材" /></label></header>
      <div className="vision-library-grid">
        {VISION_SAMPLES.filter((s) => `${s.title} ${s.repository}`.toLowerCase().includes(sampleQuery.toLowerCase())).map((sample) => <button type="button" key={sample.id} aria-pressed={!camera && sample.id === source.id} onClick={() => selectSource(sample)}>
          <b aria-hidden="true">{VISION_SAMPLES.indexOf(sample) + 1}</b><span><strong>{sample.title}</strong><small>{sample.repository} · {sample.license.split("·")[0]}</small></span>{!camera && sample.id === source.id ? <Check /> : <Plus />}
        </button>)}
      </div>
    </section>

    {preview && <div className="vision-modal" role="dialog" aria-modal="true" aria-label="关键帧预览" onClick={(e) => { if (e.target === e.currentTarget) setPreview(null); }} onKeyDown={(e) => { if (e.key === "Escape") setPreview(null); if (e.key === "Tab") { const buttons = e.currentTarget.querySelectorAll<HTMLButtonElement>("button"); const first = buttons[0], last = buttons[buttons.length - 1]; if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); } } }}>
      <div><header><h2>关键帧 · {timestamp(preview.result.timestamp)}</h2><button type="button" className="x" ref={previewClose} aria-label="关闭关键帧预览" onClick={() => setPreview(null)}><X /></button></header>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={preview.url} alt="检测标记关键帧" />
        <footer><p>原始采样帧 SHA-256<code>{preview.result.frame_sha256}</code></p><button type="button" className="button-primary" onClick={() => downloadBlob(preview.blob, `LexFlow-EV-${preview.id.slice(0, 8)}.jpg`)}><Download />导出标记图</button></footer></div>
    </div>}
  </div>;
}

function Parameter({ label, value, min, max, step, disabled, onChange }: { label: string; value: number; min: number; max: number; step: number; disabled?: boolean; onChange: (value: number) => void }) {
  return <label className="vision-parameter" data-disabled={disabled}><span>{label}<b>{value.toFixed(2)}</b></span><input type="range" aria-label={label} min={min} max={max} step={step} value={value} disabled={disabled} style={{ "--v": `${(value - min) / (max - min) * 100}%` } as CSSProperties} onChange={(e) => onChange(Number(e.target.value))} /></label>;
}
