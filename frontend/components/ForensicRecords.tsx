"use client";

import { LoadEvidenceCards } from "@/components/EvidenceCards";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { preferredMatterId } from "@/lib/content-matters";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Archive, Download, FileText, LoaderCircle, RotateCw, Save } from "lucide-react";
import { type CaseOverview } from "@/lib/api";
import { downloadForensicFile, forensicRequest, type ForensicRun } from "@/lib/forensics";

const decisions: Record<string, string> = { confirmed: "确认线索记录", needs_more: "需补充材料", rejected: "不采纳检测线索" };

export function ForensicReview({ run, onChange, reviewOnly = false }: {
  run: ForensicRun; onChange?: (run: ForensicRun) => void; reviewOnly?: boolean;
}) {
  const [reviewer, setReviewer] = useState("");
  const [note, setNote] = useState("");
  const [decision, setDecision] = useState("needs_more");
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [cases, setCases] = useState<CaseOverview[]>([]);
  const [caseId, setCaseId] = useState("");
  const [archiveOpen, setArchiveOpen] = useState(false);
  useEffect(() => { setMessage(""); setError(""); }, [run.id]);
  async function action(work: () => Promise<void>, label = "正在处理") {
    setBusy(true); setBusyLabel(label); setError(""); setMessage("");
    try { await work(); } catch (cause) { setError(cause instanceof Error ? cause.message : "操作失败"); }
    finally { setBusy(false); }
  }
  async function save() {
    await action(async () => {
      await forensicRequest(`/runs/${run.id}/reviews`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reviewer: reviewer.trim(), decision, note: note.trim() }) });
      const updated = await forensicRequest<ForensicRun>(`/runs/${run.id}`);
      onChange?.(updated); setNote(""); setMessage("已保存");
    });
  }
  return <div className="forensic-record-review" aria-busy={busy}>
    {run.state === "complete" && <LoadEvidenceCards key={run.id} path={`/vision/forensics/runs/${run.id}/explanation`} />}
    {busy && <p className="forensic-action-progress" role="status"><LoaderCircle size={16} className="animate-spin" />{busyLabel}</p>}
    {!reviewOnly && <div className="forensic-record-actions">
      <button className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "pdf"), "正在生成 PDF 报告")}><FileText size={15} />PDF 报告</button>
      <button className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "zip"), "正在整理证据包")}><Download size={15} />证据包</button>
      <button className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "json"))}>检测 JSON</button>
      <button className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "original"))}>下载原件</button>
      {run.state === "complete" && <Link className="button-secondary" href={`/legal-docs?forensic=${run.id}&reference=${run.kind === "audio" ? "cn-ai-voice-yin" : run.kind === "video" ? "cn-shanghai-ai-face-copyright" : "cn-bic-ai-image"}`}><FileText size={15} />法律研判文书</Link>}
      {run.state === "complete" && <button className="button-secondary" disabled={busy} onClick={() => void action(async () => {
        const rows = await loadCaseOverviews(); const target=preferredMatterId(rows);setCases(rows);setCaseId(target?String(target):"");setArchiveOpen(true);
      })}><Archive size={15} />归档到案件</button>}
    </div>}
    {archiveOpen && <div className="forensic-archive-inline"><label>选择案件<select value={caseId} onChange={(event) => setCaseId(event.target.value)}><option value="">请选择</option>{cases.map((item) => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}</select></label>
      <button className="button-primary" disabled={!caseId || busy} onClick={() => void action(async () => {
        const archived = await forensicRequest<{ id: number }>(`/runs/${run.id}/archive`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ case_id: Number(caseId), purpose: "真实性初筛" }) });
        setArchiveOpen(false); setMessage(`已归档为证据 #${archived.id}，待人工确认。`);
      })}>确认归档</button><button className="button-secondary" onClick={() => setArchiveOpen(false)}>取消</button></div>}
    <details className="forensic-review-editor" open={reviewOnly || undefined}><summary>人工复核与记录 {run.reviews?.length ? `（${run.reviews.length} 条）` : ""}</summary>
      
      <div className="forensic-review-fields"><label>复核人<input value={reviewer} maxLength={100} onChange={(event) => setReviewer(event.target.value)} placeholder="姓名或内部编号" /></label>
        <label>复核决定<select aria-label="复核决定" value={decision} onChange={(event) => setDecision(event.target.value)}>{Object.entries(decisions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
      <label>复核意见<textarea value={note} maxLength={5000} onChange={(event) => setNote(event.target.value)} placeholder="复核意见" /></label>
      <button className="button-primary" disabled={busy || !reviewer.trim() || !note.trim()} onClick={() => void save()}>{busy ? <LoaderCircle size={15} className="animate-spin" /> : <Save size={15} />}保存复核意见</button>
      <ol className="forensic-review-log">{run.reviews?.map((review) => <li key={review.id}><strong>{review.reviewer} · {decisions[review.decision] || review.decision}</strong><time>{new Date(review.created).toLocaleString("zh-CN")}</time><p>{review.note}</p></li>)}</ol>
    </details>
    {error && <p role="alert" className="forensic-message-error">{error}</p>}{message && <p role="status" className="forensic-message-success">{message}</p>}
  </div>;
}

export function ForensicRecords({ kind, onOpen, refreshKey = "", disabled = false }: { kind?: "audio"; onOpen?: (run: ForensicRun) => void; refreshKey?: string; disabled?: boolean }) {
  const [rows, setRows] = useState<ForensicRun[]>([]);
  const [selected, setSelected] = useState<ForensicRun | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef(true);
  const [expanded, setExpanded] = useState(false);
  const selection = useRef(0);
  const loading = useRef(0);
  async function load() {
    const current = ++loading.current;
    setBusy(true); setError("");
    try { const result = await forensicRequest<ForensicRun[]>(`/runs${kind ? `?kind=${kind}` : ""}`); if (active.current && current === loading.current) setRows(result); }
    catch (cause) { if (active.current && current === loading.current) setError(cause instanceof Error ? cause.message : "记录读取失败"); }
    finally { if (active.current && current === loading.current) setBusy(false); }
  }
  useEffect(() => { active.current = true; return () => { active.current = false; selection.current++; loading.current++; }; }, []);
  useEffect(() => { void load(); }, [kind, refreshKey]);
  return <section className="forensic-history" aria-label="服务端检测记录">
    <header><div><h2>检测记录</h2></div><button className="button-secondary" disabled={busy} onClick={() => void load()}><RotateCw size={14} />刷新</button></header>
    {error && <p role="alert" className="forensic-message-error">{error}</p>}
    {!rows.length && <p className="forensic-history-empty">{busy ? "正在读取记录…" : "暂无检测记录"}</p>}
    <div className="forensic-history-list">{(expanded ? rows : rows.slice(0, 6)).map((row) => <button key={row.id} disabled={disabled} aria-pressed={selected?.id === row.id} onClick={async () => {
      const current = ++selection.current; setError("");
      try { const result = await forensicRequest<ForensicRun>(`/runs/${row.id}`); if (active.current && current === selection.current) { setSelected(result); onOpen?.(result); } }
      catch (cause) { if (active.current && current === selection.current) setError(cause instanceof Error ? cause.message : "记录读取失败"); }
    }}><span><strong>{row.filename}</strong><small>{new Date(row.created).toLocaleString("zh-CN")} · {row.kind === "audio" ? "音频" : row.kind === "video" ? "视频" : "图片"}</small></span><span>{row.summary?.title || (row.state === "failed" ? "检测失败" : "处理中 / 未完成")}</span></button>)}</div>
    {rows.length > 6 && <div className="forensic-history-more"><button type="button" className="button-secondary" aria-expanded={expanded} disabled={disabled} onClick={() => setExpanded((value) => !value)}>{expanded ? "收起记录" : `展开全部记录（${rows.length} 条）`}</button></div>}
    {!onOpen && selected && <div className="forensic-history-detail"><h3>{selected.filename}</h3><p>{selected.summary?.title || selected.error}</p><ForensicReview key={selected.id} run={selected} onChange={(updated) => setSelected((current) => current?.id === updated.id ? updated : current)} /></div>}
  </section>;
}
