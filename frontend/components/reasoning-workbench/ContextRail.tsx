"use client";

import { useEffect, useMemo, useState } from "react";
import { BookOpenCheck, FileText, PanelRightClose, PanelRightOpen, Scale, SearchCheck, Sparkles } from "lucide-react";
import type { CaseWorkspace, DocumentItem, IssueLegalCitation } from "@/lib/api";
import { LEGAL_SOURCE_DISCLAIMER, legalSourceProviderLabel } from "@/lib/legal-research";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { StatusBadge } from "@/components/case-workspace/shared";
import { AiContextSummary } from "./AiContextSummary";
import { SourceExcerptViewer } from "./SourceExcerptViewer";
import { EntityCode } from "@/components/ui/ReasoningUI";

type ContextTab = "materials" | "facts" | "laws" | "cases" | "ai";

const tabs: { code: ContextTab; label: string; icon: typeof FileText }[] = [
  { code: "materials", label: "材料", icon: FileText },
  { code: "facts", label: "事实", icon: Scale },
  { code: "laws", label: "法律依据", icon: BookOpenCheck },
  { code: "cases", label: "类案参考", icon: SearchCheck },
  { code: "ai", label: "分析记录", icon: Sparkles },
];

function outputTypeForStep(step: WorkflowStepCode) {
  if (step === "fact_review") return "fact_extraction";
  if (step === "issue_review") return "issue_identification";
  if (step === "legal_research") return "";
  if (step === "legal_analysis") return "legal_analysis";
  if (step === "report") return "legal_report";
  return "";
}

export function ContextRail({ workspace, activeStep, collapsed = false, onToggle }: { workspace: CaseWorkspace; activeStep: WorkflowStepCode; collapsed?: boolean; onToggle?: () => void }) {
  const [activeTab, setActiveTab] = useState<ContextTab>(activeStep === "fact_review" ? "facts" : "materials");
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(workspace.documents[0]?.id || null);
  const selectedDocument = workspace.documents.find((item) => item.id === selectedDocumentId) as DocumentItem | undefined;
  const latestOutput = useMemo(() => {
    const type = outputTypeForStep(activeStep);
    const candidates = type ? workspace.ai_outputs.filter((item) => item.output_type === type) : workspace.ai_outputs;
    return [...candidates].sort((a, b) => b.version - a.version || b.id - a.id)[0];
  }, [activeStep, workspace.ai_outputs]);

  useEffect(() => {
    if (activeStep === "materials") setActiveTab("materials");
    if (activeStep === "fact_review" || activeStep === "issue_review") setActiveTab("facts");
    if (activeStep === "legal_research") setActiveTab("laws");
    if (activeStep === "case_retrieval") setActiveTab("cases");
    if (activeStep === "legal_analysis" || activeStep === "report") setActiveTab("laws");
  }, [activeStep]);

  if (collapsed) {
    return <button type="button" className="flex h-full min-h-48 w-full flex-col items-center gap-3 rounded-lg border border-line bg-white py-4 text-slate-500 shadow-sm hover:bg-[var(--surface-subtle)] hover:text-ink" aria-label="展开案件依据" title="展开案件依据" onClick={onToggle}><PanelRightOpen size={17} /><span className="text-xs [writing-mode:vertical-rl]">案件依据</span></button>;
  }

  return (
    <section className="overflow-hidden rounded-lg border border-line bg-white shadow-sm">
      <div className="border-b border-line px-4 pt-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-ink">案件依据</h2>
          <div className="flex items-center gap-2"><span className="text-xs text-slate-400">当前引用</span>{onToggle && <button type="button" className="button-ghost h-8 w-8 p-0" aria-label="收起案件依据" title="收起案件依据" onClick={onToggle}><PanelRightClose size={16} /></button>}</div>
        </div>
        <div className="flex gap-1 overflow-x-auto pb-0">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.code}
                type="button"
                onClick={() => setActiveTab(tab.code)}
                className={`flex shrink-0 items-center gap-1 border-b-2 px-2 py-2 text-xs font-medium ${activeTab === tab.code ? "border-court text-court" : "border-transparent text-slate-500 hover:text-ink"}`}
              >
                <Icon size={13} />
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>
      <div className="p-4">
        {activeTab === "materials" && (
          <div className="space-y-3">
            {!workspace.documents.length && <ContextPlaceholder title="暂无材料"  />}
            {workspace.documents.map((item) => (
              <button
                type="button"
                key={item.id}
                onClick={() => setSelectedDocumentId(item.id)}
                className={`flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left ${selectedDocumentId === item.id ? "border-court bg-[var(--court-subtle)]" : "border-line hover:bg-[var(--surface-subtle)]"}`}
              >
                <EntityCode kind="document" id={item.id} className="mt-0.5 shrink-0" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-ink">{item.original_filename || item.filename}</span>
                  <span className="mt-1 block text-xs text-slate-500">{item.file_type?.toUpperCase() || "文件"} · {item.processing_status || "已上传"}</span>
                </span>
              </button>
            ))}
            <SourceExcerptViewer document={selectedDocument} />
          </div>
        )}
        {activeTab === "facts" && (
          <div className="space-y-3">
            {!workspace.facts.length && <ContextPlaceholder title="暂无事实"  />}
            {workspace.facts.map((fact) => (
              <article key={fact.id} className="rounded-md border border-line p-3">
                <div className="flex items-center justify-between gap-2">
                  <EntityCode kind="fact" id={fact.id} />
                  <StatusBadge status={fact.status} />
                </div>
                <p className="mt-2 text-sm leading-6 text-slate-700">{fact.human_fact || fact.ai_fact}</p>
                <p className="mt-2 text-xs leading-5 text-slate-500">来源：{fact.source_document || "案件输入"}</p>
              </article>
            ))}
          </div>
        )}
        {activeTab === "laws" && <LegalResearchContext workspace={workspace} />}
        {activeTab === "cases" && <CaseRetrievalContext workspace={workspace} />}
        {activeTab === "ai" && <AiContextSummary output={latestOutput} workspace={workspace} />}
      </div>
    </section>
  );
}

