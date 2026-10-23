"use client";

import { type ChangeEvent, useEffect, useMemo, useState } from "react";
import { Download, Eye, FileText, FileUp, RefreshCw, Trash2 } from "lucide-react";
import { api, type CaseFact, type DocumentItem, type RedactionRecord } from "@/lib/api";
import { MAX_UPLOAD_SIZE_LABEL } from "@/lib/upload-policy";
import Link from "next/link";
import { RedactionWorkspace } from "./RedactionWorkspace";
import { EmptyState, PanelHeading } from "./shared";

const documentStatusLabel: Record<string, string> = {
  uploaded: "已上传",
  parsing: "解析中",
  parsed: "已解析",
  analyzing: "分析中",
  ready: "已完成",
  parse_failed: "解析失败",
  analysis_failed: "分析失败",
};

function latestRecordByDocument(records: RedactionRecord[]) {
  const result = new Map<number, RedactionRecord>();
  records.forEach((record) => {
    const current = result.get(record.document_id);
    if (!current || record.version > current.version || (record.version === current.version && record.id > current.id)) result.set(record.document_id, record);
  });
  return result;
}

function redactionLabel(record: RedactionRecord | undefined) {
  if (!record) return "未检测";
  if (record.status === "confirmed" && record.source_current) return "已确认";
  if (record.status === "failed") return "失败";
  if (!record.source_current || ["stale", "superseded", "cancelled"].includes(record.status)) return "已失效";
  return "待审阅";
}

