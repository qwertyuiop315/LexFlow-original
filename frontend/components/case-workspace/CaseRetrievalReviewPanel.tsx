"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Check, ExternalLink, Plus, RefreshCw, X } from "lucide-react";
import {
  apiErrorMessage,
  idempotentMutation,
  isNetworkError,
  operationId,
  type CaseCitationDecision,
  type CaseRetrievalRun,
  type CaseWorkspace,
} from "@/lib/api";
import { CaseComparisonPanel } from "./CaseComparisonPanel";
import type { Tone } from "@/lib/tone";
import { Nil } from "@/components/ui/Display";
import { PanelNotes, useTransientNotice } from "./shared";
import { Cells, StageFoot, StageHead, StepBoard } from "./StepBoard";
import "./research-review.css";

type LegalTreatment = CaseCitationDecision["legal_treatment"];

const treatmentTone: Record<LegalTreatment, Tone> = { supporting: "ok", adverse: "miss", distinguished: "near", neutral: "none", mixed: "near", unknown: "none" };

const treatmentLabels: Record<LegalTreatment, string> = {
  supporting: "支持本案观点",
  adverse: "不利因素",
  distinguished: "需区别适用",
  neutral: "中性参考",
  mixed: "利弊并存",
  unknown: "待律师判断",
};

function listValue(value: unknown) {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && Boolean(item.trim())) : [];
}

function defaultTreatment(citation: CaseCitationDecision): LegalTreatment {
  const value = citation.ranking_features.support_value;
  return typeof value === "string" && value in treatmentLabels ? value as LegalTreatment : "unknown";
}

function initialSelections(run: CaseRetrievalRun) {
  const selected = new Set<number>();
  for (const query of run.queries.filter((item) => item.status !== "stale")) {
    const adopted = query.citations.filter((item) => item.selection_status === "adopted");
    if (adopted.length) {
      for (const citation of adopted) selected.add(citation.id);
      continue;
    }
    const ranked = [...query.citations].sort((left, right) => (left.provider_rank || 10_000) - (right.provider_rank || 10_000));
    const candidate = ranked.find((item) => item.source.validation_status !== "INVALID");
    if (candidate) selected.add(candidate.id);
  }
  return selected;
}

