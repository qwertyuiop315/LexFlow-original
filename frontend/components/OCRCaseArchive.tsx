"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";
import { preferredMatterId } from "@/lib/content-matters";

import Link from "next/link";
import { Archive, Check, LoaderCircle } from "lucide-react";
import { useState } from "react";
import { plainError, api, type CaseOverview, type DocumentItem } from "@/lib/api";

export function OCRCaseArchive({ file, text, sha256, disabled }: { file: File | null; text: string; sha256?: string; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [cases, setCases] = useState<CaseOverview[] | null>(null);
  const [caseId, setCaseId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [savedCase, setSavedCase] = useState<number | null>(null);
  const [savedText, setSavedText] = useState("");
  async function start() {
    setOpen(true); setError("");
    setBusy(true);
    try {
      const result = await loadCaseOverviews();
      const target=preferredMatterId(result,result[0]?.case.id??null);setCases(result);setCaseId(target);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "案件加载失败"); }
    finally { setBusy(false); }
  }
  async function archive() {
    if (!file || !sha256 || !caseId || busy || !text.trim()) return;
    setBusy(true); setError("");
    const data = new FormData(); data.append("file", file); data.append("reviewed_text", text); data.append("source_sha256", sha256);
    try {
      const document = await api<DocumentItem>(`/cases/${caseId}/documents/upload`, { method: "POST", body: data });
      if (document.processing_status !== "ready") throw new Error(document.extraction_error || "原件解析未完成");
      setSavedCase(caseId); setSavedText(text);
    }
    catch (cause) { setError(cause instanceof Error ? cause.message : "归档失败"); }
    finally { setBusy(false); }
  }
  return <section className="ev-foot ocr-archive" aria-label="案件材料">
    {savedCase ? <Link href={`/cases/${savedCase}`} className="button-primary">查看案件</Link> : <button type="button" disabled={disabled || !file || !sha256 || !text.trim()} className="button-primary" onClick={() => void start()}><Archive />归档到案件</button>}
    <Link href="/cases/new" className="button-ghost">新建案件</Link>
    {savedCase && <span className={`chip ${text === savedText ? "ok" : "near"}`} role="status">{text === savedText ? "已归档原件与核对文字" : "归档后有新修改"}</span>}
    {open && !savedCase && <div className="ev-inline w-full">
      {cases?.length ? <><label className="field"><span>目标案件</span><select aria-label="目标案件" value={caseId ?? ""} disabled={busy} onChange={event => setCaseId(Number(event.target.value))}>{cases.map(item => <option key={item.case.id} value={item.case.id}>{item.case.case_no || `#${item.case.id}`} · {item.case.title}</option>)}</select></label><button type="button" className="button-primary" disabled={busy || !caseId || disabled} onClick={() => void archive()}>{busy ? <LoaderCircle className="animate-spin" /> : <Check />}{busy ? "正在归档" : "确认归档"}</button></> : busy ? <span role="status">正在加载案件…</span> : cases ? <span>暂无案件</span> : <button type="button" className="button-secondary" onClick={() => void start()}>重试</button>}
      <button type="button" className="button-ghost" disabled={busy} onClick={() => setOpen(false)}>收起</button>
      {error && <p className="w-full text-miss-2" role="alert">{plainError(error)}</p>}
    </div>}
  </section>;
}
