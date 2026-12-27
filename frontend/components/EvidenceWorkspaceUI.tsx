"use client";

import "./evidence.css";

import { ChevronLeft, ChevronRight, Upload } from "lucide-react";
import { useEffect, useState, type CSSProperties, type DragEvent, type PointerEvent, type ReactNode } from "react";
import { Pip, Title, Trio } from "@/components/ui/Display";
import type { DetectionProgress } from "@/lib/forensics";
import type { Tone } from "@/lib/tone";

/** 检测区间对应的颜色：高分＝命中风险，低分＝未见异常，中间＝待复核，其余＝没有结论。 */
export function bandTone(band?: string | null): Tone {
  return band === "high" ? "miss" : band === "low" ? "ok" : band === "uncertain" ? "near" : "none";
}

export function EvidencePageHeader({ title, status, ready, children, action }: {
  title: string; status: string; ready?: boolean; children?: ReactNode; action?: ReactNode;
}) {
  return <header className="page-heading">
    <Title>{title}</Title>
    <div className="acts">{children}<span className="ev-engine" data-ready={Boolean(ready)}><Pip tone={ready ? "ok" : "none"} />{status}</span>{action}</div>
  </header>;
}

export function EvidenceSteps({ state, hasSource }: { state: "source" | "running" | "result"; hasSource: boolean }) {
  const current = state === "result" ? 2 : hasSource ? 1 : 0;
  return <ol className="ev-trail" aria-label="材料处理流程" data-processing={state === "running"}>
    {["选择原件", "本地分析", "核对与导出"].map((title, index) => <li key={title} data-complete={index < current} aria-current={index === current ? "step" : undefined}>
      <Pip tone={index < current ? "ok" : index === current ? "draft" : "none"} />{title}
    </li>)}
  </ol>;
}

