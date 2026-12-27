"use client";

import { plainError } from "@/lib/api";
import { useEffect, useRef, useState } from "react";
import { Download, Play, RotateCcw, Save, Square, Trash2, Upload, X } from "lucide-react";
import { runAnalysis, evidenceReport, exportableResult, medianScore, verdictLabel, type Source, type Result } from "@/lib/aigc-analysis";
import { downloadBlob } from "@/lib/local-vision";
import { newRecord, readRecords, writeRecords, REVIEW_LABELS, type ReviewRecord, type ReviewStatus } from "@/lib/aigc-records";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { bandTone } from "@/components/EvidenceWorkspaceUI";
import { ForensicRecords } from "@/components/ForensicRecords";
import { Count, Nil, Pip } from "@/components/ui/Display";
import type { Tone } from "@/lib/tone";

export type BatchItem = { id: string; source: Source; file?: File; status: "queued" | "running" | "done" | "failed" | "cancelled"; progress: number; stage?: string; result?: Result; error?: string };
const STATUS = { queued: "待分析", running: "分析中", done: "已完成", failed: "失败", cancelled: "已停止" };
const REVIEW_TONES: Partial<Record<ReviewStatus, Tone>> = { pending: "near", needs_source: "near" };
const itemTone = (item: BatchItem): Tone => item.status === "done" && item.result ? bandTone(evidenceReport(item.result).band) : item.status === "running" ? "draft" : "none";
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
  const done = items.filter((i) => i.status === "done").length;
  return <div className="aigc-operations">
    {notice && <div className="ban ok" role="status"><span className="flex-1">{notice}</span><button type="button" className="x" title="关闭通知" aria-label="关闭通知" onClick={() => setNotice("")}><X /></button></div>}
    {error && <div className="ban bad aigc-error" role="alert"><span className="flex-1">{plainError(error)}</span><button type="button" className="x" aria-label="关闭记录错误" onClick={() => setError("")}><X /></button></div>}
    {mode === "review" && <ForensicRecords refreshKey={mode} />}
    {mode === "batch" ? <div className="ev-board">
      <aside className="ev-side" data-tone={items.length > 0 && done === items.length ? "ok" : "none"} aria-label="批量分析任务">
        <p className="ev-count"><b><Count value={done} /></b>/ {items.length} 已完成</p>
        <div className="lab-slots" aria-hidden="true">{Array.from({ length: 8 }, (_, index) => <i key={index} data-tone={items[index] ? itemTone(items[index]) : undefined} data-empty={!items[index]} />)}</div>
        <input ref={input} className="sr-only" type="file" multiple aria-label="批量上传分析文件" accept="video/*,.jpg,.jpeg,.png,.webp,.mov,.mkv,.avi" onChange={(e) => { onAddFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
        <div className="ev-side-acts">
          <button type="button" className="btn" disabled={busy} onClick={() => input.current?.click()}><Upload />批量上传</button>
          <button type="button" className="btn" disabled={busy} onClick={onOpenLibrary}>选择基准样本</button>
        </div>
        <label className="lab-frames push"><span>每段采样</span><select className="pick" aria-label="批量采样帧数" value={frames} disabled={busy} onChange={(e) => setFrames(Number(e.target.value))}><option value={6}>6 帧</option><option value={12}>12 帧</option><option value={24}>24 帧</option></select></label>
        <div className="ev-side-acts">
          <button type="button" className={busy ? "button-danger flex-1" : "button-primary flex-1"} disabled={!items.some((i) => ["queued", "cancelled"].includes(i.status)) && !busy} onClick={() => busy ? stop() : void run()}>{busy ? <Square /> : <Play />}{busy ? "停止队列" : "运行队列"}</button>
          <button type="button" className="btn" title="导出批量结果" aria-label="导出批量结果" disabled={!items.length || busy} onClick={exportBatch}><Download /></button>
        </div>
      </aside>
      <section className="ev-stage lab-queue" aria-label="队列">
        {items.map((item, index) => <article key={item.id} data-state={item.status}>
          <span className="lab-sequence" data-tone={itemTone(item)}>{index + 1}</span>
          <div className="lab-queue-copy"><strong>{item.source.title}</strong><small>{item.source.repository} · {item.source.kind === "video" ? "视频核验" : item.source.engine === "face" ? "人脸深伪" : "图片核验"}</small>
            {item.error && <p role="alert">{plainError(item.error)}</p>}
            {item.status === "running" && <progress max={100} value={item.progress} aria-label={`${item.source.title}进度`} />}
          </div>
          <div className="lab-queue-value">{item.result ? <><strong>{item.result.frames.length ? medianScore(item.result.frames).toFixed(3) : "—"}</strong><small>{verdictLabel(item.result)}</small></> : <small>{item.stage && item.status === "running" ? item.stage : STATUS[item.status]}</small>}</div>
          <div className="lab-queue-acts">
            {item.result && <button type="button" className="icon-button" aria-label={`保存${item.source.title}复核记录`} title="保存复核记录" disabled={busy} onClick={() => {
              if (item.result!.server_run) { setNotice("原件与检测结果已保存，可在“复核记录”中继续复核。"); return; }
              try { const latest = readRecords(); if (!latest.some((r) => r.id === item.result!.id)) latest.unshift(newRecord(item.result!)); if (persist(latest)) setNotice("已保存复核记录。"); } catch { setError("无法读取已有记录，保存已取消。"); }
            }}><Save /></button>}
            {item.status === "failed" && <button type="button" className="icon-button" title="重新排队" aria-label={`重试${item.source.title}`} disabled={busy} onClick={() => patch(item.id, { status: "queued", error: "" })}><RotateCcw /></button>}
            <button type="button" className="x" title="移除任务" aria-label={`移除任务${item.source.title}`} disabled={busy} onClick={() => {
              if (item.file) URL.revokeObjectURL(item.source.path);
              setItems((queue) => queue.filter((i) => i.id !== item.id));
            }}><X /></button>
          </div>
        </article>)}
        {!items.length && <Nil title="队列还是空的"><span>最多放 8 个任务，逐个检测</span></Nil>}
      </section>
    </div> : <>
      {records.length > 0 && <section className="ev-records">
        <header><h2>旧版复核记录<small>{records.length} / 30</small></h2>
          <div className="ev-tools"><select className="pick" aria-label="复核状态筛选" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="all">全部状态</option>{Object.entries(REVIEW_LABELS).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select>
            <button type="button" className="button-secondary" onClick={exportReviews}><Download />导出复核清单</button></div>
        </header>
        <div className="lab-records">{records.filter((r) => filter === "all" || r.status === filter).map((record) => <article key={record.id}>
          <input type="checkbox" checked={selected.includes(record.id)} aria-label={`对比${record.result.source.title}`} title="选两条对照" disabled={!selected.includes(record.id) && selected.length >= 2} onChange={(e) => setSelected((list) => e.target.checked ? [...list, record.id] : list.filter((id) => id !== record.id))} />
          <div><strong>{record.result.source.title}</strong><small>{record.result.model.name} · {new Date(record.result.created).toLocaleString("zh-CN")}</small></div>
          <span className="chip"><Pip tone={REVIEW_TONES[record.status] || "ok"} />{REVIEW_LABELS[record.status]}</span>
          <strong className="lab-score" title="未校准模型分数">{medianScore(record.result.frames).toFixed(3)}</strong>
          <button type="button" className="btn sm" onClick={() => setEditing({ ...record })}>复核</button>
          <button type="button" className="icon-button" title="删除此记录" aria-label={`删除记录${record.result.source.title}`} onClick={async () => {
            if (await confirm({ title: "删除复核记录？", description: record.result.source.title, tone: "destructive" })) {
              try {
                const latest = readRecords();
                if (persist(latest.filter((r) => r.id !== record.id))) {
                  setSelected((ids) => ids.filter((id) => id !== record.id));
                  if (editing?.id === record.id) setEditing(null);
                }
              } catch { setError("读取记录失败，删除已取消。"); }
            }
          }}><Trash2 /></button>
        </article>)}</div>
        <p className="px-2 text-sm text-ink-3">仅保存分数、哈希和备注，不保存原始媒体</p>
      </section>}
      {comparisons.length > 0 && <section className="lab-comparison" aria-label="结果对照">{comparisons.map((r) => { const tone = bandTone(evidenceReport(r.result).band); return <section key={r.id} className="ev-side" data-tone={tone}><h2>{r.result.source.title}</h2><p className="ev-score"><b>{medianScore(r.result.frames).toFixed(3)}</b><span>{verdictLabel(r.result)}</span></p><dl className="ev-facts"><div><dt>采样帧</dt><dd>{r.result.frames.length}</dd></div></dl><p>{r.result.model.name}</p><p>{r.note || "无复核备注"}</p><code className="break-all text-sm opacity-80">{r.result.sha256}</code></section>; })}</section>}
      {editing && <form className="ev-records lab-review-editor" onSubmit={(e) => {
        e.preventDefault();
        try {
          const latest = readRecords();
          if (!latest.some((r) => r.id === editing.id)) throw new Error("此记录已在其他窗口删除，请刷新列表。");
          if (persist(latest.map((r) => r.id === editing.id ? { ...editing, updated: new Date().toISOString() } : r))) { setEditing(null); setNotice("复核备注已保存。"); }
        } catch (e) { setError(e instanceof Error ? e.message : "保存失败"); }
      }}>
        <header><h2>{editing.result.source.title}</h2><button type="button" className="x" title="关闭复核" aria-label="关闭复核" onClick={() => setEditing(null)}><X /></button></header>
        <label className="field"><span>复核状态</span><select aria-label="编辑复核状态" value={editing.status} onChange={(e) => setEditing({ ...editing, status: e.target.value as ReviewStatus })}>{Object.entries(REVIEW_LABELS).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label>
        <label className="field"><span>律师 / 分析员备注</span><textarea aria-label="复核备注" rows={4} maxLength={2000} value={editing.note} onChange={(e) => setEditing({ ...editing, note: e.target.value })} /></label>
        <div className="ev-tools"><button className="button-primary"><Save />保存复核</button>
          <button type="button" className="button-secondary" onClick={() => downloadBlob(new Blob([JSON.stringify({ ...editing, result: exportableResult(editing.result) }, null, 2)], { type: "application/json" }), "LexFlow-reviewed-result.json")}><Download />导出记录</button></div>
      </form>}
    </>}
  </div>;
}
