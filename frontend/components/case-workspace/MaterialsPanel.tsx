"use client";

import { type ChangeEvent, useMemo, useState } from "react";
import Link from "next/link";
import { Check, ChevronRight, Download, Eye, FileUp, ShieldCheck, Trash2 } from "lucide-react";
import type { CaseFact, DocumentItem, RedactionRecord } from "@/lib/api";
import type { Tone } from "@/lib/tone";
import { Nil } from "@/components/ui/Display";
import { RedactionStage, useRedaction } from "./RedactionWorkspace";
import { PanelNotes } from "./shared";
import { Cells, StageHead, StepBoard } from "./StepBoard";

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

const isDone = (record?: RedactionRecord) => Boolean(record && record.status === "confirmed" && record.source_current);

function materialState(item: DocumentItem, record?: RedactionRecord): { label: string; tone: Tone } {
  if (["parse_failed", "analysis_failed"].includes(item.processing_status)) return { label: documentStatusLabel[item.processing_status], tone: "miss" };
  if (!record) return { label: "未检测", tone: "none" };
  if (isDone(record)) return { label: "已确认", tone: "ok" };
  if (record.status === "failed") return { label: "识别失败", tone: "miss" };
  if (record.status === "cancelled") return { label: "已取消", tone: "near" };
  if (!record.source_current || ["stale", "superseded"].includes(record.status)) return { label: "已失效", tone: "miss" };
  return { label: "待审阅", tone: "near" };
}

const CHIP: Record<Tone, string> = { ok: "ok", near: "near", miss: "miss", draft: "", none: "" };

export function MaterialsPanel({ caseId, rawFacts, documents, facts, busy, onUpload, onDownload, onDelete, onWorkspaceReload, onContinue }: {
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
  const derived = useMemo(() => documents.filter((item) => item.processing_status === "derived" || item.parsed_json.source_type === "verified_legal_document"), [documents]);
  const sources = useMemo(() => documents.filter((item) => !derived.includes(item)), [documents, derived]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const active = sources.find((item) => item.id === activeId) || sources.find((item) => Boolean(item.raw_text?.trim())) || sources[0];
  const redaction = useRedaction({ caseId, rawFacts, documents: sources, document: active, onWorkspaceReload });
  const latest = useMemo(() => latestRecordByDocument(redaction.records), [redaction.records]);

  const states = sources.map((item) => ({ item, state: materialState(item, latest.get(item.id)) }));
  const waiting = states.filter(({ state }) => state.tone !== "ok");
  const others = waiting.filter(({ item }) => item.id !== active?.id && Boolean(item.raw_text?.trim()));
  const working = Boolean(busy) || Boolean(redaction.busy);

  async function confirm() {
    if (redaction.confirmed) { if (others[0]) setActiveId(others[0].item.id); else onContinue(); return; }
    if (!await redaction.confirm()) return;
    // 还有别的材料没确认就先看下一份，全部确认了再进入事实整理
    if (others[0]) setActiveId(others[0].item.id); else onContinue();
  }

  const name = active ? active.original_filename || active.filename : "";
  const legacy = active ? ["legacy_local", "inline_text", "case_raw_facts"].includes(active.storage_provider) : false;
  const record = active ? latest.get(active.id) : undefined;
  const state = active ? materialState(active, record) : null;
  const cited = active ? facts.filter((fact) => fact.source_document === name || fact.source_document === active.filename).length : 0;
  const tone: Tone = !sources.length ? "none" : states.some(({ state: { tone: current } }) => current === "miss") ? "miss" : waiting.length ? "near" : "ok";

  return <>
    <StepBoard
      tone={tone}
      count={sources.length ? (waiting.length || sources.length) : undefined}
      unit={!sources.length ? "尚无案件材料" : waiting.length ? "份材料待脱敏" : "份材料已脱敏"}
      listLabel="案件材料"
      items={states.map(({ item, state: { label, tone: current } }) => ({ key: item.id, tone: current, title: item.original_filename || item.filename, value: label }))}
      activeKey={active?.id}
      onSelect={(key) => setActiveId(Number(key))}
      top={sources.length ? <Cells label="已确认脱敏" done={sources.length - waiting.length} total={sources.length} /> : undefined}
      foot={<>
        {active && <button className="btn step-go" type="button" disabled={working || (!redaction.confirmed && !redaction.canConfirm)} onClick={() => void confirm()}>
          <Check />{redaction.confirmed ? (others.length ? "看下一份待确认的材料" : "已确认，进入事实确认") : (others.length ? "确认脱敏，看下一份" : "确认脱敏并进入事实确认")}<ChevronRight />
        </button>}
        <div className="row">
          <label className="btn glass cursor-pointer" aria-disabled={working}><FileUp />{busy === "upload" ? "正在上传" : "上传材料"}<input className="sr-only" type="file" disabled={working} accept=".txt,.pdf,.docx,.jpg,.jpeg,.png,.webp" onChange={onUpload} /></label>
          {redaction.canAddCaseFacts && <button className="btn glass" type="button" disabled={working} onClick={() => void redaction.addCaseFactsSource()}><ShieldCheck />纳入原始事实</button>}
        </div>
      </>}
    >
      {!active || !state ? <><PanelNotes problem={redaction.error} notice={redaction.notice} /><Nil title="上传 TXT、PDF、DOCX 或图片，先脱敏再整理事实" /></> : <div className="turn" key={active.id}>
        <StageHead
          kicker={<>{active.file_type?.toUpperCase() || "文件"}<span>{documentStatusLabel[active.processing_status] || (active.raw_text ? "已解析" : "待解析")}</span>{record && <span>脱敏 R{record.version}</span>}<span>事实引用 {cited} 处</span></>}
          title={name}
          side={<>
            <span className={`chip ${CHIP[state.tone]}`}>{state.label}</span>
            {!legacy && <button className="icon-button" type="button" title="下载材料" aria-label={`下载 ${name}`} disabled={Boolean(busy)} onClick={() => onDownload(active)}><Download /></button>}
            <button className="icon-button" type="button" title="删除材料" aria-label={`删除 ${name}`} disabled={working} onClick={() => onDelete(active)}><Trash2 /></button>
          </>}
        />
        {active.parsed_json.requires_review === true && <div className="ban">OCR 已识别，请核对文字。</div>}
        <RedactionStage document={active} redaction={redaction} />
      </div>}
    </StepBoard>

    {derived.length > 0 && <section className="dossier" data-open="true" aria-label="案件文书归档">
      <header><h2>已归档 {derived.length} 份文书</h2></header>
      <ul className="stage-lines">{derived.map((item) => <li key={item.id}>
        <span className="flex-1 min-w-0 break-all">{item.original_filename || item.filename}</span>
        {typeof item.parsed_json.report_id === "string" && <Link className="btn sm" href={`/legal-docs?report=${item.parsed_json.report_id}&matter=${caseId}`}><Eye />查看文书</Link>}
        <button type="button" className="btn sm" disabled={Boolean(busy)} onClick={() => onDownload(item)}><Download />下载</button>
      </li>)}</ul>
    </section>}
  </>;
}
