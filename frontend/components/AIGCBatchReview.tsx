"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ClipboardCheck, Download, Play, RotateCcw, Save, Square, Trash2, Upload, X } from "lucide-react";
import { runAnalysis, exportableResult, medianScore, verdictLabel, type Source, type Result } from "@/lib/aigc-analysis";
import { downloadBlob } from "@/lib/local-vision";
import { newRecord, readRecords, writeRecords, REVIEW_LABELS, type ReviewRecord, type ReviewStatus } from "@/lib/aigc-records";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { ForensicRecords } from "@/components/ForensicRecords";

export type BatchItem = { id: string; source: Source; file?: File; status: "queued" | "running" | "done" | "failed" | "cancelled"; progress: number; stage?: string; result?: Result; error?: string };
const STATUS = { queued: "待分析", running: "分析中", done: "已完成", failed: "失败", cancelled: "已停止" };
export function AIGCBatchReview({ mode, items, setItems, pendingSave, onSaved, onAddFiles, onOpenLibrary, onBusyChange }: {
  mode: "batch" | "review"; items: BatchItem[]; setItems: (update: (items: BatchItem[]) => BatchItem[]) => void;
  pendingSave: Result | null; onSaved: () => void; onAddFiles: (files: File[]) => void; onOpenLibrary: () => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const [records, setRecords] = useState<ReviewRecord[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [frames, setFrames] = useState(6);
  const [editing, setEditing] = useState<ReviewRecord | null>(null);
  const controller = useRef<AbortController | null>(null);
  const active = useRef(false);
  const confirm = useConfirmation();
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try { setRecords(readRecords()); } catch { setError("本地复核记录无法读取；不会覆盖原记录。"); }
    return () => { active.current = false; controller.current?.abort(); };
  }, []);
  useEffect(() => {
    if (mode !== "review") return;
    try { setRecords(readRecords()); } catch { setError("本地复核记录无法读取；不会覆盖原记录。"); }
  }, [mode]);
  useEffect(() => {
    if (!pendingSave) return;
    if (pendingSave.server_run) { setNotice("检测结果和原件已保存在本机，请在下方本地记录中添加复核意见。"); onSaved(); return; }
    try {
      const latest = readRecords();
      if (!latest.some((r) => r.id === pendingSave.id)) latest.unshift(newRecord(pendingSave));
      writeRecords(latest); setRecords(latest); setNotice("已保存到当前浏览器；不保存原始视频或图片。");
      onSaved();
    } catch (e) { setError(e instanceof Error ? e.message : "本地保存失败。"); onSaved(); }
  }, [pendingSave, onSaved]);

  function persist(next: ReviewRecord[]) {
    try { writeRecords(next); setRecords(next); setError(""); return true; }
    catch (e) { setError(e instanceof Error ? e.message : "存储空间不足，保存失败。"); return false; }
  }
  function patch(id: string, update: Partial<BatchItem>) {
    setItems((previous) => previous.map((item) => item.id === id ? { ...item, ...update } : item));
  }
  function stop() { active.current = false; controller.current?.abort(); }
  async function run() {
    if (active.current) return;
    const queue = items.filter((i) => i.status === "queued" || i.status === "cancelled");
    if (!queue.length) return;
    setError(""); active.current = true; setBusy(true); onBusyChange(true);
    for (const item of queue) {
      if (!active.current) break;
      const abort = new AbortController(); controller.current = abort;
      patch(item.id, { status: "running", error: "", progress: 0, result: undefined });
      try {
        const result = await runAnalysis({
          source: item.source, engine: item.source.engine === "face" ? "face" : item.source.kind === "video" ? "verify" : "general",
          framesCount: frames, file: item.file, signal: abort.signal,
          onStage: (stage, progress) => { if (!abort.signal.aborted) patch(item.id, { stage, progress }); },
        });
        if (!abort.signal.aborted) patch(item.id, { status: "done", result, progress: 100 });
      } catch (cause) {
        patch(item.id, { status: abort.signal.aborted ? "cancelled" : "failed",
          error: abort.signal.aborted ? "" : cause instanceof Error ? cause.message : "分析失败" });
      }
    }
    active.current = false; controller.current = null; setBusy(false); onBusyChange(false);
  }
  function exportBatch() {
    downloadBlob(new Blob([JSON.stringify({ schema: "lexflow.aigc.batch.v1", created: new Date().toISOString(),
      items: items.map((i) => ({ id: i.id, title: i.source.title, status: i.status, error: i.error, result: i.result ? exportableResult(i.result) : null })),
    }, null, 2)], { type: "application/json" }), "LexFlow-batch.json");
  }
  function exportReviews() {
    const csvCell = (value: unknown) => {
      let text = String(value ?? "");
      if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
      return `"${text.replaceAll('"', '""')}"`;
    };
    const rows = [["记录", "文件", "模型", "模型分数中位数", "模型结论", "复核状态", "备注", "SHA-256", "时间"],
      ...records.map((r) => [r.id, r.result.source.title, r.result.model.name, medianScore(r.result.frames).toFixed(6),
        verdictLabel(r.result), REVIEW_LABELS[r.status], r.note, r.result.sha256, r.updated])];
    downloadBlob(new Blob(["\uFEFF" + rows.map((r) => r.map(csvCell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }), "LexFlow-review.csv");
  }
  const comparisons = records.filter((r) => selected.includes(r.id));
  return <div className="aigc-operations">
    {notice && <div className="lab-notice" role="status"><Check size={15} />{notice}<button title="关闭通知" aria-label="关闭通知" onClick={() => setNotice("")}><X size={14} /></button></div>}
    {error && <div className="aigc-error" role="alert">{error}<button aria-label="关闭记录错误" onClick={() => setError("")}><X size={14} /></button></div>}
    {mode === "review" && <ForensicRecords refreshKey={mode} />}
    {mode === "batch" ? <>
      <div className="lab-section-heading"><div><span>串行执行</span><h2>批量分析任务</h2></div><span>{items.filter((i) => i.status === "done").length} / {items.length} 已完成</span></div>
      <div className="lab-toolbar">
        <input ref={input} className="sr-only" type="file" multiple aria-label="批量上传分析文件" accept="video/*,.jpg,.jpeg,.png,.webp,.mov,.mkv,.avi" onChange={(e) => { onAddFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
        <button className="button-secondary" disabled={busy} onClick={() => input.current?.click()}><Upload size={15} />批量上传</button>
        <button className="button-secondary" disabled={busy} onClick={onOpenLibrary}>选择基准样本</button>
        <select aria-label="批量采样帧数" value={frames} disabled={busy} onChange={(e) => setFrames(Number(e.target.value))}><option value={6}>6 帧</option><option value={12}>12 帧</option><option value={24}>24 帧</option></select>
        <button className="button-primary" disabled={!items.some((i) => ["queued", "cancelled"].includes(i.status)) && !busy} onClick={() => busy ? stop() : void run()}>{busy ? <Square size={15} /> : <Play size={15} />}{busy ? "停止队列" : "运行队列"}</button>
        <button className="icon-button" title="导出批量结果" aria-label="导出批量结果" disabled={!items.length || busy} onClick={exportBatch}><Download size={17} /></button>
      </div>
      <div className="lab-queue">
        {items.map((item, index) => <article key={item.id} data-state={item.status}>
          <span className="lab-sequence">{String(index + 1).padStart(2, "0")}</span>
          <div className="lab-queue-copy"><strong>{item.source.title}</strong><small>{item.source.repository} · {item.source.kind === "video" ? "视频核验" : item.source.engine === "face" ? "人脸深伪" : "图片核验"} · {item.stage && item.status === "running" ? item.stage : STATUS[item.status]}</small>
            {item.error && <p role="alert">{item.error}</p>}
            {item.status === "running" && <progress max={100} value={item.progress} aria-label={`${item.source.title}进度`} />}
          </div>
          <div className="lab-queue-value">{item.result ? <><strong>{item.result.frames.length ? medianScore(item.result.frames).toFixed(3) : "—"}</strong><small>{verdictLabel(item.result)}</small></> : <span>{STATUS[item.status]}</span>}</div>
          {item.result && <button className="icon-button" aria-label={`保存${item.source.title}复核记录`} title="保存复核记录" disabled={busy} onClick={() => {
            if (item.result!.server_run) { setNotice("原件与检测结果已保存，可在“复核记录”中继续复核。"); return; }
            try { const latest = readRecords(); if (!latest.some((r) => r.id === item.result!.id)) latest.unshift(newRecord(item.result!)); if (persist(latest)) setNotice("已保存复核记录。"); } catch { setError("无法读取已有记录，保存已取消。"); }
          }}><Save size={16} /></button>}
          {item.status === "failed" && <button className="icon-button" title="重新排队" aria-label={`重试${item.source.title}`} disabled={busy} onClick={() => patch(item.id, { status: "queued", error: "" })}><RotateCcw size={16} /></button>}
          <button className="icon-button" title="移除任务" aria-label={`移除任务${item.source.title}`} disabled={busy} onClick={() => {
            if (item.file) URL.revokeObjectURL(item.source.path);
            setItems((queue) => queue.filter((i) => i.id !== item.id));
          }}><X size={16} /></button>
        </article>)}
        {!items.length && <div className="lab-empty"><ClipboardCheck size={28} /><strong>批量队列为空</strong><span>0 / 8 个任务</span></div>}
      </div>
    </> : <>
      {records.length > 0 && <><div className="lab-section-heading"><div><span>浏览器记录</span><h2>旧版复核记录</h2></div><span>{records.length} / 30 条</span></div>
      <div className="lab-toolbar"><select aria-label="复核状态筛选" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="all">全部状态</option>{Object.entries(REVIEW_LABELS).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select>
        <button className="button-secondary" disabled={!records.length} onClick={exportReviews}><Download size={15} />导出复核清单</button>
        <span>仅保存分数、哈希和备注，不保存原始媒体</span>
      </div>
      <div className="lab-records">{records.filter((r) => filter === "all" || r.status === filter).map((record) => <article key={record.id}>
        <input type="checkbox" checked={selected.includes(record.id)} aria-label={`对比${record.result.source.title}`} disabled={!selected.includes(record.id) && selected.length >= 2} onChange={(e) => setSelected((list) => e.target.checked ? [...list, record.id] : list.filter((id) => id !== record.id))} />
        <div><strong>{record.result.source.title}</strong><small>{record.result.model.name} · {new Date(record.result.created).toLocaleString("zh-CN")}</small></div>
        <span className="lab-status">{REVIEW_LABELS[record.status]}</span>
        <strong className="lab-score" title="未校准模型分数">{medianScore(record.result.frames).toFixed(3)}</strong>
        <button className="button-secondary" onClick={() => setEditing({ ...record })}>复核</button>
        <button className="icon-button" title="删除此记录" aria-label={`删除记录${record.result.source.title}`} onClick={async () => {
          if (await confirm({ title: "删除复核记录？", description: record.result.source.title, tone: "destructive" })) {
            try {
              const latest = readRecords();
              if (persist(latest.filter((r) => r.id !== record.id))) {
                setSelected((ids) => ids.filter((id) => id !== record.id));
                if (editing?.id === record.id) setEditing(null);
              }
            } catch { setError("读取记录失败，删除已取消。"); }
          }
        }}><Trash2 size={15} /></button>
      </article>)}
      </div>
      {comparisons.length > 0 && <div className="lab-comparison"><h3>结果对照 · {comparisons.length}/2</h3><div>{comparisons.map((r) => <section key={r.id}><strong>{r.result.source.title}</strong><dl><div><dt>模型分数</dt><dd>{medianScore(r.result.frames).toFixed(3)}</dd></div><div><dt>采样帧</dt><dd>{r.result.frames.length}</dd></div><div><dt>分析结论</dt><dd>{verdictLabel(r.result)}</dd></div><div><dt>模型</dt><dd>{r.result.model.name}</dd></div></dl><code>{r.result.sha256}</code><p>{r.note || "无复核备注"}</p></section>)}</div></div>}
      {editing && <form className="lab-review-editor" onSubmit={(e) => {
        e.preventDefault();
        try {
          const latest = readRecords();
          if (!latest.some((r) => r.id === editing.id)) throw new Error("此记录已在其他窗口删除，请刷新列表。");
          if (persist(latest.map((r) => r.id === editing.id ? { ...editing, updated: new Date().toISOString() } : r))) { setEditing(null); setNotice("复核备注已保存。"); }
        } catch (e) { setError(e instanceof Error ? e.message : "保存失败"); }
      }}>
        <header><h3>{editing.result.source.title}</h3><button type="button" className="icon-button" title="关闭复核" aria-label="关闭复核" onClick={() => setEditing(null)}><X size={16} /></button></header>
        <label>复核状态<select aria-label="编辑复核状态" value={editing.status} onChange={(e) => setEditing({ ...editing, status: e.target.value as ReviewStatus })}>{Object.entries(REVIEW_LABELS).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label>
        <label>律师 / 分析员备注<textarea aria-label="复核备注" rows={4} maxLength={2000} value={editing.note} onChange={(e) => setEditing({ ...editing, note: e.target.value })} /></label>
        <button className="button-primary"><Save size={15} />保存复核</button>
        <button type="button" className="button-secondary" onClick={() => downloadBlob(new Blob([JSON.stringify({ ...editing, result: exportableResult(editing.result) }, null, 2)], { type: "application/json" }), "LexFlow-reviewed-result.json")}><Download size={15} />导出记录</button>
      </form>}</>}
    </>}
  </div>;
}
