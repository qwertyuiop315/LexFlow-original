"use client";

import { Fragment, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeftRight,
  Bot,
  Check,
  ChevronDown,
  ChevronUp,
  Eye,
  FileWarning,
  ListChecks,
  Pencil,
  Plus,
  ShieldCheck,
  ShieldOff,
  Trash2,
} from "lucide-react";
import { api, type DocumentItem, type RedactionItem, type RedactionRecord } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { EntityCode, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";
import { WorkflowStageActions } from "./shared";

type RedactionAction = RedactionItem["action"];
type TextPane = "source" | "redacted";

const entityLabels: Record<string, string> = {
  "身份证": "身份证", "护照号码": "护照号码", "手机号": "手机号", "邮箱": "邮箱", "微信号": "微信号",
  "银行卡": "银行卡", "银行账户": "银行账户", "统一社会信用代码": "统一社会信用代码", "固定电话": "固定电话",
  "IP地址": "IP 地址", "自然人姓名": "姓名", "企业名称": "企业名称", "地址": "地址", "详细地址": "详细地址",
  "案号": "案号", "合同编号": "合同编号", "项目名称": "项目名称", "自定义敏感信息": "自定义敏感信息",
};

const actionLabels: Record<RedactionAction, string> = {
  consistent_alias: "一致别名", partial_mask: "部分遮盖", full_replace: "完全替换", keep: "保留原文",
};

const riskLabels: Record<RedactionItem["risk_level"], string> = {
  CRITICAL: "极高风险", HIGH: "高风险", MEDIUM: "中风险", LOW: "低风险",
};

function redactionStatus(record: RedactionRecord) {
  if (record.status === "failed") return "识别失败";
  if (!record.source_current || ["stale", "superseded"].includes(record.status)) return "已过期";
  if (record.status === "cancelled") return "已取消";
  if (record.status === "confirmed") return "已确认";
  return "待确认";
}

function formatError(error: unknown) {
  if (!(error instanceof Error)) return "操作未完成，请重试。";
  try {
    const parsed = JSON.parse(error.message) as { detail?: { message?: string } | string };
    if (typeof parsed.detail === "string") return parsed.detail;
    return typeof parsed.detail === "object" ? parsed.detail?.message || error.message : error.message;
  } catch {
    return error.message || "操作未完成，请重试。";
  }
}

function activeItems(items: RedactionItem[]) {
  return items.filter((item) => item.review_status !== "已移除");
}

/* ================================================================
   Simplified text comparison view — used in the confirmed and
   preview modes. Only shows the redacted text with highlighted
   replacements. The source pane is kept but collapsed by default.
   ================================================================ */
function RedactedTextPreview({ text, items, onEntity }: { text: string; items: RedactionItem[]; onEntity: (item: RedactionItem) => void }) {
  if (!text) return <p className="text-sm text-slate-400">暂无脱敏文本</p>;
  const active = activeItems(items).filter((item) => item.action !== "keep" && item.replacement.trim());
  if (!active.length) return <p className="whitespace-pre-wrap text-sm leading-7 text-slate-700">{text}</p>;

  // Build a simple highlighted view
  const segments: Array<{ type: "text" | "replacement"; content: string; item?: RedactionItem }> = [];
  const sorted = [...active].sort((a, b) => a.start_offset - b.start_offset);
  let cursor = 0;
  for (const item of sorted) {
    if (item.start_offset < cursor) continue;
    if (item.start_offset > cursor) {
      segments.push({ type: "text", content: text.slice(cursor, item.start_offset) });
    }
    segments.push({ type: "replacement", content: item.replacement, item });
    cursor = item.end_offset;
  }
  if (cursor < text.length) {
    segments.push({ type: "text", content: text.slice(cursor) });
  }

  return (
    <p className="whitespace-pre-wrap text-sm leading-7 text-slate-700">
      {segments.map((seg, i) =>
        seg.type === "replacement" ? (
          <button key={i} type="button" className="rounded bg-[var(--mint-subtle)] px-0.5 font-medium text-[var(--mint)] hover:underline" onClick={() => seg.item && onEntity(seg.item)} title={`${entityLabels[seg.item!.entity_type] || seg.item!.entity_type} → ${seg.content}`}>
            {seg.content}
          </button>
        ) : (
          <span key={i}>{seg.content}</span>
        )
      )}
    </p>
  );
}

function RedactedHighlightedText({ text, items, focusedId, onEntity, register }: { text: string; items: RedactionItem[]; focusedId: number | null; onEntity: (item: RedactionItem) => void; register: (id: number, node: HTMLElement | null) => void }) {
  const grouped = new Map<string, RedactionItem[]>();
  activeItems(items).filter((item) => item.action !== "keep" && item.replacement.trim()).sort((left, right) => left.start_offset - right.start_offset).forEach((item) => grouped.set(item.replacement, [...(grouped.get(item.replacement) || []), item]));
  const replacements = Array.from(grouped.keys()).sort((left, right) => right.length - left.length);
  const replacementOccurrences = new Map<string, number>();
  const nodes: ReactNode[] = [];
  let cursor = 0; let occurrence = 0;
  while (cursor < text.length) {
    let nextIndex = -1; let nextReplacement = "";
    for (const replacement of replacements) {
      const index = text.indexOf(replacement, cursor);
      if (index >= 0 && (nextIndex < 0 || index < nextIndex)) { nextIndex = index; nextReplacement = replacement; }
    }
    if (!nextReplacement || nextIndex < 0) { nodes.push(<Fragment key={`redacted-tail-${cursor}`}>{text.slice(cursor)}</Fragment>); break; }
    if (nextIndex > cursor) nodes.push(<Fragment key={`redacted-plain-${cursor}`}>{text.slice(cursor, nextIndex)}</Fragment>);
    const group = grouped.get(nextReplacement) || [];
    const groupOccurrence = replacementOccurrences.get(nextReplacement) || 0;
    const item = group[Math.min(groupOccurrence, group.length - 1)];
    replacementOccurrences.set(nextReplacement, groupOccurrence + 1);
    if (!item) break;
    nodes.push(<button ref={(node) => register(item.id, node)} type="button" key={`replacement-${item.id}-${occurrence}`} onClick={() => onEntity(item)} className={`rounded bg-[var(--court-subtle)] px-1 font-medium text-[var(--court)] transition focus:outline-none focus:ring-2 focus:ring-[var(--warning)] ${focusedId === item.id ? "ring-2 ring-[var(--warning)]" : ""}`} title={`定位原文：${entityLabels[item.entity_type] || item.entity_type}`}>{item.replacement}</button>);
    cursor = nextIndex + item.replacement.length; occurrence += 1;
  }
  if (!text.length) return null;
  return <>{nodes}</>;
}

export function RedactionWorkspace({ caseId, rawFacts, documents, selectedDocumentId, onSelectedDocumentChange, refreshKey, onRecordsChange, onWorkspaceReload, onContinue }: { caseId: number; rawFacts: string; documents: DocumentItem[]; selectedDocumentId: number | null; onSelectedDocumentChange: (value: number | null) => void; refreshKey: number; onRecordsChange: (records: RedactionRecord[]) => void; onWorkspaceReload: () => Promise<boolean>; onContinue: () => void }) {
  const confirmAction = useConfirmation();
  const readableDocuments = documents.filter((item) => Boolean(item.raw_text?.trim()));
  const [records, setRecords] = useState<RedactionRecord[]>([]);
  const [selectedRecordId, setSelectedRecordId] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showDetailReview, setShowDetailReview] = useState(false);
  const [showSource, setShowSource] = useState(false);
  const [editingItemId, setEditingItemId] = useState<number | null>(null);
  const [manualStart, setManualStart] = useState(0);
  const [manualEnd, setManualEnd] = useState(0);
  const [manualType, setManualType] = useState("自定义敏感信息");
  const [manualSearchText, setManualSearchText] = useState("");
  const [manualReplacement, setManualReplacement] = useState("");
  const [detectionMode, setDetectionMode] = useState<"REGEX_ONLY" | "REGEX_AND_LLM">("REGEX_ONLY");

  const selectedDocument = readableDocuments.find((item) => item.id === selectedDocumentId) || readableDocuments[0];
  const hasCaseFactsSource = documents.some((item) => ["inline_text", "case_raw_facts"].includes(item.storage_provider) && item.raw_text === rawFacts);
  const documentRecords = useMemo(() => records.filter((item) => item.document_id === selectedDocument?.id).sort((left, right) => right.version - left.version), [records, selectedDocument?.id]);
  const selectedRecord = documentRecords.find((item) => item.id === selectedRecordId) || documentRecords[0];
  const confirmed = selectedRecord?.status === "confirmed" && selectedRecord.source_current;
  const activeItemCount = selectedRecord ? activeItems(selectedRecord.items).length : 0;

  // Risk summary
  const riskSummary = useMemo(() => {
    if (!selectedRecord) return { critical: 0, high: 0, medium: 0, low: 0, keep: 0, replaced: 0 };
    const items = activeItems(selectedRecord.items);
    return {
      critical: items.filter((i) => i.risk_level === "CRITICAL").length,
      high: items.filter((i) => i.risk_level === "HIGH").length,
      medium: items.filter((i) => i.risk_level === "MEDIUM").length,
      low: items.filter((i) => i.risk_level === "LOW").length,
      keep: items.filter((i) => i.action === "keep").length,
      replaced: items.filter((i) => i.action !== "keep").length,
    };
  }, [selectedRecord]);

  const pendingRequiredItems = selectedRecord?.items.filter((item) => item.requires_confirmation && !["已确认", "已接受", "人工新增", "已保留", "已驳回"].includes(item.review_status)) || [];
  const activeInvalidItems = selectedRecord?.items.filter((item) => item.action !== "keep" && !["已保留", "已驳回", "已移除"].includes(item.review_status) && (!item.replacement.trim() || item.replacement.includes("*"))) || [];
  const groupedItems = useMemo(() => {
    const groups = new Map<string, RedactionItem[]>();
    selectedRecord?.items.forEach((item) => groups.set(item.entity_type, [...(groups.get(item.entity_type) || []), item]));
    return Array.from(groups.entries());
  }, [selectedRecord]);

  async function loadRecords() {
    try {
      const response = await api<RedactionRecord[]>(`/cases/${caseId}/redactions`);
      setRecords(response);
      onRecordsChange(response);
      return response;
    } catch (requestError) {
      setError(formatError(requestError));
      return [];
    }
  }

  useEffect(() => { void loadRecords(); }, [caseId, refreshKey]);
  useEffect(() => { if (!selectedDocumentId && readableDocuments[0]) onSelectedDocumentChange(readableDocuments[0].id); }, [onSelectedDocumentChange, readableDocuments, selectedDocumentId]);
  useEffect(() => { setSelectedRecordId(null); setShowDetailReview(false); setShowSource(false); }, [selectedDocument?.id]);
  useEffect(() => { if (selectedRecord) { setShowDetailReview(false); setShowSource(false); } }, [selectedRecord?.id, selectedRecord?.status]);

  async function run(label: string, request: () => Promise<RedactionRecord>) {
    setBusy(label); setError(""); setNotice("");
    try {
      const record = await request();
      await loadRecords();
      await onWorkspaceReload();
      setSelectedRecordId(record.id);
      setNotice("脱敏版本已更新。");
      return record;
    } catch (requestError) { setError(formatError(requestError)); return null; }
    finally { setBusy(""); }
  }

  async function detect(force = false) {
    if (!selectedDocument) return;
    await run("detect", () => api<RedactionRecord>(`/cases/${caseId}/redactions/detect`, {
      method: "POST",
      body: JSON.stringify({ document_id: selectedDocument.id, force, detection_mode: detectionMode }),
    }));
  }

  async function addCaseFactsSource() {
    setBusy("case-facts-source"); setError(""); setNotice("");
    try {
      await api<DocumentItem>(`/cases/${caseId}/redactions/case-facts-source`, { method: "POST" });
      await onWorkspaceReload();
      setNotice("案件原始事实已作为独立材料纳入脱敏复核。");
    } catch (requestError) { setError(formatError(requestError)); }
    finally { setBusy(""); }
  }

  async function updateItem(item: RedactionItem, change: Record<string, unknown>) {
    if (!selectedRecord) return;
    await run(`item:${item.id}`, () => api<RedactionRecord>(`/redactions/${selectedRecord.id}/items/${item.id}`, { method: "PATCH", body: JSON.stringify(change) }));
    setEditingItemId(null);
  }
  async function removeItem(item: RedactionItem) {
    if (!selectedRecord) return;
    const confirmed = await confirmAction({
      title: "移除脱敏项？",
      description: `系统将不再替换这处${entityLabels[item.entity_type] || item.entity_type}信息。请确认该内容不需要在外发材料中隐藏。`,
      confirmLabel: "移除脱敏项",
      tone: "destructive",
    });
    if (!confirmed) return;
    await run(`item:${item.id}`, () => api<RedactionRecord>(`/redactions/${selectedRecord.id}/items/${item.id}`, { method: "DELETE" }));
  }
  async function addManualItem() {
    if (!selectedRecord) return;
    const result = await run("manual", () => api<RedactionRecord>(`/redactions/${selectedRecord.id}/items`, { method: "POST", body: JSON.stringify({ start_offset: Number(manualStart), end_offset: Number(manualEnd), entity_type: manualType, replacement: manualReplacement, action: manualType === "自然人姓名" || manualType === "企业名称" ? "consistent_alias" : "full_replace", confidence: 1, rule_code: "manual", review_status: "已接受" }) }));
    if (result) { setManualStart(0); setManualEnd(0); setManualReplacement(""); }
  }

  async function confirmAndContinue() {
    if (!selectedRecord || activeInvalidItems.length > 0 || !selectedRecord.source_current) return;
    const result = await run("quick-apply", () => api<RedactionRecord>(`/redactions/${selectedRecord.id}/quick-apply`, { method: "POST" }));
    if (result?.status === "confirmed") onContinue();
  }

  if (!readableDocuments.length) return <div className="space-y-3"><div className="feedback-state border-[var(--warning)] bg-[var(--warning-bg)] text-[var(--warning)]"><FileWarning size={18} />请先上传并解析 TXT、PDF 或 DOCX 材料。</div>{rawFacts.trim() && <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => void addCaseFactsSource()}><ShieldCheck size={16} />将案件原始事实纳入脱敏</button>}</div>;

  return (
    <section className="min-w-0 space-y-3" aria-label="材料脱敏工作区">
      {/* Toolbar */}
      <div className="redaction-toolbar redaction-command-bar">
        <div className="min-w-0">
          <div className="flex min-w-0 items-center gap-2">
            <ShieldCheck size={18} className="shrink-0 text-[var(--mint)]" />
            <h2 className="truncate text-sm font-semibold text-ink">{selectedDocument?.original_filename || selectedDocument?.filename}</h2>
            {selectedRecord && <ReasoningStatusBadge status={redactionStatus(selectedRecord)} />}
          </div>

        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select className="max-w-56 rounded-md border border-line bg-white px-2.5 py-2 text-sm" value={selectedDocument?.id || ""} onChange={(event) => { onSelectedDocumentChange(Number(event.target.value)); setSelectedRecordId(null); }}>
            {readableDocuments.map((item) => <option value={item.id} key={item.id}>{item.original_filename || item.filename}</option>)}
          </select>
          <select
            className="rounded-md border border-line bg-white px-2.5 py-2 text-sm"
            aria-label="敏感信息检测方式"
            value={detectionMode}
            onChange={(event) => setDetectionMode(event.target.value as "REGEX_ONLY" | "REGEX_AND_LLM")}
          >
            <option value="REGEX_ONLY">本地快速检测</option>
            <option value="REGEX_AND_LLM">AI 增强检测</option>
          </select>
          {rawFacts.trim() && !hasCaseFactsSource && <button className="button-secondary" type="button" disabled={Boolean(busy)} onClick={() => void addCaseFactsSource()}><ShieldCheck size={16} />纳入原始事实</button>}
          <WorkflowStageActions
            busy={Boolean(busy)}
            runLabel={selectedRecord ? "重新检测" : "检测敏感项"}
            runDisabled={!selectedDocument}
            onRun={() => { void detect(Boolean(selectedRecord)); }}
            confirmLabel="确认脱敏并进入事实确认"
            confirmedLabel="已确认，进入事实确认"
            confirmDisabled={!selectedRecord || activeInvalidItems.length > 0 || !selectedRecord.source_current}
            confirmed={Boolean(confirmed)}
            confirmedAction
            onConfirm={() => { if (confirmed) onContinue(); else void confirmAndContinue(); }}
          />
        </div>
      </div>

      {error && <div role="alert" className="feedback-state border-[var(--danger)] bg-[var(--danger-bg)] text-[var(--danger)]"><FileWarning size={17} />{error}</div>}
      {notice && <div role="status" className="feedback-state border-[var(--mint)] bg-[var(--mint-subtle)] text-[var(--mint)]"><ShieldCheck size={17} />{notice}</div>}

      {!selectedRecord ? (
        <div className="empty-state"><ShieldOff size={21} /><div><div className="font-medium text-ink">尚未检测敏感信息</div></div><button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => void detect()}>开始检测</button></div>
      ) : (
        <>
          {/* === SIMPLIFIED RISK SUMMARY CARD === */}
          {!confirmed && (
            <section className="workspace-card redaction-risk-console">
              <div className="flex items-start gap-3">
                <Bot size={20} className="mt-0.5 shrink-0 text-[var(--ai-600)]" />
                <div className="min-w-0 flex-1">
                  <h3 className="font-semibold text-ink">敏感信息检测完成</h3>
                  <p className="mt-1 text-sm text-slate-600">
                    敏感信息 <strong>{activeItemCount}</strong> 处
                    · {selectedRecord.detection_mode === "REGEX_AND_LLM" ? "AI 增强检测" : "本地规则检测"}
                  </p>
                  <div className="redaction-risk-grid">
                    <RiskMetric label="极高风险" value={riskSummary.critical} tone="danger" />
                    <RiskMetric label="高风险" value={riskSummary.high} tone="danger" />
                    <RiskMetric label="中风险" value={riskSummary.medium} tone="warning" />
                    <RiskMetric label="低风险" value={riskSummary.low} tone="neutral" />
                    <RiskMetric label="已替换" value={riskSummary.replaced} tone="success" />
                  </div>

                  {/* Redacted preview */}
                  <div className="redaction-document-preview">
                    <div className="mb-2 text-xs font-semibold text-[var(--mint)]">脱敏后文本预览</div>
                    <RedactedTextPreview text={selectedRecord.redacted_text} items={selectedRecord.items} onEntity={() => setShowDetailReview(true)} />
                  </div>

                  {/* Show source toggle */}
                  <div className="mt-3">
                    <button type="button" className="text-xs text-slate-500 underline" onClick={() => setShowSource((v) => !v)}>
                      {showSource ? "收起原文对比" : "查看原文对比"}
                    </button>
                    {showSource && (
                      <div className="mt-2 rounded-md border border-line bg-[var(--surface-subtle)] p-3">
                        <div className="mb-1 text-xs font-semibold text-slate-500">原始文本（只读）</div>
                        <p className="whitespace-pre-wrap text-sm leading-7 text-slate-600">{selectedDocument?.raw_text?.slice(0, 2000) || "无原文"}{(selectedDocument?.raw_text?.length || 0) > 2000 ? "…" : ""}</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>

              <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--ai-border)] pt-4">
                <button className="button-secondary" type="button" onClick={() => setShowDetailReview((v) => !v)}>
                  <ListChecks size={16} />{showDetailReview ? "收起详细审阅" : "逐项查看修改"}
                </button>
                {pendingRequiredItems.length > 0 && <span className="self-center text-xs text-[var(--warning)]">{pendingRequiredItems.length} 项需人工确认</span>}
                {activeInvalidItems.length > 0 && <span className="self-center text-xs text-[var(--danger)]">{activeInvalidItems.length} 项替换值无效，请先修正</span>}
              </div>
            </section>
          )}

          {/* === CONFIRMED STATE === */}
          {confirmed && (
            <section className="workspace-card border-[var(--mint-border)] bg-[var(--mint-subtle)]">
              <div className="flex items-start gap-3">
                <ShieldCheck size={20} className="mt-0.5 shrink-0 text-[var(--mint)]" />
                <div className="min-w-0 flex-1">
                  <h3 className="font-semibold text-ink">脱敏版本已确认</h3>
                  <p className="mt-1 text-sm text-slate-600">敏感信息 <strong>{activeItemCount}</strong> 处</p>
                  <div className="mt-3 rounded-md border border-[var(--mint-border)] bg-white p-4">
                    <div className="mb-2 text-xs font-semibold text-[var(--mint)]">脱敏文本</div>
                    <RedactedTextPreview text={selectedRecord.redacted_text} items={selectedRecord.items} onEntity={() => setShowDetailReview(true)} />
                  </div>
                  <p className="mt-3 text-xs text-slate-500">确认于 {selectedRecord.confirmed_at ? new Date(selectedRecord.confirmed_at).toLocaleString("zh-CN") : "未记录"}</p>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--mint-border)] pt-4">
                <button className="button-secondary" type="button" onClick={() => void run("cancel", () => api<RedactionRecord>(`/redactions/${selectedRecord.id}/cancel`, { method: "POST" }))}>取消确认</button>
                <button className="button-secondary" type="button" onClick={() => setShowDetailReview((v) => !v)}><ListChecks size={16} />{showDetailReview ? "收起详情" : "查看详情"}</button>
              </div>
            </section>
          )}

          {/* === DETAILED REVIEW (expandable) === */}
          {showDetailReview && (
            <section className="workspace-card">
              <div className="flex items-center justify-between border-b border-line pb-3">
                <h3 className="font-semibold text-ink">逐项审阅 · {activeItemCount} 条实体</h3>
                <button className="button-ghost h-8 w-8 p-0" type="button" onClick={() => setShowDetailReview(false)}><ChevronUp size={16} /></button>
              </div>

              {/* Group summary */}
              <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {groupedItems.map(([type, items]) => (
                  <div key={type} className="rounded-md border border-line bg-[var(--surface-subtle)] px-3 py-2">
                    <div className="flex items-center justify-between text-sm font-medium text-ink">
                      <span>{entityLabels[type] || type}</span>
                      <span className="text-xs text-slate-500">{items.length} 项</span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">{items.filter((i) => ["已确认", "已接受"].includes(i.review_status)).length} 已接受</p>
                  </div>
                ))}
              </div>

              {/* Per-item rows */}
              <div className="mt-4 space-y-2 max-h-[500px] overflow-y-auto">
                {selectedRecord.items.map((item) => (
                  <RedactionItemRow key={item.id} item={item} editing={editingItemId === item.id} busy={Boolean(busy)} onEdit={() => setEditingItemId(item.id)} onCancel={() => setEditingItemId(null)} onUpdate={(change) => void updateItem(item, change)} onDelete={() => void removeItem(item)} />
                ))}
              </div>

              {/* Manual add — find-and-replace style */}
              <div className="mt-4 rounded-md border border-dashed border-line bg-white p-3">
                <div className="flex items-center gap-2 text-sm font-medium text-ink"><Plus size={16} />人工新增敏感项</div>

                <div className="mt-2 grid gap-2">
                  <div className="flex gap-2">
                    <input className="flex-1 rounded-md border border-line px-3 py-2 text-sm" value={manualSearchText} onChange={(e) => {
                      setManualSearchText(e.target.value);
                      const idx = (selectedDocument?.raw_text || "").indexOf(e.target.value);
                      if (idx >= 0 && e.target.value.length > 0) {
                        setManualStart(idx);
                        setManualEnd(idx + e.target.value.length);
                        setManualReplacement("【" + (manualType === "自然人姓名" ? "自然人" : manualType === "企业名称" ? "企业" : "敏感信息") + "_" + String(idx).slice(0, 3) + "】");
                      }
                    }} placeholder="搜索原文中的文字（自动填充位置）" />
                    <select className="w-36 rounded-md border border-line px-2 py-2 text-sm" value={manualType} onChange={(e) => {
                      setManualType(e.target.value);
                      if (manualSearchText) {
                        setManualReplacement("【" + (e.target.value === "自然人姓名" ? "自然人" : e.target.value === "企业名称" ? "企业" : "敏感信息") + "_" + String(manualStart).slice(0, 3) + "】");
                      }
                    }}>
                      {Object.entries(entityLabels).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <input className="rounded-md border border-line px-3 py-2 text-sm" type="number" min="0" value={manualStart} onChange={(e) => setManualStart(Number(e.target.value))} placeholder="开始位置" />
                    <input className="rounded-md border border-line px-3 py-2 text-sm" type="number" min="0" value={manualEnd} onChange={(e) => setManualEnd(Number(e.target.value))} placeholder="结束位置" />
                  </div>
                  <input className="rounded-md border border-line px-3 py-2 text-sm" value={manualReplacement} onChange={(e) => setManualReplacement(e.target.value)} placeholder="替换为（留空自动生成语义别名）" />
                </div>
                <button className="button-secondary mt-3" type="button" disabled={Boolean(busy)} onClick={() => void addManualItem()}><Plus size={16} />新增</button>
              </div>
            </section>
          )}
        </>
      )}
    </section>
  );
}