/** 处理中的色块：知道总数就一格一格亮，不知道总数就显示已用秒数。 */
export function ProcessingStatus({ active, progress, label, kind = "visual", children }: {
  active: boolean; progress?: DetectionProgress | null; label?: string; kind?: "visual" | "audio" | "ocr" | "compare"; children?: ReactNode;
}) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!active) return;
    const start = performance.now(); setElapsed(0);
    const timer = setInterval(() => setElapsed(Math.floor((performance.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [active]);
  if (!active) return null;
  const total = progress?.total || 0;
  const counting = total > 0;
  const value = counting ? Math.min(100, Math.round(progress!.completed / total * 100)) : undefined;
  const steps = kind === "ocr" ? ["上传与识别", "核对结果"] : kind === "compare" ? ["保留原件", "抽取画面", "逐帧比对", "保存结果"] : ["保留原件", "加载与解码", "模型检测", "保存结果"];
  const phase = kind === "ocr" ? 0 : ["source", "upload", "queued"].includes(progress?.stage || "upload") ? 0
    : ["model", "decode", "speech", "fingerprint"].includes(progress?.stage || "") ? 1 : progress?.stage === "save" ? 3 : 2;
  const name = progress?.label || label || "正在处理材料";
  return <section className="ev-side ev-run" data-kind={kind} data-stage={progress?.stage || "processing"} aria-label="检测进度">
    <div className="ev-run-top" role="status"><Trio small /><strong>{name}</strong></div>
    <p className="ev-count"><b>{counting ? progress!.completed : elapsed}</b><span>{counting ? `/ ${total} ${progress?.unit || "项"}` : "秒"}</span></p>
    <div role="progressbar" aria-label={name} aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      {counting && total <= 48 ? <div className="ev-cells" style={{ "--cols": total <= 12 ? Math.min(total, 6) : 8 } as CSSProperties}>
        {Array.from({ length: total }, (_, index) => <i key={index} data-on={index < progress!.completed} data-now={index === progress!.completed} />)}
      </div> : <div className="ev-wait"><i className={counting ? "" : "free"} style={counting ? { "--w": `${value}%` } as CSSProperties : undefined} /></div>}
    </div>
    <ol className="ev-stages" aria-label="当前处理阶段">{steps.map((step, index) => <li key={step} data-done={index < phase} aria-current={index === phase ? "step" : undefined}>
      <Pip tone={index < phase ? "ok" : index === phase ? "draft" : "none"} />{step}</li>)}</ol>
    {children}
  </section>;
}

export function useFileDrop(onFile: (file?: File) => void, disabled = false) {
  const [dragging, setDragging] = useState(false);
  const isFile = (event: DragEvent<HTMLElement>) => event.dataTransfer.types.includes("Files");
  return { dragging, handlers: {
    onDragEnter(event: DragEvent<HTMLElement>) { if (isFile(event)) { event.preventDefault(); if (!disabled) setDragging(true); } },
    onDragOver(event: DragEvent<HTMLElement>) { if (isFile(event)) { event.preventDefault(); event.dataTransfer.dropEffect = disabled ? "none" : "copy"; } },
    onDragLeave(event: DragEvent<HTMLElement>) { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); },
    onDrop(event: DragEvent<HTMLElement>) { if (!isFile(event)) return; event.preventDefault(); setDragging(false); if (!disabled) onFile(event.dataTransfer.files[0]); },
  } };
}

export function FileDropOverlay({ visible }: { visible: boolean }) {
  return visible ? <div className="ev-over"><span><Upload /><strong>松开以上传原件</strong></span></div> : null;
}

/** 整张卡片都是上传口。art 是各页自己的插图。 */
export function EvidenceDrop({ title, hint, action = "选择文件", art, dragging, disabled, onPick }: {
  title: string; hint: ReactNode; action?: string; art: ReactNode; dragging?: boolean; disabled?: boolean; onPick: () => void;
}) {
  function origin(event: PointerEvent<HTMLButtonElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    event.currentTarget.style.setProperty("--mx", `${event.clientX - box.left}px`);
    event.currentTarget.style.setProperty("--my", `${event.clientY - box.top}px`);
  }
  return <button type="button" className="ev-drop" data-dragging={dragging} disabled={disabled} onClick={onPick} onPointerEnter={origin} onPointerLeave={origin}>
    <span className="ev-drop-art" aria-hidden="true">{art}</span>
    <span className="ev-drop-foot"><span><strong>{title}</strong><small>{hint}</small></span><span className="ev-drop-cta"><Upload />{action}</span></span>
  </button>;
}

export function EvidenceShelf({ label, title, count, filter, pager, foot, children }: {
  label: string; title: string; count: number; filter?: ReactNode; pager?: ReactNode; foot?: ReactNode; children: ReactNode;
}) {
  return <section className="ev-shelf" aria-label={label}>
    <header><h2>{title}<small>{count}</small></h2>{filter}{pager}</header>
    <div className="ev-shelf-grid">{children}</div>{foot}
  </section>;
}

export function ShelfPager({ name, page, pages, onPage }: { name: string; page: number; pages: number; onPage: (page: number) => void }) {
  return <div className="ev-pager">
    <button type="button" className="icon-button" aria-label={`上一组${name}`} disabled={!page} onClick={() => onPage(page - 1)}><ChevronLeft /></button>
    <span>{page + 1} / {pages}</span>
    <button type="button" className="icon-button" aria-label={`下一组${name}`} disabled={page + 1 >= pages} onClick={() => onPage(page + 1)}><ChevronRight /></button>
  </div>;
}

export function SampleCard({ label, title, note, art, icon, selected, disabled, onOpen }: {
  label: string; title: string; note: string; art: ReactNode; icon: ReactNode; selected?: boolean; disabled?: boolean; onOpen: () => void;
}) {
  return <button type="button" className="ev-sample" data-selected={Boolean(selected)} disabled={disabled} onClick={onOpen} aria-label={label}>
    <span className="ev-sample-art">{art}</span>
    <span className="ev-sample-copy"><strong>{title}</strong><small>{note}</small></span>
    <span className="ev-sample-go" aria-hidden="true">{icon}</span>
  </button>;
}
