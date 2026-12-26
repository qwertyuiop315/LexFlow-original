"use client";

import { useEffect, useMemo, useState } from "react";
import { Check, Copy, Download, FileDown, FileText, Pencil, Printer, RefreshCw, Save, UserCheck } from "lucide-react";
import { API_BASE, apiAccessHeaders, operationId, type AIOutput, type CaseWorkspace } from "@/lib/api";
import { isReviewedIssueStatus } from "@/lib/workflow-config";
import { analysisLegalCitations } from "@/lib/legal-research";
import type { Tone } from "@/lib/tone";
import { Nil, Pip } from "@/components/ui/Display";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import { StatusBadge } from "./shared";
import { Cells, Facts, StageFoot, StageHead, StepBoard } from "./StepBoard";
import { ModificationComparison } from "./ModificationComparison";
import "./report.css";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

interface ReportSection {
  title: string;
  anchor: string;
  content: string;
}

function parseReportSections(reportText: string): ReportSection[] {
  const sections: ReportSection[] = [];
  const lines = reportText.split("\n");
  let currentTitle = "报告正文";
  let currentContent: string[] = [];
  let currentAnchor = "body";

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
        sections.push({ title: currentTitle, anchor: currentAnchor, content: currentContent.join("\n").trim() });
      }
      currentTitle = `${formalMatch[1]}、${formalMatch[2].trim()}`;
      currentAnchor = `section-${sections.length + 1}`;
      currentContent = [];
    } else if (h1Match) {
      if (currentContent.length > 0) {
        sections.push({ title: currentTitle, anchor: currentAnchor, content: currentContent.join("\n") });
      }
      currentTitle = h1Match[1].trim();
      currentAnchor = currentTitle.toLowerCase().replace(/\s+/g, "-");
      currentContent = [];
    } else if (h2Match) {
      if (currentContent.length > 0) {
        sections.push({ title: currentTitle, anchor: currentAnchor, content: currentContent.join("\n") });
      }
      currentTitle = h2Match[1].trim();
      currentAnchor = currentTitle.toLowerCase().replace(/\s+/g, "-");
      currentContent = [];
    } else {
      currentContent.push(line);
    }
  }
  if (currentContent.some((item) => item.trim())) {
    sections.push({ title: currentTitle, anchor: currentAnchor, content: currentContent.join("\n").trim() });
  }
  return sections;
}

