"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Clipboard, Download, ExternalLink, Maximize2, ScanText, Square, Upload, X } from "lucide-react";
import { OCRSampleLibrary } from "@/components/OCRSampleLibrary";
import { OCRCaseArchive } from "@/components/OCRCaseArchive";
import type { OCRExample } from "@/lib/ocr-examples";
import { EvidenceDrop, EvidencePageHeader, EvidenceSteps, FileDropOverlay, ProcessingStatus, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { Count, Pip } from "@/components/ui/Display";
import { ErrorState } from "@/components/ui/ReasoningUI";
import { API_BASE, apiAccessHeaders } from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
import { MAX_UPLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_LABEL } from "@/lib/upload-policy";

type Line = { text: string; confidence: number; box: number[][] };
type Page = { page: number; method: string; text: string; lines: Line[]; width?: number; height?: number };
type Recognition = {
  raw_text: string; source_sha256: string; processing_ms: number;
  parsed_json: { file_name: string; extraction_method: string; pages: Page[]; requires_review: boolean; ocr_models?: unknown[] };
};
const REVIEW_BELOW = 0.85;
const lowLines = (page?: Page) => page?.lines.filter((line) => line.confidence < REVIEW_BELOW).length || 0;
type Status = { enabled: boolean; ready: boolean; model: string; max_pdf_pages: number; models: { file: string; installed: boolean }[] };

/** 上传口插图：一页纸，几行字带着状态色。 */
function PaperArt() {
  const lines: [number, string?][] = [[62], [88], [94, "ok"], [71], [0], [90], [84, "near"], [95], [53], [0], [92], [78, "miss"], [86], [40]];
  return <span className="ocr-paper">{lines.map(([width, tone], index) => <i key={index} data-tone={tone} style={{ width: `${width}%` }} />)}</span>;
}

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
  const [selectedLine, setSelectedLine] = useState(-1);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const lightbox = useRef<HTMLDialogElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const currentPage = result?.parsed_json.pages[selectedPage];
  const installed = status?.enabled && status.models.every((model) => model.installed);
  const pages = result?.parsed_json.pages || [];
  const lineTotal = pages.reduce((sum, page) => sum + page.lines.length, 0);
  const doubtful = pages.reduce((sum, page) => sum + lowLines(page), 0);
  // 置信分低的排在前面，先核对这些
  const lines = (currentPage?.lines || []).map((line, index) => ({ line, index }))
    .sort((a, b) => Number(a.line.confidence >= REVIEW_BELOW) - Number(b.line.confidence >= REVIEW_BELOW) || a.index - b.index);
  const pdf = Boolean(file?.name.toLowerCase().endsWith(".pdf"));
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
    setFile(next); setSample(null); setResult(null); setText(""); setError(""); setBusy(false); setLoadingSample(false); setSelectedPage(0); setSelectedLine(-1); setCopied(false);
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
      setResult(body); setText(body.raw_text); setSelectedPage(0); setSelectedLine(-1);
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

  function openPage(index: number) { setSelectedPage(index); setSelectedLine(-1); }
  function openLine(index: number) {
    setSelectedLine(index); setShowBoxes(true);
    const box = currentPage?.lines[index]?.box;
    const pane = viewport.current;
    const image = pane?.querySelector("img");
    if (!box || !pane || !image) return;
    pane.scrollTo({ top: box[0][1] * image.offsetHeight - pane.clientHeight / 2.4, behavior: "smooth" });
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

  return <div className="ev ocr" data-state={busy ? "running" : result ? "result" : file ? "ready" : "idle"}>
    <EvidencePageHeader title="文字识别" ready={Boolean(installed)}
      status={installed ? "模型就绪" : status ? status.enabled ? "模型权重未安装" : "本地文字识别未启用" : "正在检查识别引擎"}
      action={(file || busy) && <button type="button" className="button-secondary" disabled={busy} onClick={() => input.current?.click()}><Upload />换一份</button>}>
      <EvidenceSteps state={busy ? "running" : result ? "result" : "source"} hasSource={Boolean(file)} />
    </EvidencePageHeader>
    <input ref={input} type="file" disabled={busy} className="sr-only" aria-label="上传文字识别材料" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(event) => { choose(event.target.files?.[0]); event.target.value = ""; }} />
    {error && <ErrorState message={error} />}

    <div className="ev-board">
      {!file && !busy ? <>
        <div className="grid" {...drop.handlers}>
          <EvidenceDrop title="上传合同扫描件、截图或 PDF" dragging={drop.dragging} onPick={() => input.current?.click()} art={<PaperArt />}
            hint={<>PDF / JPEG / PNG / WebP，最大 {MAX_UPLOAD_SIZE_LABEL}，扫描 PDF 最多 {status?.max_pdf_pages || 50} 页</>} />
        </div>
        <OCRSampleLibrary active={sample?.id} disabled={busy || !installed} onRecognize={(next) => void recognizeSample(next)} />
      </> : <>
        {busy ? <ProcessingStatus active kind="ocr" label={loadingSample ? "读取公开材料" : "PP-OCRv4 正在识别"}>
          <button type="button" className="btn" onClick={cancel}><Square />识别中 · 取消</button>
        </ProcessingStatus> : result ? <aside className="ev-side" data-tone={doubtful ? "near" : "ok"} aria-label="识别结论">
          <p className="ev-count"><b><Count value={doubtful || lineTotal || pages.length} /></b>{doubtful ? "行要核对" : lineTotal ? "行已识别" : "页已提取"}</p>
          <p>{pages.length} 页 · {lineTotal > 0 && `${lineTotal} 行 · `}{(result.processing_ms / 1000).toFixed(2)} 秒 · {result.parsed_json.extraction_method === "native" ? "原生文本提取" : "PP-OCRv4"}</p>
          <div className="ocr-pages" role="group" aria-label="识别页面">{pages.map((page, index) =>
            <button type="button" key={page.page} onClick={() => openPage(index)} aria-pressed={selectedPage === index} aria-label={`第 ${page.page} 页 · ${page.method === "ocr" ? "OCR" : "文本"}`} title={`第 ${page.page} 页 · ${page.method === "ocr" ? "OCR" : "文本"}`}
              data-tone={lowLines(page) ? "near" : "ok"}>{page.page}</button>)}</div>
          {lines.length > 0 ? <ol className="ocr-lines" aria-label={`当前页识别行与置信分数（${lines.length} 行）`}>{lines.map(({ line, index }) => <li key={index}>
            <button type="button" aria-pressed={selectedLine === index} onClick={() => openLine(index)}><Pip tone={line.confidence < REVIEW_BELOW ? "near" : "ok"} /><span>{line.text}</span><b>{line.confidence.toFixed(3)}</b></button>
          </li>)}</ol> : <p>这一页是原生文本，没有逐行分数</p>}
          <details className="ev-more push"><summary>文件与识别记录</summary><dl className="ev-dl"><dt>SHA-256</dt><dd><code>{result.source_sha256}</code></dd>
            {sample && <><dt>{sample.publisher}</dt><dd className="flex gap-4"><a className="underline" href={sample.original} download>原始 PDF</a><a className="underline" href={sample.source} target="_blank" rel="noreferrer">官方来源 <ExternalLink size={12} className="inline" /></a></dd></>}</dl></details>
        </aside> : <aside className="ev-side" aria-label="待识别材料">
          <h2>{file?.name}</h2>
          <p>{pdf ? "PDF 原件" : "图片原件"} · {((file?.size || 0) / 1024 / 1024).toFixed(2)} MB</p>
          <button type="button" className="button-primary push" disabled={!file || !installed} onClick={() => void recognize()}><ScanText />开始文字识别</button>
        </aside>}

        <section className="ev-stage ocr-source" {...drop.handlers} data-dragging={drop.dragging}>
          <FileDropOverlay visible={drop.dragging} />
          <header className="ev-head">
            <div><h2>原始材料</h2><p title={file?.name}>{sample ? `${sample.input_kind} · 第 ${sample.page} 页` : file?.name || "正在读取"}</p></div>
            <div className="ev-tools">
              {Boolean(currentPage?.lines.length) && <button type="button" className="btn sm ev-tog" aria-pressed={showBoxes} onClick={() => setShowBoxes(!showBoxes)}>检测框</button>}
              {!pdf && <button type="button" className="icon-button" disabled={busy || !preview} aria-label="放大原件" title="放大" onClick={() => lightbox.current?.showModal()}><Maximize2 /></button>}
            </div>
          </header>
          <div className="ocr-view" ref={viewport} data-processing={busy}>
            {file && pdf ? <iframe title="PDF 原件预览" src={`${preview}#page=${selectedPage + 1}`} /> :
              file && preview ? <div className="ocr-image">
                {/* Local object URL; preserve the source dimensions for box alignment. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={preview} alt="待识别原图" style={currentPage?.width && currentPage.height ? { aspectRatio: `${currentPage.width}/${currentPage.height}` } : undefined} />
                {showBoxes && currentPage?.width && <svg aria-label="文字检测框" viewBox="0 0 1 1" preserveAspectRatio="none">
                  {currentPage.lines.map((line, index) => <polygon key={index} data-tone={line.confidence < REVIEW_BELOW ? "near" : "ok"} data-on={selectedLine === index} onClick={() => setSelectedLine(index)}
                    points={line.box.map(([x, y]) => `${x},${y}`).join(" ")}><title>{`${line.confidence.toFixed(3)} ${line.text}`}</title></polygon>)}
                </svg>}
              </div> : null}
            {busy && <i className="ev-beam" aria-hidden="true" />}
          </div>
        </section>

        <section className="ev-stage ocr-text" data-result-ready={Boolean(result)} aria-busy={busy}>
          <header className="ev-head">
            <div><h2><label htmlFor="ocr-text">全文</label></h2></div>
            {result && <div className="ev-tools">
              <button type="button" className="btn sm" onClick={() => void copyText()}>{copied ? <Check /> : <Clipboard />}{copied ? "已复制" : "复制"}</button>
              <button type="button" className="btn sm" onClick={() => downloadBlob(new Blob([text], { type: "text/plain;charset=utf-8" }), "LexFlow-OCR.txt")}><Download />文字</button>
              <button type="button" className="btn sm" onClick={exportJSON}><Download />JSON</button>
            </div>}
          </header>
          {result ? <textarea id="ocr-text" value={text} onChange={(event) => { setText(event.target.value); setCopied(false); }} spellCheck={false} />
            : <div className="ocr-blank" data-busy={busy} aria-hidden="true">{[92, 78, 96, 64, 0, 88, 95, 71, 90, 0, 84, 47].map((width, index) => <i key={index} style={{ width: `${width}%`, "--i": index } as React.CSSProperties} />)}</div>}
          {result && <OCRCaseArchive key={file ? `${file.name}-${result.source_sha256}` : "empty"} file={file} text={text} sha256={result.source_sha256} disabled={busy} />}
        </section>
      </>}
    </div>
    {(file || busy) && <OCRSampleLibrary active={sample?.id} disabled={busy || !installed} onRecognize={(next) => void recognizeSample(next)} />}
    <dialog ref={lightbox} className="ocr-lightbox" aria-label="原件放大预览" onClick={event => { if (event.target === event.currentTarget) lightbox.current?.close(); }}><header><strong>{file?.name}</strong><button type="button" className="x" aria-label="关闭原件预览" onClick={() => lightbox.current?.close()}><X /></button></header><div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {preview && <img src={preview} alt="放大后的原始材料" />}
    </div></dialog>
  </div>;
}