export function CaseRetrievalReviewPanel({
  caseId,
  workspace,
  autoPrepareAllowed,
  onWorkspaceReload,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  autoPrepareAllowed: boolean;
  onWorkspaceReload: (options?: { silent?: boolean }) => Promise<boolean>;
  onAdvance: () => void;
}) {
  const retrieval = workspace.case_retrieval;
  const run = retrieval?.active_run || retrieval?.current_published_run || null;
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useTransientNotice();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [treatments, setTreatments] = useState<Record<number, LegalTreatment>>({});
  const [justPublished, setJustPublished] = useState(false);
  const [reason, setReason] = useState("律师已集中审阅类案比较因素、来源状态和适用限制，同意发布当前类案研究版本。");
  const initializedDraft = useRef("");
  const autoPrepared = useRef(false);
  const [activeQueryId, setActiveQueryId] = useState<number | null>(null);
  const currentQueries = useMemo(() => run?.queries.filter((item) => item.status !== "stale") || [], [run]);
  const issueById = useMemo(() => new Map(workspace.issues.map((issue) => [issue.id, issue])), [workspace.issues]);
  const published = Boolean(retrieval?.current_published_run?.status === "published" && retrieval.current_published_run.id === run?.id);
  const legalResearchReady = Boolean(workspace.legal_research?.current_published_run);
  const needsPreparation = Boolean(autoPrepareAllowed && legalResearchReady && !published && (!run || currentQueries.some((query) => query.status !== "executed" || (query.citations.length && query.citations.some((item) => !item.ranking_model_version)))));
  const draftSignature = run ? `${run.id}:${run.queries.flatMap((query) => query.citations).map((item) => `${item.id}:${item.ranking_digest || ""}`).join(",")}` : "";

  useEffect(() => {
    if (published) setJustPublished(true);
  }, [published]);

  useEffect(() => {
    if (!run || initializedDraft.current === draftSignature) return;
    initializedDraft.current = draftSignature;
    setSelected(initialSelections(run));
    setTreatments(Object.fromEntries(run.queries.flatMap((query) => query.citations).map((item) => [item.id, item.legal_treatment !== "unknown" ? item.legal_treatment : defaultTreatment(item)])));
  }, [draftSignature, run]);

  async function prepare(force = false) {
    const id = operationId(`case-retrieval-draft-${caseId}`);
    setBusy("prepare"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/case-retrieval/prepare-draft`, id, {
        reason: "自动生成类案检索条件、查询候选案例并形成参考草稿。", max_results: 10, force,
      });
      setNotice("类案推荐草稿已提交，正在同步结果。");
      void onWorkspaceReload({ silent: true });
    } catch (error) {
      void onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("推荐任务已提交，正在后台核对结果。");
      } else {
        setProblem(apiErrorMessage(error, "类案推荐草稿未能完成，请重试。"));
      }
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    if (!needsPreparation || autoPrepared.current) return;
    autoPrepared.current = true;
    void prepare(false);
  }, [needsPreparation]);

  const citations = currentQueries.flatMap((query) => query.citations);
  const selectedCitations = citations.filter((item) => selected.has(item.id));
  const unresolvedQueries = currentQueries.filter((query) => query.result_status !== "no_results" && !query.citations.some((item) => selected.has(item.id)));
  const canPublish = Boolean(run && currentQueries.length && currentQueries.every((query) => query.status === "executed") && selectedCitations.length);

  function toggle(citation: CaseCitationDecision) {
    if (citation.source.validation_status === "INVALID") return;
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(citation.id)) next.delete(citation.id); else next.add(citation.id);
      return next;
    });
  }

  async function confirmAndPublish() {
    if (!run || !canPublish) return;
    const id = operationId(`case-retrieval-confirm-${caseId}`);
    setBusy("publish"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/case-retrieval/confirm-draft`, id, {
        run_id: run.id,
        reason,
        adopted_citation_ids: Array.from(selected),
        legal_treatments: Object.fromEntries(Array.from(selected).map((item) => [item, treatments[item] || "unknown"])),
      });
      setNotice("类案参考已确认，正在同步正式版本。");
      setJustPublished(true);
      await onWorkspaceReload({ silent: true });
    } catch (error) {
      await onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("发布结果正在核对；正式状态同步后可形成类案比较。");
      } else {
        setProblem(apiErrorMessage(error, "类案研究未能发布，请检查推荐选择。"));
      }
    } finally {
      setBusy("");
    }
  }

  const query = currentQueries.find((item) => item.id === activeQueryId) || currentQueries[0];
  const at = currentQueries.indexOf(query);
  const ranked = query ? [...query.citations].sort((left, right) => (left.provider_rank || 10_000) - (right.provider_rank || 10_000)) : [];
  const chosen = ranked.filter((item) => selected.has(item.id));
  const others = ranked.filter((item) => !selected.has(item.id));
  const settled = (item: CaseRetrievalRun["queries"][number]) => item.result_status === "no_results" || item.citations.some((citation) => selected.has(citation.id));
  const preparing = busy === "prepare";
  const done = published || justPublished;
  const card = (citation: CaseCitationDecision) => <CaseCard key={citation.id} citation={citation} selected={selected.has(citation.id)} treatment={treatments[citation.id] || "unknown"}
    onTreatment={(value) => setTreatments((current) => ({ ...current, [citation.id]: value }))} onToggle={() => toggle(citation)} />;

  return <>
    <StepBoard
      tone={problem && !run ? "miss" : done ? "ok" : run ? "near" : "none"}
      count={run ? selectedCitations.length : undefined}
      unit={done ? "个类案已发布" : run ? "个类案待确认" : preparing ? "正在准备类案" : "尚无类案参考"}
      listLabel="按争点查看类案"
      items={currentQueries.map((item) => ({ key: item.id, tone: settled(item) ? "ok" : "near", title: issueById.get(item.issue_id)?.title || "当前争点", value: item.result_status === "no_results" ? "未检出" : `${item.citations.filter((citation) => selected.has(citation.id)).length}/${item.citations.length}` }))}
      activeKey={query?.id}
      onSelect={(key) => setActiveQueryId(Number(key))}
      top={run ? <><Cells label="争点已有类案" done={currentQueries.length - unresolvedQueries.length} total={currentQueries.length} />
        <p className="step-say">已检索 {currentQueries.filter((item) => item.status === "executed").length}/{currentQueries.length} 个争点{unresolvedQueries.length ? `，${unresolvedQueries.length} 个还没选类案` : ""}</p></> : undefined}
      foot={<>
        {run && !done && <button className="btn step-go" type="button" disabled={Boolean(busy) || !canPublish} onClick={() => void confirmAndPublish()}><Check />确认并发布类案参考</button>}
        {done && <button className="btn step-go" type="button" onClick={() => document.getElementById("case-comparison")?.scrollIntoView({ behavior: "smooth", block: "start" })}>去看类案对照<ArrowRight /></button>}
        <button className={run ? "btn glass" : "btn"} type="button" disabled={Boolean(busy) || !legalResearchReady} onClick={() => void prepare(true)}><RefreshCw className={preparing ? "animate-spin" : ""} />{preparing ? "正在准备类案" : run ? "重新准备推荐" : "开始准备类案"}</button>
      </>}
    >
      <PanelNotes problem={problem} notice={notice} />
      {!run ? <Nil title={preparing ? "正在检索并比对类案" : legalResearchReady ? "尚未准备类案参考" : "先发布法律依据，再自动准备类案"} /> : !query ? <Nil title="当前研究版本没有检索" /> : <div className="turn" key={query.id}>
        <StageHead kicker={<>候选类案<span>{query.result_count} 个结果</span></>} title={issueById.get(query.issue_id)?.title || "当前争点"} side={<span className={`chip ${settled(query) ? "ok" : "near"}`}>{query.result_status === "no_results" ? "未检出候选" : `建议采用 ${chosen.length} 个`}</span>} />
        {chosen.length ? <ul className="sources">{chosen.map(card)}</ul> : <p className="sources-none">{query.result_status === "no_results" ? "这个争点没有检出候选案例。" : "这个争点还没有选入类案。"}</p>}
        {others.length > 0 && <details className="fold"><summary>其他候选 {others.length} 个</summary><ul className="sources">{others.map(card)}</ul></details>}
        <details className="fold"><summary>检索记录</summary><p>检索词：{query.confirmed_terms.join("、") || "未记录"}</p><p className="text-ink-3">Query {query.id} · R{query.revision} · {query.result_count} 个结果</p></details>
        {!done && <details className="fold"><summary>修改确认说明</summary><label className="field"><span className="sr-only">确认说明</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} /></label></details>}
        {citations.some((item) => item.source.provider.includes("FAKE")) && <p className="source-origin">候选来自内置类案资料库，正式引用前应回查裁判文书原文。</p>}
        {citations.some((item) => item.source.provider === "PKULAW_CASE_MCP") && <p className="source-origin">候选来自北大法宝类案 MCP，系统只在候选范围内排序，仍需律师核验原文并决定是否采用。</p>}
        <StageFoot index={at} total={currentQueries.length} onTurn={(index) => setActiveQueryId(currentQueries[index].id)} />
      </div>}
    </StepBoard>
    {done && <CaseComparisonPanel caseId={caseId} workspace={workspace} retrievalReady onWorkspaceReload={() => onWorkspaceReload()} onAdvance={onAdvance} />}
  </>;
}

