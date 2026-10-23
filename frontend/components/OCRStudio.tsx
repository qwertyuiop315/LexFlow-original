"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Clipboard, Download, ExternalLink, FileText, LoaderCircle, Maximize2, ScanText, Upload, X } from "lucide-react";
import { OCRSampleLibrary } from "@/components/OCRSampleLibrary";
import { OCRCaseArchive } from "@/components/OCRCaseArchive";
import type { OCRExample } from "@/lib/ocr-examples";
import { EvidencePageHeader, EvidenceSteps, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { API_BASE, apiAccessHeaders } from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
import { MAX_UPLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_LABEL } from "@/lib/upload-policy";

type Line = { text: string; confidence: number; box: number[][] };
type Page = { page: number; method: string; text: string; lines: Line[]; width?: number; height?: number };
type Recognition = {
  raw_text: string; source_sha256: string; processing_ms: number;
  parsed_json: { file_name: string; extraction_method: string; pages: Page[]; requires_review: boolean; ocr_models?: unknown[] };
};
type Status = { enabled: boolean; ready: boolean; model: string; max_pdf_pages: number; models: { file: string; installed: boolean }[] };

export function OCRStudio() {
  const [status, setStatus] = useState<Status | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [result, setResult] = useState<Recognition | null>(null);
  const [text, setText] = useState("");
  const [selectedPage, setSelectedPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sample, setSample] = useState<OCRExample | null>(null);
  const [loadingSample, setLoadingSample] = useState(false);
  const [showBoxes, setShowBoxes] = useState(true);
  const [copied, setCopied] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const lightbox = useRef<HTMLDialogElement>(null);
  const currentPage = result?.parsed_json.pages[selectedPage];
  const installed = status?.enabled && status.models.every((model) => model.installed);
  const drop = useFileDrop(choose, busy);

  useEffect(() => {
    const abort = new AbortController();
    fetch(`${API_BASE}/vision/ocr/status`, { headers: apiAccessHeaders(), signal: abort.signal })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || "文字识别服务未就绪");
        setStatus(body);
      }).catch((cause) => { if (!abort.signal.aborted) setError(cause.message); });
    return () => { abort.abort(); generation.current++; controller.current?.abort(); };
  }, []);

  useEffect(() => {
    if (!file) { setPreview(""); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function choose(next?: File) {
    if (!next) return;
    if (!/\.(pdf|jpe?g|png|webp)$/i.test(next.name)) { setError("请选择 PDF、JPEG、PNG 或 WebP 文件。"); return; }
    if (next.size > MAX_UPLOAD_SIZE_BYTES) { setError(`文件超过 ${MAX_UPLOAD_SIZE_LABEL} 上限。`); return; }
    generation.current++; controller.current?.abort();
    setFile(next); setSample(null); setResult(null); setText(""); setError(""); setBusy(false); setLoadingSample(false); setSelectedPage(0); setCopied(false);
  }

  async function performRecognition(target: File, id: number, abort: AbortController) {
    try {
      const digest = await crypto.subtle.digest("SHA-256", await target.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
      if (id !== generation.current || abort.signal.aborted) return;
      const data = new FormData(); data.append("file", target);
      const response = await fetch(`${API_BASE}/vision/ocr/recognize`, {
        method: "POST", body: data, headers: apiAccessHeaders(), signal: abort.signal,
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "文字识别失败");
      if (id !== generation.current) return;
      if (body.source_sha256 !== sha256) throw new Error("识别原件校验失败");
      setResult(body); setText(body.raw_text); setSelectedPage(0);
    } catch (cause) {
      if (id === generation.current && !abort.signal.aborted) setError(cause instanceof Error ? cause.message : "文字识别失败");
    } finally { if (id === generation.current) { setBusy(false); setLoadingSample(false); } }
  }

  async function recognize() {
    if (!file || busy) return;
    const id = ++generation.current;
    const abort = new AbortController(); controller.current = abort;
    setBusy(true); setError(""); setResult(null); setText(""); setCopied(false);
    await performRecognition(file, id, abort);
  }

  async function recognizeSample(next: OCRExample) {
    if (busy || !installed) return;
    controller.current?.abort();
    const id = ++generation.current;
    const abort = new AbortController(); controller.current = abort;
    setBusy(true); setLoadingSample(true); setError(""); setResult(null); setText(""); setFile(null); setSample(next); setCopied(false); setSelectedPage(0);
    try {
      const response = await fetch(next.path, { signal: abort.signal });
      if (!response.ok) throw new Error("公开材料读取失败");
      const blob = await response.blob();
      const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
      if (id !== generation.current || abort.signal.aborted) return;
      if (sha256 !== next.sha256) throw new Error("公开材料校验失败");
      const target = new File([blob], next.file_name, { type: "image/png" });
      setFile(target); setLoadingSample(false);
      await performRecognition(target, id, abort);
    } catch (cause) {
      if (id === generation.current && !abort.signal.aborted) setError(cause instanceof Error ? cause.message : "公开材料读取失败");
    } finally { if (id === generation.current) { setBusy(false); setLoadingSample(false); } }
  }

  async function copyText() {
    try { await navigator.clipboard.writeText(text); setCopied(true); }
    catch { setError("剪贴板不可用，请导出文字"); }
  }

  function cancel() { generation.current++; controller.current?.abort(); setBusy(false); setLoadingSample(false); }
  function exportJSON() {
    if (!result) return;
    downloadBlob(new Blob([JSON.stringify({ ...result, reviewed_text: text, text_modified: text !== result.raw_text }, null, 2)], { type: "application/json" }), "LexFlow-OCR.json");
  }

  return <div className="ocr-studio">
    <EvidencePageHeader  title="文字识别"  icon={ScanText}
      ready={Boolean(installed)} status={installed ? "模型就绪" : status ? status.enabled ? "模型权重未安装" : "本地文字识别未启用" : "正在检查识别引擎"} />
    <EvidenceSteps state={busy ? "running" : result ? "result" : "source"} hasSource={Boolean(file)} />
    <OCRSampleLibrary active={sample?.id} disabled={busy || !installed} onRecognize={(next) => void recognizeSample(next)} />
    <ProcessingStatus active={busy} kind="ocr" label={loadingSample ? "读取公开材料" : "PP-OCRv4 正在识别"} />

    {error && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}

    <div className="ocr-workspace">
      <section className="ocr-material-panel" {...drop.handlers} data-dragging={drop.dragging}>
        <FileDropOverlay visible={drop.dragging} />
        <header className="evidence-panel-heading">
          <h2><FileText size={17} />原始材料</h2>
          <button className="button-secondary" disabled={busy} onClick={() => input.current?.click()}><Upload size={15} />选择文件</button>
          <input ref={input} type="file" disabled={busy} className="sr-only" aria-label="上传文字识别材料" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(event) => { choose(event.target.files?.[0]); event.target.value = ""; }} />
        </header>
        {file && <div className="ocr-view-toolbar"><span>{sample ? `${sample.input_kind} · 第 ${sample.page} 页` : file.name.toLowerCase().endsWith(".pdf") ? "PDF 原件" : "图片原件"}</span><div>
          {!file.name.toLowerCase().endsWith(".pdf") && <button disabled={busy || !preview} aria-label="放大原件" onClick={() => lightbox.current?.showModal()}><Maximize2 size={14} />放大</button>}
          <button disabled={!currentPage?.lines.length} aria-pressed={showBoxes} onClick={() => setShowBoxes(!showBoxes)}><ScanText size={14} />检测框</button>
        </div></div>}
        <div className="ocr-preview" data-processing={busy}>
          {busy && <div className="media-scan-overlay" aria-hidden="true"><i /><span><LoaderCircle size={16} className="animate-spin" />正在识别原件文字</span></div>}
          {!file ? <button disabled={busy} onClick={() => input.current?.click()} className="ocr-dropzone">
            <span className="ocr-dropzone-icon"><ScanText size={32} /></span>
            <strong>上传合同扫描件、截图或 PDF</strong>
            <small>PDF / JPEG / PNG / WebP · 最大 {MAX_UPLOAD_SIZE_LABEL}<br />扫描 PDF 最多 50 页</small>
          </button> : file.name.toLowerCase().endsWith(".pdf") ?
            <iframe className="h-[560px] w-full rounded-lg border border-line bg-white" title="PDF 原件预览" src={`${preview}#page=${selectedPage + 1}`} /> :
            <div className="relative w-full" style={currentPage?.width && currentPage.height ? { maxWidth: `${560 * currentPage.width / currentPage.height}px` } : undefined}>
              {/* Local object URL; preserve the source dimensions for box alignment. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={preview} alt="待识别原图" className="block max-h-[560px] w-full object-contain" style={currentPage?.width && currentPage.height ? { aspectRatio: `${currentPage.width}/${currentPage.height}` } : undefined} />
              {showBoxes && currentPage?.width && <svg aria-label="文字检测框" viewBox="0 0 1 1" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
                {currentPage.lines.map((line, index) => <polygon key={index} points={line.box.map(([x, y]) => `${x},${y}`).join(" ")} fill="rgba(16,185,129,0.06)" stroke={line.confidence < 0.85 ? "#d97706" : "#059669"} strokeWidth="0.0015" />)}
              </svg>}
            </div>}
        </div>
        <footer className="ocr-material-footer">
          <span className="max-w-[60%] truncate text-xs text-slate-500" title={file?.name}>{file?.name || "待选择材料"}</span>
          {busy ? <button className="button-secondary" onClick={cancel}><LoaderCircle size={15} className="animate-spin" />识别中 · 取消</button> :
            <button className="button-primary" disabled={!file || !installed} onClick={() => void recognize()}><ScanText size={16} />开始文字识别</button>}
        </footer>
      </section>

      <section className="ocr-result-panel" data-result-ready={Boolean(result)} aria-busy={busy}>
        <header className="evidence-panel-heading">
          <h2><ScanText size={17} />识别结果</h2>
          <div className="ocr-export-actions">
            <button className="button-ghost text-xs" disabled={!result} onClick={() => void copyText()}>{copied ? <Check size={14} /> : <Clipboard size={14} />}{copied ? "已复制" : "复制"}</button>
            <button className="button-ghost text-xs" disabled={!result} onClick={() => downloadBlob(new Blob([text], { type: "text/plain;charset=utf-8" }), "LexFlow-OCR.txt")}><Download size={14} />文字</button>
            <button className="button-ghost text-xs" disabled={!result} onClick={exportJSON}><Download size={14} />JSON</button>
          </div>
        </header>
        <div className="ocr-result-body">
          {result ? <>
            <div className="flex flex-wrap gap-2 text-xs text-slate-500"><span>{result.parsed_json.pages.length} 页</span><span>·</span><span>{(result.processing_ms / 1000).toFixed(2)} 秒</span><span>·</span><span>{result.parsed_json.extraction_method === "native" ? "原生文本提取" : "PP-OCRv4"}</span></div>
            <div className="flex flex-wrap gap-2" aria-label="识别页面">{result.parsed_json.pages.map((page, index) =>
              <button key={page.page} onClick={() => setSelectedPage(index)} aria-pressed={selectedPage === index} className={`rounded-md border px-3 py-1.5 text-xs ${selectedPage === index ? "border-emerald-500 bg-emerald-50 text-emerald-800" : "border-line text-slate-500"}`}>第 {page.page} 页 · {page.method === "ocr" ? "OCR" : "文本"}</button>)}</div>
            <details className="rounded-lg border border-line p-3 text-xs"><summary className="cursor-pointer font-medium text-slate-600">当前页识别行与置信分数（{currentPage?.lines.length || 0} 行）</summary>
              <div className="mt-3 max-h-48 space-y-2 overflow-auto">{currentPage?.lines.map((line, index) => <div key={index} className="flex justify-between gap-3"><span>{line.text}</span><span className={`shrink-0 tabular-nums ${line.confidence < 0.85 ? "text-amber-600" : "text-emerald-700"}`}>{line.confidence.toFixed(3)}</span></div>)}{!currentPage?.lines.length && <p className="text-slate-500">原生文本</p>}</div>
            </details>
          </> : <div className="ocr-result-placeholder"><span><ScanText size={20} /></span><p>{busy ? "正在识别原件中的文字…" : "待识别"}</p>{busy && <div className="processing-text-lines" aria-hidden="true"><i /><i /><i /></div>}</div>}
          <label className="block text-xs font-medium text-slate-600" htmlFor="ocr-text">全文</label>
          <textarea id="ocr-text" className="min-h-[330px] w-full resize-y rounded-lg border border-line bg-slate-50 p-4 text-sm leading-7 text-ink focus:border-emerald-500 focus:outline-none" value={text} onChange={(event) => { setText(event.target.value); setCopied(false); }} disabled={!result} placeholder="识别文字将在这里显示" />
          {result && <details className="ocr-source-details"><summary>文件与识别记录</summary><code>SHA-256: {result.source_sha256}</code>{sample && <div><a href={sample.original} download><Download size={13} />原始 PDF</a><a href={sample.source} target="_blank" rel="noreferrer"><ExternalLink size={13} />官方来源</a><span>{sample.publisher}</span></div>}</details>}
          
        </div>
      </section>
    </div>
    <dialog ref={lightbox} className="ocr-lightbox" aria-label="原件放大预览" onClick={event => { if (event.target === event.currentTarget) lightbox.current?.close(); }}><header><strong>{file?.name}</strong><button className="icon-button" aria-label="关闭原件预览" onClick={() => lightbox.current?.close()}><X size={20} /></button></header><div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {preview && <img src={preview} alt="放大后的原始材料" />}
    </div></dialog>
    <OCRCaseArchive key={file ? `${file.name}-${result?.source_sha256 || "pending"}` : "empty"} file={file} text={text} sha256={result?.source_sha256} disabled={busy || !result} />
  </div>;
}