function CaseRetrievalContext({ workspace }: { workspace: CaseWorkspace }) {
  const retrieval = workspace.case_retrieval;
  const run = retrieval?.current_published_run;
  const citations = (retrieval?.citation_decisions || []).filter((item) => item.selection_status === "adopted");
  if (!run) return <ContextPlaceholder title="尚无正式类案参考"  />;
  return <div className="space-y-3">
    <div className="rounded-md border border-[var(--court-border)] bg-[var(--court-subtle)] p-3">
      <div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold text-[var(--court)]">正式类案参考</span><span className="version-chip version-chip-court">V{run.published_version}</span></div>
      <p className="mt-2 text-xs text-slate-500">{citations.length} 条已采用类案 · {run.published_at ? new Date(run.published_at).toLocaleString("zh-CN") : "未记录发布时间"}</p>
    </div>
    {!citations.length && <ContextPlaceholder title="暂无已采用类案"  />}
    {citations.map((citation) => <article key={citation.id} className="rounded-md border border-line p-3"><div className="flex items-start justify-between gap-2"><div className="min-w-0 text-sm font-medium leading-5 text-ink">{citation.source.case_name || "未提供案例名称"}</div><span className="badge-compact bg-[var(--mint-subtle)] text-[var(--mint)]">已采用</span></div><p className="mt-1 text-xs text-slate-500">{citation.source.case_number || "案号未提供"} · {citation.source.court_name || "法院未提供"}</p></article>)}
  </div>;
}

function LegalResearchContext({ workspace }: { workspace: CaseWorkspace }) {
  const run = workspace.legal_research?.current_published_run;
  const citations = (run?.queries.flatMap((query) => query.citations) || []).filter((item) => item.selection_status === "adopted");
  const unique = citations.filter((item, index, values) => values.findIndex((candidate) => candidate.id === item.id) === index);
  if (!run) return <ContextPlaceholder title="尚无正式法律依据"  />;
  return <div className="space-y-3">
    <div className="rounded-md border border-[var(--court-border)] bg-[var(--court-subtle)] p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold text-[var(--court)]">正式法律依据</span><span className="version-chip version-chip-court">V{run.published_version}</span></div><p className="mt-2 text-xs text-slate-500">{unique.length} 条已采用依据 · {run.published_at ? new Date(run.published_at).toLocaleString("zh-CN") : "未记录发布时间"}</p></div>
    {unique.map((citation) => <LawCitation key={citation.id} citation={citation} />)}
  </div>;
}

function LawCitation({ citation }: { citation: IssueLegalCitation }) {
  const warning = citation.source.validation_messages.length > 0;
  return <article className="rounded-md border border-line p-3"><div className="flex items-start justify-between gap-2"><div className="text-sm font-medium leading-5 text-ink">{citation.source.title}</div><span className={`badge-compact ${citation.source.validation_status === "VALID" ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>{citation.source.validation_status}</span></div><p className="mt-1 text-xs text-slate-500">{citation.source.article_number || "无条号"} · {citation.source.version_label || "无版本"}</p>{warning && <p className="mt-2 text-xs leading-5 text-[var(--warning)]">{citation.source.validation_messages.join("；")}</p>}<p className="mt-2 text-[11px] text-slate-400">{legalSourceProviderLabel(citation.source.provider)} · {citation.source.provider}</p></article>;
}

function ContextPlaceholder({ title }: { title: string; description?: string }) {
  return <div className="rounded-md border border-dashed border-line bg-[var(--surface-subtle)] px-4 py-8 text-center"><div className="text-sm font-medium text-ink">{title}</div></div>;
}
