"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, BookOpenCheck, Bot, CalendarClock, Check,
  Copy, Download, FileDown, FileText, Flag, Gavel, History, Printer,
  ShieldAlert, UserCheck,
} from "lucide-react";
import { API_BASE, apiAccessHeaders, operationId, type AIOutput, type CaseWorkspace, type CaseIssue, type CaseFact } from "@/lib/api";
import { getWorkflowStepConfig, isReviewedIssueStatus } from "@/lib/workflow-config";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { analysisLegalCitations, legalSourceProviderLabel } from "@/lib/legal-research";
import { EmptyState, PanelHeading, StatusBadge } from "./shared";
import { ModificationComparison } from "./ModificationComparison";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

interface ReportSection {
  title: string;
  icon: React.ReactNode;
  anchor: string;
  content: string;
}

function parseReportSections(reportText: string): ReportSection[] {
  const sections: ReportSection[] = [];
  const lines = reportText.split("\n");
  let currentTitle = "报告正文";
  let currentContent: string[] = [];
  let currentAnchor = "body";

  const iconMap: Record<string, React.ReactNode> = {
    "案件信息": <FileText size={15} />,
    "案件摘要": <FileText size={15} />,
    "关键事实": <CalendarClock size={15} />,
    "核心争点": <Gavel size={15} />,
    "风险提示": <ShieldAlert size={15} />,
    "建议行动": <Flag size={15} />,
    "争点分析": <Gavel size={15} />,
    "法律分析": <Gavel size={15} />,
  };

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    const h1Match = line.match(/^# (.+)/);
    const h2Match = line.match(/^## (.+)/);
    const formalMatch = line.match(/^([一二三四五六七八九十]+)、(.+)/);

    if (index === 0 && /法律意见书\s*$/.test(line.trim())) {
      continue;
    }

    if (formalMatch) {
      if (currentContent.some((item) => item.trim())) {
        sections.push({ title: currentTitle, icon: iconMap[currentTitle] || <BookOpenCheck size={15} />, anchor: currentAnchor, content: currentContent.join("\n").trim() });
      }
      currentTitle = `${formalMatch[1]}、${formalMatch[2].trim()}`;
      currentAnchor = `section-${sections.length + 1}`;
      currentContent = [];
    } else if (h1Match) {
      if (currentContent.length > 0) {
        sections.push({ title: currentTitle, icon: iconMap[currentTitle] || <BookOpenCheck size={15} />, anchor: currentAnchor, content: currentContent.join("\n") });
      }
      currentTitle = h1Match[1].trim();
      currentAnchor = currentTitle.toLowerCase().replace(/\s+/g, "-");
      currentContent = [];
    } else if (h2Match) {
      if (currentContent.length > 0) {
        sections.push({ title: currentTitle, icon: iconMap[currentTitle] || <BookOpenCheck size={15} />, anchor: currentAnchor, content: currentContent.join("\n") });
      }
      currentTitle = h2Match[1].trim();
      currentAnchor = currentTitle.toLowerCase().replace(/\s+/g, "-");
      currentContent = [];
    } else {
      currentContent.push(line);
    }
  }
  if (currentContent.some((item) => item.trim())) {
    sections.push({ title: currentTitle, icon: iconMap[currentTitle] || <BookOpenCheck size={15} />, anchor: currentAnchor, content: currentContent.join("\n").trim() });
  }
  return sections;
}

function ReportSectionCard({ section }: { section: ReportSection }) {
  return (
    <article className="report-section-card border-b border-slate-200 py-5 last:border-b-0" id={section.anchor}>
      <h3 className="mb-3 text-[16px] font-semibold tracking-wide text-slate-900">{section.title}</h3>
      <div className="max-w-none text-[15px] leading-8 text-slate-800">
        {renderSectionLines(section.content)}
      </div>
    </article>
  );
}

/** Render a report section body with semantic structure:
 *  - `### Heading` -> <h4>
 *  - `- item`      -> <ul><li>
 *  - plain lines   -> <p>
 *  Markdown markers never leak into the document. */
function renderSectionLines(raw: string): React.ReactNode {
  const lines = raw.split("\n");
  const nodes: React.ReactNode[] = [];
  let listBuf: string[] = [];

  function flushList() {
    if (!listBuf.length) return;
    nodes.push(<ul key={`ul-${nodes.length}`} className="my-2 list-disc pl-5 space-y-1">{listBuf.map((item, i) => <li key={i} className="text-[15px] leading-7">{item}</li>)}</ul>);
    listBuf = [];
  }

  lines.forEach((line, idx) => {
    const h3 = line.match(/^###\s+(.+)/);
    const bullet = line.match(/^[-*•]\s+(.+)/);
    const cleanLine = line
      .replace(/\*\*([^*]+)\*\*/g, "$1")
      .replace(/__([^_]+)__/g, "$1")
      .replace(/`([^`]+)`/g, "$1");
    if (h3) {
      flushList();
      nodes.push(<h4 key={`h4-${idx}`} className="mt-4 mb-1 text-[15px] font-semibold text-[var(--ink)]">{h3[1]}</h4>);
    } else if (bullet) {
      listBuf.push(bullet[1]);
    } else {
      flushList();
      if (line.trim() === "") {
        nodes.push(<div key={`gap-${idx}`} className="h-2" />);
      } else {
        nodes.push(<p key={`p-${idx}`} className="min-h-[1.6em] text-justify indent-8 first:indent-0">{cleanLine}</p>);
      }
    }
  });
  flushList();
  return nodes;
}

function ReportVersionHistory({ outputs, current }: { outputs: AIOutput[]; current?: AIOutput }) {
  const [open, setOpen] = useState(false);
  const [activeId, setActiveId] = useState<number | null>(null);
  const history = outputs.filter((item) => item.id !== current?.id);
  if (!history.length) return null;
  const active = outputs.find((item) => item.id === activeId) || history[0];
  return (
    <div className="rounded-md border border-line bg-[var(--surface-subtle)]">
      <button type="button" className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left" onClick={() => setOpen((v) => !v)}>
        <span className="flex items-center gap-2 text-xs font-medium text-slate-600">
          <History size={14} className="text-slate-400" />
          意见书形成历史
        </span>
        <span className="text-[11px] text-slate-500">{outputs.length} 次生成</span>
      </button>
      {open && (
        <div className="border-t border-line-subtle px-3 py-3">
          <div className="flex flex-wrap gap-2">
            {outputs.map((item) => (
              <button key={item.id} type="button" onClick={() => setActiveId(item.id)}
                className={`version-chip ${item.id === active.id ? "version-chip-court" : ""}`}>
                <span className="text-slate-400">G</span><span className="font-semibold">{item.version}</span>
              </button>
            ))}
          </div>
          <pre className="neutral-surface mt-3 max-h-56 overflow-auto whitespace-pre-wrap p-3 text-xs leading-6 text-slate-700">
            {active.reviewed_content || active.content}
          </pre>
        </div>
      )}
    </div>
  );
}

function ReportReviewControls({ report, busy, request }: { report: AIOutput; busy: boolean; request: Request }) {
  const [draft, setDraft] = useState(report.reviewed_content || report.content);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    setDraft(report.reviewed_content || report.content);
    setEditing(false);
  }, [report.id, report.reviewed_content, report.content]);

  const review = (action: "接受" | "修改") => request(`/ai-outputs/${report.id}/review`, "POST", {
    action,
    human_revision: action === "修改" ? draft : "",
    reason: action === "修改" ? "律师审阅并修订法律意见书草稿。" : "律师审阅后确认法律意见书草稿。",
  });

  return (
    <section className="rounded-lg border border-[var(--warning-border)] bg-[var(--warning-bg)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-ink">法律意见书待复核</h3>

        </div>
        <div className="flex flex-wrap gap-2">
          <button className="button-primary" type="button" disabled={busy} onClick={() => void review("接受")}>
            <Check size={16} />确认草稿
          </button>
          <button className="button-secondary" type="button" disabled={busy} onClick={() => setEditing((value) => !value)}>
            {editing ? "取消修改" : "修改草稿"}
          </button>
        </div>
      </div>
      {editing && (
        <div className="mt-4 border-t border-[var(--warning-border)] pt-4">
          <textarea
            className="min-h-[28rem] w-full rounded-md border border-line bg-white px-4 py-3 text-sm leading-7 text-ink"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          <button className="button-primary mt-3" type="button" disabled={busy || !draft.trim()} onClick={() => void review("修改")}>
            <UserCheck size={16} />保存修改并确认
          </button>
        </div>
      )}
    </section>
  );
}

export function ReportPanel({ caseId, workspace, busy, request, onBackToAnalysis }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onBackToAnalysis?: () => void }) {
  const step = getWorkflowStepConfig("report");
  const [copied, setCopied] = useState(false);
  const [wordBusy, setWordBusy] = useState(false);
  const [exportNotice, setExportNotice] = useState("");

  if (workspace.case.workflow_mode !== "ai_case") {
    const draft = workspace.ai_outputs.filter((o) => o.output_type === "draft").sort((a, b) => b.version - a.version)[0];
    return (
      <section className="space-y-5">
        <PanelHeading title={step.title}  />
        {draft ? (
          <section className="workspace-card">
            <div className="flex items-center gap-2"><EntityCode kind="report" id={draft.id} /><h3 className="font-semibold text-ink">{draft.title}</h3><StatusBadge status={draft.review_status} /></div>
            <div className="mt-4 whitespace-pre-wrap text-sm leading-8 text-slate-700">{draft.reviewed_content || draft.content}</div>
          </section>
        ) : <EmptyState title="尚未生成文书"  />}
      </section>
    );
  }

  const reports = workspace.ai_outputs.filter((o) => o.output_type === "legal_report").sort((a, b) => b.version - a.version);
  const report = reports.find((o) => o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version);
  const approved = workspace.ai_outputs.filter((o) => o.output_type === "legal_analysis" && o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version && ["已接受", "已修改"].includes(o.review_status)).length;
  const ready = (workspace.workflow_state?.report_ready ?? approved > 0) && workspace.case.analysis_version > 0;
  const dataMode = "案件数据";
  const deterministicReport = report?.input_snapshot_json?.provider_mode === "LOCAL_DETERMINISTIC";
  const genMode = deterministicReport ? "确定性模板组装" : report?.execution_mode === "llm" ? "模型辅助形成" : report?.execution_mode === "fallback" ? "备用模式" : "未标注";
  const reportPublished = (report?.report_version ?? 0) > 0;
  const reportReviewed = Boolean(report && ["已接受", "已修改"].includes(report.review_status));
  const reportStatusLabel = reportReviewed ? (report?.review_status === "已修改" ? "已修改" : "已审核") : "待人工确认";
  const reportMeta = report?.meta_json && typeof report.meta_json === "object" ? report.meta_json as Record<string, unknown> : {};
  const qualityMeta = reportMeta.document_quality && typeof reportMeta.document_quality === "object" ? reportMeta.document_quality as Record<string, unknown> : {};
  const qualityScore = typeof qualityMeta.score === "number" ? qualityMeta.score : null;
  const qualityChecks = qualityMeta.checks && typeof qualityMeta.checks === "object" ? qualityMeta.checks as Record<string, unknown> : {};
  const qualityIssues = Array.isArray(qualityMeta.issues) ? qualityMeta.issues.map(String) : [];
  const qualityItems = [
    ["markdown_clean", "无 Markdown 与特殊符号"],
    ["punctuation_clean", "标点与重复句号规范"],
    ["sections_complete", "正式章节完整"],
    ["signature_fields_present", "签发信息栏完整"],
  ] as const;

  function downloadReport() {
    if (!report) return;
    const content = report.reviewed_content || report.content;
    const blob = new Blob(["\ufeff", content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${workspace.case.title.replace(/[\\/:*?"<>|]/g, "-")}-法律意见书.txt`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function copyReport() {
    if (!report) return;
    await navigator.clipboard.writeText(report.reviewed_content || report.content);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  }

  async function downloadWordReport() {
    if (!report || wordBusy) return;
    setWordBusy(true);
    setExportNotice("");
    try {
      const response = await fetch(`${API_BASE}/ai-outputs/${report.id}/export.docx`, { headers: apiAccessHeaders() });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(typeof detail?.detail === "string" ? detail.detail : "Word 文书导出失败");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${workspace.case.title.replace(/[\\/:*?"<>|]/g, "-")}-法律意见书.docx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setExportNotice("正式 Word 文书已导出");
    } catch (error) {
      setExportNotice(error instanceof Error ? error.message : "Word 文书导出失败");
    } finally {
      setWordBusy(false);
    }
  }

  const sections = useMemo(() => report ? parseReportSections(report.reviewed_content || report.content) : [], [report]);
  const reportAnalysisIds = new Set(report && Array.isArray(report.input_snapshot_json?.analysis_ids) ? report.input_snapshot_json.analysis_ids.map(Number).filter(Number.isFinite) : []);
  const seenCitationIds = new Set<number>();
  const reportCitations = workspace.ai_outputs
    .filter((o) => o.output_type === "legal_analysis" && reportAnalysisIds.has(o.id))
    .flatMap((o) => analysisLegalCitations(o, workspace))
    .filter((c) => !seenCitationIds.has(c.citation_id) && Boolean(seenCitationIds.add(c.citation_id)));

  const keyFacts = workspace.facts.filter((f) => f.status === "已确认").slice(0, 8);
  const activeIssues = workspace.issues.filter((i) => isReviewedIssueStatus(i.status));

  return (
    <section className="space-y-5">
      {/* Header */}
      <PanelHeading
        title={step.title}

        action={
          <div className="report-action-toolbar">
            <button className="button-primary" disabled={Boolean(busy) || !ready} onClick={() => request(`/cases/${caseId}/legal-analysis-report`)}>
              <FileText size={16} />{report ? "重新形成意见书" : "形成法律意见书"}
            </button>
            {report && reportReviewed && !reportPublished && (
              <button className="button-primary report-publish-button" disabled={Boolean(busy) || !["已接受", "已修改"].includes(report.review_status)}
                onClick={() => request(`/cases/${caseId}/reports/${report.id}/publish`, "POST", {
                  operation_id: operationId(`report-${caseId}-${report.id}`),
                  reason: "人工复核后正式发布。",
                })}>
                <Check size={16} />正式发布
              </button>
            )}
            {report && <button className="button-secondary" type="button" onClick={() => void copyReport()}><Copy size={16} />{copied ? "已复制" : "复制正文"}</button>}
            {report && <button className="button-secondary" type="button" disabled={wordBusy} onClick={() => void downloadWordReport()}><FileDown size={16} />{wordBusy ? "正在导出" : "下载正式 Word"}</button>}
            {report && <div className="report-secondary-actions"><button type="button" onClick={downloadReport} title="下载纯文本" aria-label="下载纯文本"><Download size={16} /></button><button type="button" onClick={() => window.print()} title="打印法律意见书" aria-label="打印法律意见书"><Printer size={16} /></button></div>}
          </div>
        }
      />

      {/* Audit banner */}
      {report && (
        <div className="report-verification-strip">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="flex items-center gap-1 text-slate-500"><FileText size={13} />数据模式：{dataMode}</span>
            <span className="flex items-center gap-1 text-slate-500"><CalendarClock size={13} />生成时间：{new Date(report.created_at).toLocaleString("zh-CN")}</span>
            <span className="flex items-center gap-1 text-slate-500"><History size={13} />版本：生成 G{report.version} · 事实 V{report.fact_version} · 争点 V{report.issue_version}</span>
            {qualityScore !== null && <span className="flex items-center gap-1 text-[var(--mint)]"><Check size={13} />格式质检：{qualityScore} 分</span>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className={`status-badge ${reportReviewed ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
              {reportStatusLabel}
            </span>
            <span className={`status-badge ${reportPublished ? "status-confirmed" : "status-pending"}`}>{reportPublished ? `正式版本 R${report.report_version}` : "尚未发布"}</span>
          </div>
        </div>
      )}

      {exportNotice && (
        <div className={`feedback-state ${exportNotice.includes("失败") ? "border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]" : "border-[var(--mint-border)] bg-[var(--mint-subtle)] text-[var(--mint)]"}`}>
          {exportNotice}
        </div>
      )}

      {report && qualityScore !== null && (
        <section className="report-quality-gate">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-semibold text-ink">发布前文书质检</h3>
              <p className="mt-1 text-xs text-slate-500">{activeIssues.length} 个争点 · {reportCitations.length} 条引用</p>
            </div>
            <span className={`status-badge ${qualityScore === 100 ? "bg-[var(--mint-subtle)] text-[var(--mint)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
              {qualityScore} 分
            </span>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {qualityItems.map(([key, label]) => {
              const passed = qualityChecks[key] === true;
              return (
                <div key={key} className={`flex items-center gap-2 rounded-md border px-3 py-2 text-xs ${passed ? "border-[var(--mint-border)] bg-[var(--mint-subtle)] text-[var(--mint)]" : "border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
                  {passed ? <Check size={14} /> : <AlertTriangle size={14} />}
                  <span>{label}</span>
                </div>
              );
            })}
          </div>
          {qualityIssues.length > 0 && <p className="mt-3 text-xs text-[var(--warning)]">待处理：{qualityIssues.join("；")}</p>}
        </section>
      )}

      {!ready && !report && (
        <div className="feedback-state border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]">
          <div className="flex min-w-0 flex-1 items-start gap-2"><AlertTriangle size={17} className="mt-0.5 shrink-0" /><span>请先完成分析意见复核并发布正式版本，再形成法律意见书。</span></div>
          {onBackToAnalysis && <button type="button" className="button-secondary shrink-0" onClick={onBackToAnalysis}>返回分析意见</button>}
        </div>
      )}

      {!report ? (
        <EmptyState title="尚未形成法律意见书"  />
      ) : (
        <>
          {!reportReviewed && <ReportReviewControls report={report} busy={Boolean(busy)} request={request} />}

          {/* Formal legal-opinion paper */}
          <div className="legal-opinion-paper print:max-w-none print:border-0 print:shadow-none">
            <div className="legal-opinion-masthead">
              <h2>法律意见书</h2>
              <div className="mt-3 text-sm text-slate-700">关于{workspace.case.title}</div>
              <div className="mt-3 flex flex-wrap justify-center gap-x-5 gap-y-1 text-xs text-slate-500">
                <span>申请人：{workspace.case.claimant}</span>
                <span>被申请人：{workspace.case.employer}</span>
                <span>类型：{workspace.case.case_type}</span>
                <span>文书版本：R{report.report_version > 0 ? report.report_version : report.version}</span>
              </div>
            </div>
          {(keyFacts.length > 0) && (
            <div className="px-8 pt-6">
              <div className="mb-3 flex items-center gap-2">
                <CalendarClock size={16} className="text-[var(--court)]" />
                <h3 className="font-semibold text-ink">事实认定</h3>
              </div>
              <div className="relative border-l-2 border-[var(--court-border)] pl-4">
                {keyFacts.map((fact, idx) => (
                  <div key={fact.id} className="relative pb-3 last:pb-0">
                    <span className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full border-2 border-[var(--court)] bg-white" />
                    <span className="text-xs font-medium text-slate-400">{idx + 1}.</span>
                    <p className="mt-0.5 text-sm leading-6 text-slate-700">{fact.human_fact || fact.ai_fact}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

            <div className="px-10 py-6">
              {sections.length > 0 ? (
                sections.map((section) => (
                  <ReportSectionCard key={section.anchor} section={section} />
                ))
              ) : (
                <section className="rounded-lg border border-line bg-white">
                  <div className="whitespace-pre-wrap text-sm leading-8 text-slate-700">{report.reviewed_content || report.content}</div>
                </section>
              )}
            </div>
            <div className="border-t border-slate-200 px-10 py-4 text-center text-[11px] text-slate-400">
              文书版本 R{report.report_version > 0 ? report.report_version : report.version} · 形成后须由承办律师复核签发
            </div>
          </div>

          {/* Technical audit information stays available without dominating the legal work product. */}
          <details className="rounded-lg border border-line bg-white p-5">
            <summary className="flex cursor-pointer list-none items-center gap-2">
              <History size={16} className="text-slate-500" />
              <span className="font-semibold text-ink">技术审计信息</span>
            </summary>
            <div className="mt-4 grid gap-4 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-4">
              <AuditItem icon={<Bot size={14} />} label="生成方式" value={genMode} />
              <AuditItem icon={<FileText size={14} />} label="数据模式" value={dataMode} />
              <AuditItem icon={<History size={14} />} label="事实版本" value={`V${report.fact_version}`} />
              <AuditItem icon={<History size={14} />} label="争点版本" value={`V${report.issue_version}`} />
              <AuditItem icon={<History size={14} />} label="分析版本" value={`V${report.analysis_version}`} />
            </div>
          </details>

          {/* Modification records */}
          <section className="rounded-lg border border-line bg-white p-5">
            <div className="mb-4 flex items-center gap-2">
              <UserCheck size={16} className="text-[var(--court)]" />
              <h3 className="font-semibold text-ink">律师审核记录</h3>
            </div>
            <ModificationComparison
              traces={workspace.traces.filter((t) => t.ai_output_id === report.id || t.object_type === "report" || t.object_type === "legal_analysis").slice(0, 10)}
              emptyLabel=""
            />
          </section>

          {reports.length > 1 && <ReportVersionHistory outputs={reports} current={report} />}
        </>
      )}
    </section>
  );
}

function AuditItem({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="rounded-md border border-line bg-[var(--surface-subtle)] p-3">
      <div className="flex items-center gap-1.5 text-xs text-slate-500">{icon}{label}</div>
      <div className="mt-1 text-sm font-semibold text-ink">{value}</div>
    </div>
  );
}