export function MaterialsPanel({
  caseId,
  rawFacts,
  documents,
  facts,
  busy,
  onUpload,
  onDownload,
  onDelete,
  onWorkspaceReload,
  onContinue,
}: {
  caseId: number;
  rawFacts: string;
  documents: DocumentItem[];
  facts: CaseFact[];
  busy: string;
  onUpload: (event: ChangeEvent<HTMLInputElement>) => void;
  onDownload: (item: DocumentItem) => void;
  onDelete: (item: DocumentItem) => void;
  onWorkspaceReload: () => Promise<boolean>;
  onContinue: () => void;
}) {
  const derivedDocuments = useMemo(() => documents.filter(item => item.processing_status === "derived" || item.parsed_json.source_type === "verified_legal_document"), [documents]);
  const sourceDocuments = useMemo(() => documents.filter(item => !derivedDocuments.includes(item)), [documents, derivedDocuments]);
  const firstReadableId = sourceDocuments.find((item) => Boolean(item.raw_text?.trim()))?.id ?? sourceDocuments[0]?.id ?? null;
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(firstReadableId);
  const [records, setRecords] = useState<RedactionRecord[]>([]);
  const [redactionRefreshKey, setRedactionRefreshKey] = useState(0);
  const [redetectingId, setRedetectingId] = useState<number | null>(null);
  const [listError, setListError] = useState("");
  const latestRecords = useMemo(() => latestRecordByDocument(records), [records]);

  useEffect(() => {
    if (!sourceDocuments.some((item) => item.id === selectedDocumentId)) setSelectedDocumentId(firstReadableId);
  }, [sourceDocuments, firstReadableId, selectedDocumentId]);

  function selectDocument(id: number) {
    setSelectedDocumentId(id);
    window.requestAnimationFrame(() => document.getElementById("redaction-review")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  async function redetect(item: DocumentItem) {
    if (!item.raw_text?.trim()) return;
    setSelectedDocumentId(item.id);
    setRedetectingId(item.id);
    setListError("");
    try {
      await api(`/cases/${caseId}/redactions/detect`, { method: "POST", body: JSON.stringify({ document_id: item.id, force: true }) });
      await onWorkspaceReload();
      setRedactionRefreshKey((value) => value + 1);
    } catch (error) {
      setListError(error instanceof Error ? error.message : "重新检测未完成，请重试。");
    } finally {
      setRedetectingId(null);
    }
  }

  return (
    <section className="space-y-4">
      <PanelHeading
        title="材料与脱敏"

        action={<label className="button-secondary cursor-pointer"><FileUp size={16} />{busy === "upload" ? "正在上传" : "上传材料"}<input className="hidden" type="file" accept=".txt,.pdf,.docx,.jpg,.jpeg,.png,.webp" onChange={onUpload} /></label>}
      />

      {listError && <div className="feedback-state border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]">{listError}</div>}

      <div className="materials-review-layout">
        <aside className="min-w-0 overflow-hidden rounded-lg border border-line bg-white shadow-sm">
          <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
            <h2 className="text-sm font-semibold text-ink">案件材料</h2>
            <span className="text-xs text-slate-500">{sourceDocuments.length} 份</span>
          </div>
          {!sourceDocuments.length ? <div className="p-3"><EmptyState title="暂无案件材料"  /></div> : <div className="material-list-scroll">
            {sourceDocuments.map((item) => {
              const legacy = ["legacy_local", "inline_text", "case_raw_facts"].includes(item.storage_provider);
              const sourceName = item.original_filename || item.filename;
              const record = latestRecords.get(item.id);
              const selected = selectedDocumentId === item.id;
              const citations = facts.filter((fact) => fact.source_document === sourceName || fact.source_document === item.filename).length;
              return <div key={item.id} className={`border-b border-line last:border-b-0 ${selected ? "bg-[var(--court-subtle)]" : "hover:bg-[var(--surface-subtle)]"}`}>
                <button type="button" className="flex w-full min-w-0 items-start gap-2 px-3 py-3 text-left" onClick={() => selectDocument(item.id)}>
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[var(--primary-100)] text-[var(--court)]"><FileText size={16} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-ink">{sourceName}</span>
                    <span className="mt-1 flex flex-wrap gap-x-2 gap-y-1 text-[11px] text-slate-500"><span>{item.file_type?.toUpperCase() || "文件"}</span><span>{documentStatusLabel[item.processing_status] || (item.raw_text ? "已解析" : "待解析")}</span><span>{record ? `R${record.version}` : "R0"}</span></span>
                    {item.parsed_json.requires_review === true && <span className="mt-1 block text-[11px] text-amber-700">OCR 已识别 · 请核对文字</span>}
                    <span className="mt-1 flex items-center gap-2"><span className={`badge-compact ${record?.status === "confirmed" && record.source_current ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>{redactionLabel(record)}</span><span className="text-[11px] text-slate-400">事实引用 {citations}</span></span>
                  </span>
                </button>
                <div className="flex items-center gap-1 border-t border-line-subtle px-3 py-2">
                  <button className="button-ghost h-8 w-8 p-0" type="button" title="查看并审阅" aria-label={`查看 ${sourceName}`} onClick={() => selectDocument(item.id)}><Eye size={14} /></button>
                  <button className="button-ghost h-8 w-8 p-0" type="button" title="重新检测" aria-label={`重新检测 ${sourceName}`} disabled={Boolean(busy) || redetectingId !== null || !item.raw_text?.trim()} onClick={() => void redetect(item)}><RefreshCw size={14} className={redetectingId === item.id ? "animate-spin" : ""} /></button>
                  {!legacy && <button className="button-ghost h-8 w-8 p-0" type="button" title="下载材料" aria-label={`下载 ${sourceName}`} disabled={Boolean(busy)} onClick={() => onDownload(item)}><Download size={14} /></button>}
                  <button className="button-ghost ml-auto h-8 w-8 p-0 text-[var(--danger)]" type="button" title="删除材料" aria-label={`删除 ${sourceName}`} disabled={Boolean(busy)} onClick={() => onDelete(item)}><Trash2 size={14} /></button>
                </div>
              </div>;
            })}
          </div>}
        </aside>

        <div id="redaction-review" className="min-w-0">
          <RedactionWorkspace caseId={caseId} rawFacts={rawFacts} documents={sourceDocuments} selectedDocumentId={selectedDocumentId} onSelectedDocumentChange={setSelectedDocumentId} refreshKey={redactionRefreshKey} onRecordsChange={setRecords} onWorkspaceReload={onWorkspaceReload} onContinue={onContinue} />
        </div>
      </div>
      {derivedDocuments.length > 0 && <section className="workspace-card" aria-label="案件文书归档"><h2 className="mb-3 text-sm font-semibold">文书归档 · {derivedDocuments.length} 份</h2><div className="grid gap-3">{derivedDocuments.map(item => <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-3"><span className="min-w-0 break-all text-sm">{item.original_filename || item.filename}</span><div className="flex flex-wrap gap-2">{typeof item.parsed_json.report_id === "string" && <Link className="button-secondary" href={`/legal-docs?report=${item.parsed_json.report_id}&matter=${caseId}`}><Eye size={14} />查看文书</Link>}<button className="button-secondary" disabled={Boolean(busy)} onClick={() => onDownload(item)}><Download size={14} />下载</button></div></div>)}</div></section>}
    </section>
  );
}