/** 正文按结构排版：### 是小标题，- 是列表，其余是段落；Markdown 符号不会漏进文书。 */
function renderSectionLines(raw: string): React.ReactNode {
  const nodes: React.ReactNode[] = [];
  let bullets: string[] = [];

  function flush() {
    if (!bullets.length) return;
    nodes.push(<ul key={`ul-${nodes.length}`}>{bullets.map((item, index) => <li key={index}>{item}</li>)}</ul>);
    bullets = [];
  }

  raw.split("\n").forEach((line, index) => {
    const heading = line.match(/^###\s+(.+)/);
    const bullet = line.match(/^[-*•]\s+(.+)/);
    if (heading) { flush(); nodes.push(<h4 key={index}>{heading[1]}</h4>); }
    else if (bullet) bullets.push(clean(bullet[1]));
    else { flush(); if (line.trim()) nodes.push(<p key={index}>{clean(line)}</p>); }
  });
  flush();
  return nodes;
}

function clean(line: string) {
  return line.replace(/\*\*([^*]+)\*\*/g, "$1").replace(/__([^_]+)__/g, "$1").replace(/`([^`]+)`/g, "$1");
}

function ReportVersionHistory({ outputs, current }: { outputs: AIOutput[]; current: AIOutput }) {
  const [activeId, setActiveId] = useState<string | null>(null);
  const history = outputs.filter((item) => item.id !== current.id);
  if (!history.length) return null;
  const active = outputs.find((item) => String(item.id) === activeId) || history[0];
  return <details className="fold"><summary>意见书形成历史，共 {outputs.length} 次</summary>
    <div className="stage-sec">
      <Seg small label="选择一次生成" value={String(active.id)} onChange={setActiveId} options={outputs.map((item) => ({ value: String(item.id), label: `G${item.version}` }))} />
      <pre className="quote tall">{active.reviewed_content || active.content}</pre>
    </div>
  </details>;
}

const QUALITY_ITEMS = [
  ["markdown_clean", "无 Markdown 与特殊符号"],
  ["punctuation_clean", "标点与重复句号规范"],
  ["sections_complete", "正式章节完整"],
  ["signature_fields_present", "签发信息栏完整"],
] as const;

type Props = { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onBackToAnalysis?: () => void };

export function ReportPanel(props: Props) {
  return props.workspace.case.workflow_mode === "ai_case" ? <LegalReport {...props} /> : <DraftReport workspace={props.workspace} />;
}

/** 普通案件没有意见书的形成和发布流程，这里只供查看。 */
function DraftReport({ workspace }: { workspace: CaseWorkspace }) {
  const latest = (type: string) => workspace.ai_outputs.filter((o) => o.output_type === type).sort((a, b) => b.version - a.version)[0];
  const draft = latest("draft") || latest("legal_report");
  const text = draft ? draft.reviewed_content || draft.content : "";
  const reviewed = Boolean(draft && ["已接受", "已修改"].includes(draft.review_status));
  return <StepBoard tone={!draft ? "none" : reviewed ? "ok" : "near"} unit={draft ? draft.title : "尚未生成文书"} top={draft && <p className="step-say">第 {draft.version} 版</p>}>
    {draft ? <div className="turn">
      <StageHead kicker={<EntityCode kind="report" id={draft.id} />} title={draft.title} side={<StatusBadge status={draft.review_status} />} />
      <article className="opinion">{parseReportSections(text).map((section) => <section key={section.anchor}>{section.anchor !== "body" && <h3>{section.title}</h3>}{renderSectionLines(section.content)}</section>)}</article>
    </div> : <Nil title="完成分析后可在这里查看文书" />}
  </StepBoard>;
}

function LegalReport({ caseId, workspace, busy, request, onBackToAnalysis }: Props) {
  const [copied, setCopied] = useState(false);
  const [wordBusy, setWordBusy] = useState(false);
  const [exportNotice, setExportNotice] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [activeAnchor, setActiveAnchor] = useState("");

  const reports = workspace.ai_outputs.filter((o) => o.output_type === "legal_report").sort((a, b) => b.version - a.version);
  const report = reports.find((o) => o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version);
  const approved = workspace.ai_outputs.filter((o) => o.output_type === "legal_analysis" && o.fact_version === workspace.case.fact_version && o.issue_version === workspace.case.issue_version && ["已接受", "已修改"].includes(o.review_status)).length;
  const ready = (workspace.workflow_state?.report_ready ?? approved > 0) && workspace.case.analysis_version > 0;
  const deterministicReport = report?.input_snapshot_json?.provider_mode === "LOCAL_DETERMINISTIC";
  const genMode = deterministicReport ? "确定性模板组装" : report?.execution_mode === "llm" ? "模型辅助形成" : report?.execution_mode === "fallback" ? "备用模式" : "未标注";
  const reportPublished = (report?.report_version ?? 0) > 0;
  const reportReviewed = Boolean(report && ["已接受", "已修改"].includes(report.review_status));
  const reportMeta = report?.meta_json && typeof report.meta_json === "object" ? report.meta_json as Record<string, unknown> : {};
  const qualityMeta = reportMeta.document_quality && typeof reportMeta.document_quality === "object" ? reportMeta.document_quality as Record<string, unknown> : {};
  const qualityScore = typeof qualityMeta.score === "number" ? qualityMeta.score : null;
  const qualityChecks = qualityMeta.checks && typeof qualityMeta.checks === "object" ? qualityMeta.checks as Record<string, unknown> : {};
  const qualityIssues = Array.isArray(qualityMeta.issues) ? qualityMeta.issues.map(String) : [];
  const versionLabel = report ? `R${report.report_version > 0 ? report.report_version : report.version}` : "";

  useEffect(() => { setEditing(false); setDraft(report ? report.reviewed_content || report.content : ""); }, [report?.id, report?.reviewed_content, report?.content]);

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
  // 第一个标题之前的称呼和引言排在最前面，不单独成节
  const opening = sections.length > 1 && sections[0].anchor === "body" ? sections[0] : null;
  const chapters = opening ? sections.slice(1) : sections;
  const stops = [...(keyFacts.length ? [{ anchor: "report-facts", title: "事实认定" }] : []), ...chapters];

  // 目录跟着正文滚动走
  useEffect(() => {
    if (!report) return;
    const follow = () => {
      const passed = stops.filter(({ anchor }) => { const top = document.getElementById(anchor)?.getBoundingClientRect().top; return top !== undefined && top < 160; });
      setActiveAnchor((passed[passed.length - 1] || stops[0])?.anchor || "");
    };
    follow();
    window.addEventListener("scroll", follow, { passive: true });
    return () => window.removeEventListener("scroll", follow);
  }, [report, sections, editing]);

  const review = async (action: "接受" | "修改") => {
    if (!report) return;
    const ok = await request(`/ai-outputs/${report.id}/review`, "POST", {
      action,
      human_revision: action === "修改" ? draft : "",
      reason: action === "修改" ? "律师审阅并修订法律意见书草稿。" : "律师审阅后确认法律意见书草稿。",
    });
    if (ok) setEditing(false);
  };
  const form = () => void request(`/cases/${caseId}/legal-analysis-report`);
  const working = Boolean(busy);
  const tone: Tone = !report ? "none" : reportPublished ? "ok" : "near";
  const passed = QUALITY_ITEMS.filter(([key]) => qualityChecks[key] === true).length;

  return (
    <StepBoard
      tone={tone}
      count={reportPublished ? versionLabel : undefined}
      unit={!report ? "尚未形成意见书" : reportPublished ? "意见书已发布" : reportReviewed ? "意见书待发布" : "意见书待复核"}
      listLabel="意见书目录"
      items={editing ? [] : stops.map((item) => ({ key: item.anchor, tone: "ok" as Tone, title: item.title.replace(/^[一二三四五六七八九十]+、/, "") }))}
      activeKey={activeAnchor}
      onSelect={(anchor) => document.getElementById(String(anchor))?.scrollIntoView({ behavior: "smooth", block: "start" })}
      contents
      top={qualityScore !== null ? <><Cells label="文书质检" done={passed} total={QUALITY_ITEMS.length} /><p className="step-say">格式质检 {qualityScore} 分</p></> : undefined}
      foot={<>
        {!report && <button className="btn step-go" type="button" disabled={working || !ready} onClick={form}><FileText />形成法律意见书</button>}
        {report && !reportReviewed && <button className="btn step-go" type="button" disabled={working || editing} onClick={() => void review("接受")}><Check />确认草稿</button>}
        {report && reportReviewed && !reportPublished && <button className="btn step-go" type="button" disabled={working} onClick={() => void request(`/cases/${caseId}/reports/${report.id}/publish`, "POST", {
          operation_id: operationId(`report-${caseId}-${report.id}`),
          reason: "人工复核后正式发布。",
        })}><Check />正式发布</button>}
        {report && <div className="row">
          <button className={`btn ${reportPublished ? "" : "glass"}`} type="button" disabled={wordBusy} onClick={() => void downloadWordReport()}><FileDown />{wordBusy ? "正在导出" : "下载正式 Word"}</button>
          {!reportReviewed && <button className="btn glass" type="button" disabled={working || editing} onClick={() => setEditing(true)}><Pencil />修改草稿</button>}
          {reportReviewed && <button className="btn glass" type="button" onClick={() => void copyReport()}><Copy />{copied ? "已复制" : "复制正文"}</button>}
        </div>}
      </>}
    >
      {exportNotice && <div role="status" className={`ban ${exportNotice.includes("失败") ? "bad" : "ok"}`}>{exportNotice}</div>}
      {!report ? <Nil title={ready ? "分析意见已发布，可以形成法律意见书" : "先完成分析意见复核并发布，再形成法律意见书"}>
        {!ready && onBackToAnalysis && <button type="button" className="button-primary" onClick={onBackToAnalysis}>返回分析意见</button>}
      </Nil> : editing ? <div className="turn">
        <StageHead kicker={versionLabel} title="修改意见书草稿" />
        <label className="field opinion-edit"><span className="sr-only">意见书正文</span><textarea autoFocus value={draft} onChange={(event) => setDraft(event.target.value)} /></label>
        <StageFoot>
          <button className="button-primary" type="button" disabled={working || !draft.trim()} onClick={() => void review("修改")}><Save />保存修改并确认</button>
          <button className="btn quiet" type="button" onClick={() => { setEditing(false); setDraft(report.reviewed_content || report.content); }}>取消修改</button>
        </StageFoot>
      </div> : <div className="turn">
        <div className="opinion-tools acts">
          <StatusBadge status={report.review_status} />
          <span className={`chip ${reportPublished ? "ok" : "near"}`}>{reportPublished ? `正式版本 ${versionLabel}` : "尚未发布"}</span>
          <span className="flex-1" />
          {!reportReviewed && <button className="icon-button" type="button" onClick={() => void copyReport()} title={copied ? "已复制" : "复制正文"} aria-label="复制正文">{copied ? <Check /> : <Copy />}</button>}
          <button className="icon-button" type="button" onClick={downloadReport} title="下载纯文本" aria-label="下载纯文本"><Download /></button>
          <button className="icon-button" type="button" onClick={() => window.print()} title="打印法律意见书" aria-label="打印法律意见书"><Printer /></button>
          <button className="btn sm" type="button" disabled={working || !ready} onClick={form}><RefreshCw />重新形成意见书</button>
        </div>
        <div className="stage-cols">
          <article className="opinion">
            <header>
              <h3>法律意见书</h3>
              <p>关于{workspace.case.title}</p>
              <ul><li>申请人：{workspace.case.claimant || "未填写"}</li><li>被申请人：{workspace.case.employer || "未填写"}</li><li>类型：{workspace.case.case_type || "未填写"}</li><li>文书版本：{versionLabel}</li></ul>
            </header>
            {opening && <section>{renderSectionLines(opening.content)}</section>}
            {keyFacts.length > 0 && <section id="report-facts"><h3>事实认定</h3><ol>{keyFacts.map((fact) => <li key={fact.id}>{fact.human_fact || fact.ai_fact}</li>)}</ol></section>}
            {chapters.length > 0
              ? chapters.map((section) => <section key={section.anchor} id={section.anchor}><h3>{section.title}</h3>{renderSectionLines(section.content)}</section>)
              : <p className="stage-text">{report.reviewed_content || report.content}</p>}
            <footer>文书版本 {versionLabel} · 形成后须由承办律师复核签发</footer>
          </article>
          <aside className="note opinion-side">
            {qualityScore !== null && <div><h3>发布前质检</h3>
              <ul>{QUALITY_ITEMS.map(([key, label]) => <li key={key}><Pip tone={qualityChecks[key] === true ? "ok" : "miss"} label={qualityChecks[key] === true ? "通过" : "未通过"} />{label}</li>)}</ul>
              {qualityIssues.length > 0 && <p>待处理：{qualityIssues.join("；")}</p>}
            </div>}
            <Facts items={[["覆盖", `${activeIssues.length} 个争点，${reportCitations.length} 条引用`], ["生成时间", new Date(report.created_at).toLocaleString("zh-CN")], ["输入版本", `事实 V${report.fact_version}，争点 V${report.issue_version}，分析 V${report.analysis_version}`], ["生成方式", genMode]]} />
          </aside>
        </div>
        <details className="fold"><summary><UserCheck size={16} />律师审核记录</summary><ModificationComparison traces={workspace.traces.filter((t) => t.ai_output_id === report.id || t.object_type === "report" || t.object_type === "legal_analysis").slice(0, 10)} /></details>
        <ReportVersionHistory outputs={reports} current={report} />
      </div>}
    </StepBoard>
  );
}
