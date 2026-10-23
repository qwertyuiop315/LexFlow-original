"use client";

import { Check, FileCheck2, ScanLine, Upload, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import type { DetectionProgress } from "@/lib/forensics";

export function ProcessingStatus({ active, progress, label, kind = "visual" }: {
  active: boolean; progress?: DetectionProgress | null; label?: string; kind?: "visual" | "audio" | "ocr";
}) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!active) return;
    const start = performance.now(); setElapsed(0);
    const timer = setInterval(() => setElapsed(Math.floor((performance.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [active]);
  if (!active) return null;
  const counting = Boolean(progress?.total);
  const value = progress && counting ? Math.min(100, Math.round(progress.completed / progress.total * 100)) : undefined;
  const steps = kind === "ocr" ? ["上传与识别", "核对结果"] : ["保留原件", "加载与解码", "模型检测", "保存结果"];
  const phase = kind === "ocr" ? 0 : ["source", "upload", "queued"].includes(progress?.stage || "upload") ? 0
    : ["model", "decode", "speech"].includes(progress?.stage || "") ? 1 : progress?.stage === "save" ? 3 : 2;
  return <section className="processing-status" data-kind={kind} data-stage={progress?.stage || "processing"} aria-label="检测进度">
    <div className="processing-status-top"><span className="processing-orbit" aria-hidden="true"><ScanLine size={19} /></span>
      <div role="status"><strong>{progress?.label || label || "正在处理材料"}</strong>{counting && <small>{`已完成 ${progress!.completed} / ${progress!.total} ${progress?.unit || "项"}`}</small>}</div>
      <time aria-hidden="true">{elapsed}<small>秒</small></time></div>
    <div className="processing-meter" role="progressbar" aria-label={progress?.label || label || "材料处理进度"} aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <i className={counting ? "" : "processing-indeterminate"} style={counting ? { width: `${value}%` } : undefined} /></div>
    <ol className="processing-stages" aria-label="当前处理阶段">{steps.map((step, index) => <li key={step} data-done={index < phase} aria-current={index === phase ? "step" : undefined}><i />{step}</li>)}</ol>
    
  </section>;
}

export function EvidenceTabBar({ activeIndex, label, children }: { activeIndex: number; label: string; children: ReactNode }) {
  const root = useRef<HTMLElement>(null);
  const indicator = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const nav = root.current;
    if (!nav) return;
    function measure() {
      const button = nav?.querySelectorAll<HTMLButtonElement>(":scope > button")[activeIndex];
      if (!button || !indicator.current || !nav) return;
      indicator.current.style.width = `${button.offsetWidth}px`;
      indicator.current.style.transform = `translateX(${button.offsetLeft}px)`;
      nav.dataset.indicatorReady = "true";
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(nav);
    return () => observer.disconnect();
  }, [activeIndex]);
  return <nav ref={root} className="lab-tabs evidence-tab-bar" aria-label={label}>
    <span ref={indicator} className="evidence-tab-indicator" aria-hidden="true" />{children}
  </nav>;
}

export function EvidencePageHeader({ title, status, ready, action }: {
  eyebrow?: string; title: string; description?: string; icon: LucideIcon;
  status: string; ready?: boolean; action?: ReactNode;
}) {
  return <header className="evidence-page-heading">
    <div className="evidence-heading-copy"><h1>{title}</h1></div>
    <div className="evidence-heading-actions"><span className="evidence-engine-status" data-ready={ready}><i />{status}</span>{action}</div>
  </header>;
}

export function EvidenceSteps({ state, hasSource }: { state: "source" | "running" | "result"; hasSource: boolean }) {
  const current = state === "result" ? 2 : hasSource ? 1 : 0;
  const steps = [{ title: "选择原件", icon: Upload },
    { title: "本地分析", icon: ScanLine },
    { title: "核对与导出", icon: FileCheck2 }];
  return <ol className="evidence-steps" aria-label="材料处理流程" data-processing={state === "running"}>
    {steps.map((step, index) => {
      const Icon = step.icon;
      return <li key={step.title} data-complete={index < current} aria-current={index === current ? "step" : undefined}>
        <span className="evidence-step-icon">{index < current ? <Check size={17} /> : <Icon size={17} />}</span>
        <span><strong>{step.title}</strong></span><b aria-hidden="true">0{index + 1}</b>
      </li>;
    })}
  </ol>;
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
  return visible ? <div className="file-drop-overlay"><span><Upload size={26} /><strong>松开以上传原件</strong></span></div> : null;
}