function RedactionItemRow({ item, editing, busy, onEdit, onCancel, onUpdate, onDelete }: { item: RedactionItem; editing: boolean; busy: boolean; onEdit: () => void; onCancel: () => void; onUpdate: (change: Record<string, unknown>) => void; onDelete: () => void }) {
  const [replacement, setReplacement] = useState(item.replacement);
  const [entityType, setEntityType] = useState(item.entity_type);
  const [action, setAction] = useState<RedactionAction>(item.action);
  useEffect(() => { setReplacement(item.replacement); setEntityType(item.entity_type); setAction(item.action); }, [item]);

  return (
    <div className="rounded-md border border-line bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-sm text-ink">{entityLabels[item.entity_type] || item.entity_type}</span>
          <span className="badge-compact bg-[var(--ai-100)] text-[var(--ai-600)]">{Math.round(item.confidence * 100)}%</span>
          <span className="badge-compact">{riskLabels[item.risk_level]}</span>
          <span className="text-xs text-slate-500">{actionLabels[item.action]}</span>
        </div>
        <div className="flex gap-2">
          {!editing ? (
            <>
              <button className="button-secondary px-2 py-1 text-xs" type="button" disabled={busy} onClick={() => onUpdate({ review_status: "已接受" })}>接受</button>
              <button className="button-secondary px-2 py-1 text-xs" type="button" disabled={busy} onClick={() => onUpdate({ action: "keep", review_status: "已保留" })}>保留</button>
              <button className="button-ghost h-7 w-7 p-0" type="button" disabled={busy} onClick={onEdit}><Pencil size={14} /></button>
              <button className="button-ghost h-7 w-7 p-0 text-[var(--danger)]" type="button" disabled={busy} onClick={onDelete}><Trash2 size={14} /></button>
            </>
          ) : (
            <>
              <button className="button-secondary px-2 py-1 text-xs" type="button" onClick={onCancel}>取消</button>
              <button className="button-primary px-2 py-1 text-xs" type="button" disabled={busy} onClick={() => onUpdate({ entity_type: entityType, replacement, action, review_status: "已接受" })}>保存</button>
            </>
          )}
        </div>
      </div>
      {editing ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <select className="rounded-md border border-line px-2 py-1.5 text-xs" value={entityType} onChange={(e) => setEntityType(e.target.value)}>{Object.entries(entityLabels).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <select className="rounded-md border border-line px-2 py-1.5 text-xs" value={action} onChange={(e) => setAction(e.target.value as RedactionAction)}>{Object.entries(actionLabels).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <input className="rounded-md border border-line px-2 py-1.5 text-xs sm:col-span-2" value={replacement} onChange={(e) => setReplacement(e.target.value)} placeholder="替换文本" />
        </div>
      ) : (
        <p className="mt-1 text-xs text-slate-600">替换：<span className="font-medium text-ink">{item.replacement || "（空）"}</span> · {item.review_status}{item.requires_confirmation ? " · 需确认" : ""}</p>
      )}
    </div>
  );
}

function RiskMetric({ label, value, tone }: { label: string; value: number; tone: "danger" | "warning" | "neutral" | "success" }) {
  return (
    <div className="redaction-risk-metric" data-tone={tone}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>处</small>
    </div>
  );
}
