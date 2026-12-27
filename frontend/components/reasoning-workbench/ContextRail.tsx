"use client";

import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import type { CaseWorkspace } from "@/lib/api";
import { legalSourceProviderLabel } from "@/lib/legal-research";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { recordTone } from "@/components/case-workspace/shared";
import { Nil, Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
import { AiContextSummary } from "./AiContextSummary";

type ContextTab = "materials" | "facts" | "laws" | "cases" | "ai";

const TABS: { value: ContextTab; label: string }[] = [
  { value: "materials", label: "材料" },
  { value: "facts", label: "事实" },
  { value: "laws", label: "法条" },
  { value: "cases", label: "类案" },
  { value: "ai", label: "输入" },
];

const TAB_FOR_STEP: Record<WorkflowStepCode, ContextTab> = {
  case_input: "materials", materials: "materials", fact_review: "materials", issue_review: "facts",
  legal_research: "laws", case_retrieval: "cases", legal_analysis: "laws", report: "laws",
};

const OUTPUT_FOR_STEP: Partial<Record<WorkflowStepCode, string>> = {
  fact_review: "fact_extraction", issue_review: "issue_identification", legal_analysis: "legal_analysis", report: "legal_report",
};

/** 案件依据：审阅时对照材料原文、已有事实和已采用的依据。 */
export function ContextRail({ workspace, activeStep, onClose }: { workspace: CaseWorkspace; activeStep: WorkflowStepCode; onClose: () => void }) {
  const [tab, setTab] = useState<ContextTab>(TAB_FOR_STEP[activeStep]);
  const [documentId, setDocumentId] = useState<number | null>(workspace.documents[0]?.id || null);
  const document = workspace.documents.find((item) => item.id === documentId) || workspace.documents[0];
  const latestOutput = useMemo(() => {
    const type = OUTPUT_FOR_STEP[activeStep];
    const candidates = type ? workspace.ai_outputs.filter((item) => item.output_type === type) : workspace.ai_outputs;
    return [...candidates].sort((a, b) => b.version - a.version || b.id - a.id)[0];
  }, [activeStep, workspace.ai_outputs]);

  useEffect(() => { setTab(TAB_FOR_STEP[activeStep]); }, [activeStep]);
  useEffect(() => {
    const close = (event: KeyboardEvent) => { if (event.key === "Escape" && window.innerWidth < 1280) onClose(); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [onClose]);

  return <>
    <button type="button" className="scrim context-scrim" aria-label="关闭案件依据" tabIndex={-1} onClick={onClose} />
    <aside className="context" aria-label="案件依据">
      <header><h2>案件依据</h2><button type="button" className="x" aria-label="关闭案件依据" onClick={onClose}><X /></button></header>
      <Seg small label="依据类型" options={TABS} value={tab} onChange={setTab} />
      <div className="context-body">
        {tab === "materials" && (workspace.documents.length ? <>
          <div className="context-docs">{workspace.documents.map((item) => <button type="button" key={item.id} aria-pressed={item.id === document?.id} onClick={() => setDocumentId(item.id)}>
            <strong>{item.original_filename || item.filename}</strong><small>{item.file_type?.toUpperCase() || "文件"}</small>
          </button>)}</div>
          <p className="quote">{document?.raw_text || "该材料尚无可用解析文本。"}</p>
        </> : <Nil title="暂无材料" />)}
        {tab === "facts" && (workspace.facts.length
          ? <ul className="context-list">{workspace.facts.map((fact) => <li key={fact.id}><p><Pip tone={recordTone(fact.status)} label={fact.status} />{fact.human_fact || fact.ai_fact}</p><small>来源：{fact.source_document || "案件输入"}</small></li>)}</ul>
          : <Nil title="暂无事实" />)}
        {tab === "laws" && <Laws workspace={workspace} />}
        {tab === "cases" && <Cases workspace={workspace} />}
        {tab === "ai" && (latestOutput ? <AiContextSummary output={latestOutput} workspace={workspace} /> : <Nil title="暂无输入记录" />)}
      </div>
    </aside>
  </>;
}

function Published({ count, unit, version, at }: { count: number; unit: string; version: number | null; at: string | null }) {
  return <div><p className="context-sum"><b>{count}</b>{unit}</p><small>V{version ?? "—"} · {at ? new Date(at).toLocaleString("zh-CN") : "未记录发布时间"}</small></div>;
}

function Cases({ workspace }: { workspace: CaseWorkspace }) {
  const run = workspace.case_retrieval?.current_published_run;
  const citations = (workspace.case_retrieval?.citation_decisions || []).filter((item) => item.selection_status === "adopted");
  if (!run) return <Nil title="尚无正式类案参考" />;
  return <><Published count={citations.length} unit="个已采用类案" version={run.published_version} at={run.published_at} />
    <ul className="context-list">{citations.map((citation) => <li key={citation.id}><strong>{citation.source.case_name || "未提供案例名称"}</strong><small>{citation.source.case_number || "案号未提供"} · {citation.source.court_name || "法院未提供"}</small></li>)}</ul></>;
}

function Laws({ workspace }: { workspace: CaseWorkspace }) {
  const run = workspace.legal_research?.current_published_run;
  if (!run) return <Nil title="尚无正式法律依据" />;
  const adopted = (run.queries?.flatMap((query) => query.citations) || []).filter((item) => item.selection_status === "adopted");
  const unique = adopted.filter((item, index, values) => values.findIndex((candidate) => candidate.id === item.id) === index);
  return <><Published count={unique.length} unit="条已采用依据" version={run.published_version} at={run.published_at} />
    <ul className="context-list">{unique.map(({ id, source }) => <li key={id}>
      <p><Pip tone={source.validation_status === "VALID" ? "ok" : "near"} label={source.validation_status} /><strong>{source.title}</strong></p>
      <small>{source.article_number || "无条号"} · {source.version_label || "无版本"} · {legalSourceProviderLabel(source.provider)}</small>
      {source.validation_messages.length > 0 && <small className="text-near-2">{source.validation_messages.join("；")}</small>}
    </li>)}</ul></>;
}