function CaseCard({ citation, selected, treatment, onTreatment, onToggle }: { citation: CaseCitationDecision; selected: boolean; treatment: LegalTreatment; onTreatment: (value: LegalTreatment) => void; onToggle: () => void }) {
  const { source, ranking_features: features } = citation;
  const invalid = source.validation_status === "INVALID";
  const factors: Array<[string, string[]]> = [
    ["相似事实", listValue(features.similar_facts)],
    ["关键差异", listValue(features.differences)],
    ["裁判关键因素", listValue(features.deciding_reason ? [features.deciding_reason] : [])],
    ["风险与限制", listValue(features.risks)],
  ];
  return <li className="source" data-selected={selected}>
    <span className={`mark s-${invalid ? "miss" : treatmentTone[treatment]}`}><i>{citation.provider_rank || "–"}</i></span>
    <div className="source-main">
      <h4>{source.case_name || "未命名案例"}</h4>
      <p className="text-ink-3">{source.case_number || "案号未提供"} · {source.court_name || "法院未提供"} · {source.judgment_date || "裁判日期未提供"}</p>
      <dl className="factors">{factors.map(([title, values]) => <div key={title}><dt>{title}</dt>{values.length ? values.map((value) => <dd key={value}>{value}</dd>) : <dd className="text-ink-3">来源未提供可核验信息</dd>}</div>)}</dl>
      {selected && <label className="source-use">本案处理方式<select className="pick" value={treatment} onChange={(event) => onTreatment(event.target.value as LegalTreatment)}>{Object.entries(treatmentLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>}
      <details className="fold"><summary>案例摘要与来源</summary><div className="stage-sec"><p className="quote">{source.provider_summary || source.source_excerpt || "数据源未返回摘要。"}</p>
        {source.source_url && !source.source_url.includes("example.invalid") && <a className="lk" href={source.source_url} target="_blank" rel="noreferrer">打开案例来源 <ExternalLink className="inline" size={13} /></a>}</div></details>
    </div>
    <button className={`btn sm ${selected ? "" : "main"}`} type="button" disabled={invalid} onClick={onToggle}>{selected ? <><X />移除</> : <><Plus />选入</>}</button>
  </li>;
}
