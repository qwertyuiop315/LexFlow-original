"use client";

import { Fragment, type ReactNode, useEffect, useMemo, useState } from "react";
import { Check, Pencil, Play, Plus, Trash2 } from "lucide-react";
import { api, type DocumentItem, type RedactionItem, type RedactionRecord } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Nil, Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import { PanelNotes, useTransientNotice } from "./shared";
import { StageFoot } from "./StepBoard";
import "./redaction.css";

type RedactionAction = RedactionItem["action"];
type DetectionMode = "REGEX_ONLY" | "REGEX_AND_LLM";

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

const riskTones: Record<RedactionItem["risk_level"], Tone> = { CRITICAL: "miss", HIGH: "miss", MEDIUM: "near", LOW: "none" };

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

/** 案件里每份材料的脱敏记录，以及对当前这份材料的操作。 */
export function useRedaction({ caseId, rawFacts, documents, document, onWorkspaceReload }: {
  caseId: number; rawFacts: string; documents: DocumentItem[]; document?: DocumentItem; onWorkspaceReload: () => Promise<boolean>;
}) {
  const confirmAction = useConfirmation();
  const [records, setRecords] = useState<RedactionRecord[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useTransientNotice(5000);
  const [detectionMode, setDetectionMode] = useState<DetectionMode>("REGEX_ONLY");

  const readable = Boolean(document?.raw_text?.trim());
  const record = useMemo(() => records.filter((item) => item.document_id === document?.id).sort((left, right) => right.version - left.version || right.id - left.id)[0], [records, document?.id]);
  const canAddCaseFacts = Boolean(rawFacts.trim()) && !documents.some((item) => ["inline_text", "case_raw_facts"].includes(item.storage_provider) && item.raw_text === rawFacts);
  const invalidItems = record?.items.filter((item) => item.action !== "keep" && !["已保留", "已驳回", "已移除"].includes(item.review_status) && (!item.replacement.trim() || item.replacement.includes("*"))) || [];
  const requiredItems = record?.items.filter((item) => item.requires_confirmation && !["已确认", "已接受", "人工新增", "已保留", "已驳回"].includes(item.review_status)) || [];

  async function loadRecords() {
    try {
      const response = await api<RedactionRecord[]>(`/cases/${caseId}/redactions`);
      setRecords(response);
    } catch (requestError) {
      setError(formatError(requestError));
    }
  }

  useEffect(() => { void loadRecords(); }, [caseId]);
  useEffect(() => { setError(""); setNotice(""); }, [document?.id]);

  async function run(label: string, request: () => Promise<RedactionRecord>) {
    setBusy(label); setError(""); setNotice("");
    try {
      const updated = await request();
      await loadRecords();
      await onWorkspaceReload();
      setNotice("脱敏版本已更新。");
      return updated;
    } catch (requestError) { setError(formatError(requestError)); return null; }
    finally { setBusy(""); }
  }

  async function detect() {
    if (!document || !readable) return;
    await run("detect", () => api<RedactionRecord>(`/cases/${caseId}/redactions/detect`, {
      method: "POST",
      body: JSON.stringify({ document_id: document.id, force: Boolean(record), detection_mode: detectionMode }),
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
    if (!record) return;
    await run(`item:${item.id}`, () => api<RedactionRecord>(`/redactions/${record.id}/items/${item.id}`, { method: "PATCH", body: JSON.stringify(change) }));
  }

  async function removeItem(item: RedactionItem) {
    if (!record) return;
    const confirmed = await confirmAction({
      title: "移除脱敏项？",
      description: `系统将不再替换这处${entityLabels[item.entity_type] || item.entity_type}信息。请确认该内容不需要在外发材料中隐藏。`,
      confirmLabel: "移除脱敏项",
      tone: "destructive",
    });
    if (!confirmed) return;
    await run(`item:${item.id}`, () => api<RedactionRecord>(`/redactions/${record.id}/items/${item.id}`, { method: "DELETE" }));
  }

  async function addItem(value: { start: number; end: number; type: string; replacement: string }) {
    if (!record) return false;
    return Boolean(await run("manual", () => api<RedactionRecord>(`/redactions/${record.id}/items`, { method: "POST", body: JSON.stringify({ start_offset: value.start, end_offset: value.end, entity_type: value.type, replacement: value.replacement, action: value.type === "自然人姓名" || value.type === "企业名称" ? "consistent_alias" : "full_replace", confidence: 1, rule_code: "manual", review_status: "已接受" }) })));
  }

  async function confirm() {
    if (!record || invalidItems.length > 0 || !record.source_current) return false;
    const result = await run("quick-apply", () => api<RedactionRecord>(`/redactions/${record.id}/quick-apply`, { method: "POST" }));
    return result?.status === "confirmed";
  }

  async function cancel() {
    if (record) await run("cancel", () => api<RedactionRecord>(`/redactions/${record.id}/cancel`, { method: "POST" }));
  }

  return {
    records, record, readable, busy, error, notice, detectionMode, setDetectionMode, canAddCaseFacts, invalidItems, requiredItems,
    confirmed: Boolean(record && record.status === "confirmed" && record.source_current),
    canConfirm: Boolean(record && !invalidItems.length && record.source_current),
    detect, addCaseFactsSource, updateItem, removeItem, addItem, confirm, cancel,
  };
}

type Redaction = ReturnType<typeof useRedaction>;

/** 在脱敏后的文本里标出替换过的地方；点一处就去看这一项。 */
function RedactedText({ text, items, onEntity }: { text: string; items: RedactionItem[]; onEntity: (item: RedactionItem) => void }) {
  const grouped = new Map<string, RedactionItem[]>();
  items.filter((item) => item.review_status !== "已移除" && item.action !== "keep" && item.replacement.trim())
    .sort((left, right) => left.start_offset - right.start_offset)
    .forEach((item) => grouped.set(item.replacement, [...(grouped.get(item.replacement) || []), item]));
  const replacements = Array.from(grouped.keys()).sort((left, right) => right.length - left.length);
  const seen = new Map<string, number>();
  const nodes: ReactNode[] = [];
  let cursor = 0;
  while (cursor < text.length) {
    let nextIndex = -1; let nextReplacement = "";
    for (const replacement of replacements) {
      const index = text.indexOf(replacement, cursor);
      if (index >= 0 && (nextIndex < 0 || index < nextIndex)) { nextIndex = index; nextReplacement = replacement; }
    }
    if (!nextReplacement) break;
    const group = grouped.get(nextReplacement) || [];
    const order = seen.get(nextReplacement) || 0;
    const item = group[Math.min(order, group.length - 1)];
    seen.set(nextReplacement, order + 1);
    nodes.push(<Fragment key={cursor}>{text.slice(cursor, nextIndex)}<button type="button" className="masked" title={`查看${entityLabels[item.entity_type] || item.entity_type}`} onClick={() => onEntity(item)}>{item.replacement}</button></Fragment>);
    cursor = nextIndex + nextReplacement.length;
  }
  return <>{nodes}{text.slice(cursor)}</>;
}

/** 原文里标出要遮盖的位置。 */
function SourceText({ text, items }: { text: string; items: RedactionItem[] }) {
  const nodes: ReactNode[] = [];
  let cursor = 0;
  for (const item of items.filter((entry) => entry.review_status !== "已移除" && entry.action !== "keep").sort((a, b) => a.start_offset - b.start_offset)) {
    if (item.start_offset < cursor || item.end_offset > text.length) continue;
    nodes.push(<Fragment key={item.id}>{text.slice(cursor, item.start_offset)}<mark>{text.slice(item.start_offset, item.end_offset)}</mark></Fragment>);
    cursor = item.end_offset;
  }
  return <>{nodes}{text.slice(cursor)}</>;
}

type View = "redacted" | "source" | "items";

export function RedactionStage({ document, redaction }: { document: DocumentItem; redaction: Redaction }) {
  const { record, busy, confirmed } = redaction;
  const [view, setView] = useState<View>("redacted");
  const [focusedId, setFocusedId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const items = record?.items.filter((item) => item.review_status !== "已移除") || [];
  const replaced = items.filter((item) => item.action !== "keep").length;

  useEffect(() => { setFocusedId(null); setEditingId(null); }, [record?.id, record?.status]);
  useEffect(() => {
    if (view === "items" && focusedId) window.document.getElementById(`redaction-item-${focusedId}`)?.scrollIntoView({ block: "center" });
  }, [view, focusedId]);

  const modePick = <select className="pick" aria-label="敏感信息检测方式" value={redaction.detectionMode} onChange={(event) => redaction.setDetectionMode(event.target.value as DetectionMode)}>
    <option value="REGEX_ONLY">本地快速检测</option>
    <option value="REGEX_AND_LLM">AI 增强检测</option>
  </select>;

  if (!redaction.readable) return <Nil title="这份材料还没有可用的文本" />;
  if (!record) return <>
    <PanelNotes problem={redaction.error} notice={redaction.notice} />
    <Nil title="尚未检测敏感信息"><div className="acts">{modePick}<button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => void redaction.detect()}><Play />{busy === "detect" ? "正在检测" : "开始检测"}</button></div></Nil>
  </>;

  const risks = (["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const).map((level) => [level, items.filter((item) => item.risk_level === level).length] as const);
  return <>
    <PanelNotes problem={redaction.error} notice={redaction.notice} />
    <Seg label="查看方式" value={view} onChange={setView} options={[{ value: "redacted", label: "脱敏后" }, { value: "source", label: "原文" }, { value: "items", label: <>逐项审阅 <small>{items.length}</small></> }]} />
    <div className="stage-cols">
      {view === "items" ? <div className="stage-sec">
        {items.length ? <ul className="masks">{items.map((item) => <RedactionItemRow key={item.id} item={item} focused={focusedId === item.id} editing={editingId === item.id} busy={Boolean(busy)}
          onEdit={() => setEditingId(item.id)} onCancel={() => setEditingId(null)} onUpdate={(change) => void redaction.updateItem(item, change).then(() => setEditingId(null))} onDelete={() => void redaction.removeItem(item)} />)}</ul> : <p>没有检出敏感信息。</p>}
        <ManualItem text={document.raw_text || ""} busy={Boolean(busy)} onAdd={redaction.addItem} />
      </div> : <p className="quote tall">{view === "redacted"
        ? <RedactedText text={record.redacted_text || "暂无脱敏文本"} items={items} onEntity={(item) => { setFocusedId(item.id); setView("items"); }} />
        : <SourceText text={document.raw_text || "无原文"} items={items} />}</p>}
      <aside className="note masks-sum">
        <p className="big"><b>{items.length}</b><span>处敏感信息</span></p>
        <ul>{risks.filter(([, count]) => count > 0).map(([level, count]) => <li key={level}><Pip tone={riskTones[level]} />{riskLabels[level]}<b>{count}</b></li>)}
          <li><Pip tone="ok" />已替换<b>{replaced}</b></li></ul>
        <p>{record.detection_mode === "REGEX_AND_LLM" ? "AI 增强检测" : "本地规则检测"}{confirmed && record.confirmed_at ? `，确认于 ${new Date(record.confirmed_at).toLocaleString("zh-CN")}` : ""}</p>
        {!confirmed && redaction.requiredItems.length > 0 && <p><strong>{redaction.requiredItems.length} 项需人工确认</strong></p>}
        {!confirmed && redaction.invalidItems.length > 0 && <p><strong>{redaction.invalidItems.length} 项替换值无效，请先修正</strong></p>}
      </aside>
    </div>
    <StageFoot>
      {modePick}
      <button className="btn" type="button" disabled={Boolean(busy)} onClick={() => void redaction.detect()}><Play />{busy === "detect" ? "正在检测" : "重新检测"}</button>
      {confirmed && <button className="btn quiet" type="button" disabled={Boolean(busy)} onClick={() => void redaction.cancel()}>取消确认</button>}
    </StageFoot>
  </>;
}

function aliasFor(type: string, position: number) {
  return `【${type === "自然人姓名" ? "自然人" : type === "企业名称" ? "企业" : "敏感信息"}_${String(position).slice(0, 3)}】`;
}

/** 人工补一处：输入原文里的文字，位置和别名自动填好。 */
function ManualItem({ text, busy, onAdd }: { text: string; busy: boolean; onAdd: (value: { start: number; end: number; type: string; replacement: string }) => Promise<boolean> }) {
  const [search, setSearch] = useState("");
  const [type, setType] = useState("自定义敏感信息");
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(0);
  const [replacement, setReplacement] = useState("");
  const missing = Boolean(search) && !text.includes(search);

  function locate(value: string) {
    setSearch(value);
    const index = value ? text.indexOf(value) : -1;
    if (index < 0) return;
    setStart(index); setEnd(index + value.length); setReplacement(aliasFor(type, index));
  }
  async function add() {
    if (!await onAdd({ start: Number(start), end: Number(end), type, replacement })) return;
    setSearch(""); setStart(0); setEnd(0); setReplacement("");
  }
  return <details className="fold"><summary>人工新增敏感项</summary>
    <div className="masks-add">
      <label className="field wide"><span>原文中的文字</span><input value={search} onChange={(event) => locate(event.target.value)} />{missing && <small>原文里没有找到这段文字。</small>}</label>
      <label className="field"><span>类型</span><select value={type} onChange={(event) => { setType(event.target.value); if (search) setReplacement(aliasFor(event.target.value, start)); }}>{Object.entries(entityLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="field"><span>替换为</span><input value={replacement} onChange={(event) => setReplacement(event.target.value)} placeholder="留空自动生成别名" /></label>
      <label className="field"><span>开始位置</span><input type="number" min="0" value={start} onChange={(event) => setStart(Number(event.target.value))} /></label>
      <label className="field"><span>结束位置</span><input type="number" min="0" value={end} onChange={(event) => setEnd(Number(event.target.value))} /></label>
      <button className="btn" type="button" disabled={busy || end <= start} onClick={() => void add()}><Plus />新增</button>
    </div>
  </details>;
}

function RedactionItemRow({ item, editing, focused, busy, onEdit, onCancel, onUpdate, onDelete }: { item: RedactionItem; editing: boolean; focused: boolean; busy: boolean; onEdit: () => void; onCancel: () => void; onUpdate: (change: Record<string, unknown>) => void; onDelete: () => void }) {
  const [replacement, setReplacement] = useState(item.replacement);
  const [entityType, setEntityType] = useState(item.entity_type);
  const [action, setAction] = useState<RedactionAction>(item.action);
  useEffect(() => { setReplacement(item.replacement); setEntityType(item.entity_type); setAction(item.action); }, [item]);
  const label = entityLabels[item.entity_type] || item.entity_type;

  return <li id={`redaction-item-${item.id}`} data-focused={focused}>
    <Pip tone={riskTones[item.risk_level]} label={riskLabels[item.risk_level]} />
    <div>
      <p><strong>{label}</strong>{item.replacement || "（空）"}</p>
      <small>{actionLabels[item.action]}，{item.review_status}{item.requires_confirmation ? "，需确认" : ""}，把握 {Math.round(item.confidence * 100)}%</small>
    </div>
    {!editing && <div className="acts">
      <button className="btn sm" type="button" disabled={busy} onClick={() => onUpdate({ review_status: "已接受" })}><Check />接受</button>
      <button className="btn quiet sm" type="button" disabled={busy} onClick={() => onUpdate({ action: "keep", review_status: "已保留" })}>保留</button>
      <button className="icon-button" type="button" aria-label={`修改这处${label}`} title="修改" disabled={busy} onClick={onEdit}><Pencil /></button>
      <button className="icon-button" type="button" aria-label={`移除这处${label}`} title="移除" disabled={busy} onClick={onDelete}><Trash2 /></button>
    </div>}
    {editing && <div className="masks-add">
      <label className="field"><span>类型</span><select value={entityType} onChange={(event) => setEntityType(event.target.value)}>{Object.entries(entityLabels).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
      <label className="field"><span>处理方式</span><select value={action} onChange={(event) => setAction(event.target.value as RedactionAction)}>{Object.entries(actionLabels).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
      <label className="field wide"><span>替换文本</span><input value={replacement} onChange={(event) => setReplacement(event.target.value)} /></label>
      <div className="acts"><button className="btn main sm" type="button" disabled={busy} onClick={() => onUpdate({ entity_type: entityType, replacement, action, review_status: "已接受" })}>保存</button><button className="btn quiet sm" type="button" onClick={onCancel}>取消</button></div>
    </div>}
  </li>;
}
