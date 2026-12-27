"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";
import { preferredMatterId } from "@/lib/content-matters";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Archive, Check, Download, FileText, RotateCw, Save, Scale } from "lucide-react";
import { LoadEvidenceCards } from "@/components/EvidenceCards";
import { bandTone } from "@/components/EvidenceWorkspaceUI";
import { Count, Nil, Pip, Trio } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import type { Tone } from "@/lib/tone";
import { type CaseOverview } from "@/lib/api";
import { downloadForensicFile, forensicRequest, type ForensicRun } from "@/lib/forensics";

const decisions: Record<string, string> = { confirmed: "确认线索记录", needs_more: "需补充材料", rejected: "不采纳检测线索" };
const decisionTone: Record<string, Tone> = { confirmed: "ok", needs_more: "near", rejected: "none" };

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
  return <div className="ev-review" aria-busy={busy}>
    {!reviewOnly && <div className="ev-review-acts">
      <button type="button" className="button-primary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "pdf"), "正在生成 PDF 报告")}><FileText />PDF 报告</button>
      <button type="button" className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "zip"), "正在整理证据包")}><Download />证据包</button>
      <button type="button" className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "json"))}>检测 JSON</button>
      <button type="button" className="button-secondary" disabled={busy} onClick={() => void action(() => downloadForensicFile(run, "original"))}>下载原件</button>
      {run.state === "complete" && <Link className="button-secondary" href={`/legal-docs?forensic=${run.id}&reference=${run.kind === "audio" ? "cn-ai-voice-yin" : run.kind === "video" ? "cn-shanghai-ai-face-copyright" : "cn-bic-ai-image"}`}><Scale />法律研判文书</Link>}
      {run.state === "complete" && <button type="button" className="button-secondary" disabled={busy} aria-expanded={archiveOpen} onClick={() => void action(async () => {
        const rows = await loadCaseOverviews(); const target=preferredMatterId(rows);setCases(rows);setCaseId(target?String(target):"");setArchiveOpen(true);
      })}><Archive />归档到案件</button>}
    </div>}
    {busy && <LoadingState label={busyLabel} />}
    {archiveOpen && <div className="ev-inline"><label className="field"><span>选择案件</span><select value={caseId} onChange={(event) => setCaseId(event.target.value)}><option value="">请选择</option>{cases.map((item) => <option key={item.case.id} value={item.case.id}>{item.case.title}</option>)}</select></label>
      <button type="button" className="button-primary" disabled={!caseId || busy} onClick={() => void action(async () => {
        const archived = await forensicRequest<{ id: number }>(`/runs/${run.id}/archive`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ case_id: Number(caseId), purpose: "真实性初筛" }) });
        setArchiveOpen(false); setMessage(`已归档为证据 #${archived.id}，待人工确认。`);
      })}><Check />确认归档</button><button type="button" className="button-ghost" onClick={() => setArchiveOpen(false)}>取消</button></div>}
    {error && <ErrorState message={error} />}{message && <p role="status" className="ban ok"><Check />{message}</p>}
    {run.state === "complete" && <LoadEvidenceCards key={run.id} path={`/vision/forensics/runs/${run.id}/explanation`} />}
    <details className="ev-more" open={reviewOnly || undefined}><summary>人工复核与记录 {run.reviews?.length ? `（${run.reviews.length} 条）` : ""}</summary>
      <div className="ev-review-form">
        <div><label className="field"><span>复核人</span><input value={reviewer} maxLength={100} onChange={(event) => setReviewer(event.target.value)} placeholder="姓名或内部编号" /></label>
          <label className="field"><span>复核决定</span><select aria-label="复核决定" value={decision} onChange={(event) => setDecision(event.target.value)}>{Object.entries(decisions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
        <label className="field"><span>复核意见</span><textarea value={note} maxLength={5000} onChange={(event) => setNote(event.target.value)} placeholder="写下依据和结论" /></label>
        <button type="button" className="button-primary" disabled={busy || !reviewer.trim() || !note.trim()} onClick={() => void save()}><Save />保存复核意见</button>
        {run.reviews?.length > 0 && <ol className="ev-log">{run.reviews.map((review) => <li key={review.id}><Pip tone={decisionTone[review.decision] || "none"} /><strong>{review.reviewer} · {decisions[review.decision] || review.decision}</strong><time>{new Date(review.created).toLocaleString("zh-CN")}</time><p>{review.note}</p></li>)}</ol>}
      </div>
    </details>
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
  return <section className="ev-records" aria-label="服务端检测记录">
    <header><h2>检测记录<small><Count value={rows.length} /></small></h2><button type="button" className="icon-button" aria-label="刷新" title="刷新" disabled={busy} onClick={() => void load()}><RotateCw className={busy ? "animate-spin" : ""} /></button></header>
    {error && <ErrorState message={error} />}
    {!rows.length && !error && (busy ? <div className="nil" role="status"><Trio /><span>正在读取记录…</span></div> : <Nil title="暂无检测记录" />)}
    {rows.length > 0 && <div className="ev-record-list">{(expanded ? rows : rows.slice(0, 6)).map((row) => <button type="button" className="ev-record" key={row.id} disabled={disabled} aria-pressed={selected?.id === row.id} onClick={async () => {
      const current = ++selection.current; setError("");
      try { const result = await forensicRequest<ForensicRun>(`/runs/${row.id}`); if (active.current && current === selection.current) { setSelected(result); onOpen?.(result); } }
      catch (cause) { if (active.current && current === selection.current) setError(cause instanceof Error ? cause.message : "记录读取失败"); }
    }}><Pip tone={bandTone(row.summary?.band)} /><strong title={row.filename}>{row.filename}</strong><em>{row.summary?.title || (row.state === "failed" ? "检测失败" : "处理中 / 未完成")}</em><small className="col-start-2">{new Date(row.created).toLocaleString("zh-CN")} · {row.kind === "audio" ? "音频" : row.kind === "video" ? "视频" : "图片"}</small></button>)}</div>}
    {rows.length > 6 && <button type="button" className="button-ghost justify-self-center" aria-expanded={expanded} disabled={disabled} onClick={() => setExpanded((value) => !value)}>{expanded ? "收起记录" : `展开全部记录（${rows.length} 条）`}</button>}
    {!onOpen && selected && <div className="ev-record-detail"><h3>{selected.filename}</h3><p>{selected.summary?.title || selected.error}</p><ForensicReview key={selected.id} run={selected} onChange={(updated) => setSelected((current) => current?.id === updated.id ? updated : current)} /></div>}
  </section>;
}
