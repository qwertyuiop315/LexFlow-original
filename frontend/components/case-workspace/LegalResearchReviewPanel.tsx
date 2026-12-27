"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Check, ChevronRight, CircleAlert, ExternalLink, Plus, RefreshCw, X } from "lucide-react";
import {
  idempotentMutation,
  isNetworkError,
  operationId,
  type CaseWorkspace,
  type IssueLegalCitation,
  type LegalResearchRun,
} from "@/lib/api";
import { legalSourceProviderLabel, parseLegalResearchError, researchFailureMessage } from "@/lib/legal-research";
import type { Tone } from "@/lib/tone";
import { Nil, Pip } from "@/components/ui/Display";
import { PanelNotes, useTransientNotice } from "./shared";
import { Cells, Facts, StageFoot, StageHead, StepBoard } from "./StepBoard";
import "./research-review.css";

const validationLabel: Record<string, string> = {
  VALID: "效力校验通过",
  VALID_WITH_WARNING: "有效但需核验",
  UNKNOWN: "效力待核验",
  INVALID: "不可采用",
};

const relevanceLabel: Record<string, string> = {
  direct: "直接支撑",
  indirect: "间接支撑",
  background: "背景规则",
  not_relevant: "不建议采用",
  unassessed: "尚未评估相关性",
};

function initialSelections(run: LegalResearchRun) {
  const selected = new Set<number>();
  for (const query of run.queries.filter((item) => item.status !== "stale")) {
    const adopted = query.citations.filter((item) => item.selection_status === "adopted");
    if (adopted.length) {
      for (const citation of adopted) selected.add(citation.id);
      continue;
    }
    const ranked = [...query.citations].sort((left, right) => (left.ai_rank || 10_000) - (right.ai_rank || 10_000));
    const direct = ranked.filter((item) => item.source.validation_status === "VALID" && ["direct", "indirect"].includes(item.ai_relevance || ""));
    const fallback = ranked.find((item) => item.source.validation_status === "VALID" && item.ai_relevance !== "not_relevant");
    for (const citation of direct.slice(0, 2)) selected.add(citation.id);
    if (!direct.length && fallback) selected.add(fallback.id);
  }
  return selected;
}

function citationKey(item: IssueLegalCitation) {
  return `${item.id}:${item.ai_recommendation_version || 0}`;
}

export function LegalResearchReviewPanel({
  caseId,
  workspace,
  onWorkspaceReload,
  onReturnToIssues,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  onWorkspaceReload: (options?: { silent?: boolean }) => Promise<boolean>;
  onReturnToIssues: () => void;
  onAdvance: () => void;
}) {
  const research = workspace.legal_research;
  const run = research?.active_run || research?.current_published_run || null;
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useTransientNotice(12000);
  const [verifying, setVerifying] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [warningAcknowledged, setWarningAcknowledged] = useState<Set<number>>(new Set());
  const [reason, setReason] = useState("律师已集中审阅推荐法律依据、相关性说明和效力提示，同意发布当前研究版本。");
  const initializedDraft = useRef("");
  const seenCitations = useRef(new Set<string>());
  const autoPrepared = useRef(false);
  const [activeIssueId, setActiveIssueId] = useState<number | null>(null);

  const currentQueries = useMemo(() => run?.queries.filter((item) => item.status !== "stale") || [], [run]);
  const failedCount = currentQueries.filter((query) => query.status === "failed").length;
  const failure = run && failedCount ? researchFailureMessage(run) : "";
  const issueById = useMemo(() => new Map(workspace.issues.map((issue) => [issue.id, issue])), [workspace.issues]);
  const published = Boolean(research?.current_published_run?.status === "published" && research.current_published_run.id === run?.id);
  // 没检索成功的由人决定重试，不在每次进来时自动重跑
  const needsPreparation = Boolean(
    workspace.facts_adopted
      && workspace.issues_adopted
      && !published
      && (!run || currentQueries.some((query) => query.status !== "failed" && (query.status !== "executed" || !["completed", "deterministic"].includes(query.ranking_status)))),
  );
  const draftSignature = run ? `${run.id}:${run.queries.flatMap((query) => query.citations).map(citationKey).join(",")}` : "";
  const hasResearchDraft = Boolean(run);

  useEffect(() => {
    if (!run || initializedDraft.current === draftSignature) return;
    initializedDraft.current = draftSignature;
    const all = run.queries.flatMap((query) => query.citations);
    // 重试只会多出新依据：新的给出预选，律师对原有依据的取舍和核验不动
    const seen = new Set(all.filter((item) => seenCitations.current.has(citationKey(item))).map((item) => item.id));
    seenCitations.current = new Set(all.map(citationKey));
    const suggested = initialSelections(run);
    setSelected((current) => new Set(all.map((item) => item.id).filter((id) => (seen.has(id) ? current : suggested).has(id))));
    setWarningAcknowledged((current) => new Set(all.filter((item) => seen.has(item.id) ? current.has(item.id) : item.warning_acknowledged_at).map((item) => item.id)));
  }, [draftSignature, run]);

  async function prepare(force = false) {
    const id = operationId(`legal-research-draft-${caseId}`);
    setBusy("prepare"); setVerifying(false); setProblem(""); setNotice("");
    try {
      const prepared = await idempotentMutation<LegalResearchRun>(`/cases/${caseId}/legal-research/prepare-draft`, id, {
        reason: "自动生成检索条件、检索候选来源并形成推荐草稿。", force,
      });
      setNotice(`法律依据推荐 R${prepared.generation_version} 已形成，正在同步审查结果。`);
      void onWorkspaceReload({ silent: true });
    } catch (error) {
      if (isNetworkError(error)) {
        setVerifying(true);
        setNotice("连接中断，正在核对后端是否已创建研究任务。");
      } else {
        setVerifying(false);
        setProblem(parseLegalResearchError(error).message);
        void onWorkspaceReload({ silent: true });
      }
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    if (!verifying || run) {
      if (run) setVerifying(false);
      return;
    }
    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      void onWorkspaceReload({ silent: true }).then(() => {
        if (attempts < 4) return;
        window.clearInterval(timer);
        setVerifying(false);
        setNotice("");
        setProblem("后端未创建法律研究任务。请点击“开始准备法律依据”重试；如仍失败，请管理员查看后端日志。");
      });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [onWorkspaceReload, run, verifying]);

  useEffect(() => {
    if (!needsPreparation || autoPrepared.current) return;
    autoPrepared.current = true;
    void prepare(false);
  }, [needsPreparation]);

  const citations = currentQueries.flatMap((query) => query.citations);
  const selectedCitations = citations.filter((item) => selected.has(item.id));
  const selectedUniqueSourceCount = new Set(selectedCitations.map((item) => item.source_record_id)).size;
  const warningSelections = selectedCitations.filter((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status));
  const missingCoverage = currentQueries.filter((query) => {
    const slot = run?.support_plans.flatMap((plan) => plan.slots).find((item) => item.id === query.support_slot_id);
    return Boolean(slot?.required && !slot.waived && !query.citations.some((item) => selected.has(item.id)));
  });
  const canPublish = Boolean(
    run
      && currentQueries.length
      && currentQueries.every((query) => ["executed", "failed"].includes(query.status))
      && selectedCitations.length
      && warningSelections.every((item) => warningAcknowledged.has(item.id)),
  );

  function toggleCitationGroup(group: IssueLegalCitation[]) {
    const remove = group.some((item) => selected.has(item.id));
    setSelected((current) => {
      const next = new Set(current);
      for (const citation of group) {
        if (citation.source.validation_status === "INVALID") continue;
        if (remove) next.delete(citation.id); else next.add(citation.id);
      }
      return next;
    });
  }

  function acknowledgeWarningGroup(group: IssueLegalCitation[], checked: boolean) {
    setWarningAcknowledged((current) => {
      const next = new Set(current);
      for (const citation of group) {
        if (!["VALID_WITH_WARNING", "UNKNOWN"].includes(citation.source.validation_status)) continue;
        if (checked) next.add(citation.id); else next.delete(citation.id);
      }
      return next;
    });
  }

  async function confirmAndPublish() {
    if (!run || !canPublish) return;
    const id = operationId(`legal-research-confirm-${caseId}`);
    setBusy("publish"); setProblem(""); setNotice("");
    try {
      await idempotentMutation(`/cases/${caseId}/legal-research/confirm-draft`, id, {
        run_id: run.id,
        reason,
        adopted_citation_ids: Array.from(selected),
        acknowledge_warning_citation_ids: Array.from(warningAcknowledged).filter((item) => selected.has(item)),
      });
      setNotice("法律依据已确认，正在同步正式版本。");
      void onWorkspaceReload({ silent: true });
      onAdvance();
    } catch (error) {
      void onWorkspaceReload({ silent: true });
      if (isNetworkError(error)) {
        setProblem("");
        setNotice("发布结果正在核对；可先查看下一步，正式状态以同步结果为准。");
        onAdvance();
      } else {
        setProblem(parseLegalResearchError(error).message);
      }
    } finally {
      setBusy("");
    }
  }

  // 一个争点对应若干法律问题；同一部法律可能同时支撑几个问题，合并成一条
  const boards = Array.from(new Set(currentQueries.map((query) => query.issue_id).filter((item): item is number => item !== null))).map((issueId) => {
    const queries = currentQueries.filter((query) => query.issue_id === issueId);
    const groups = Array.from(queries.flatMap((query) => query.citations).reduce((result, citation) => {
      result.set(citation.source_record_id, [...(result.get(citation.source_record_id) || []), citation]);
      return result;
    }, new Map<number, IssueLegalCitation[]>()).values()).sort((left, right) => (left[0].ai_rank || 10_000) - (right[0].ai_rank || 10_000));
    const covered = queries.filter((query) => query.citations.some((item) => selected.has(item.id))).length;
    return {
      issueId, queries, covered,
      title: issueById.get(issueId)?.title || queries[0]?.issue_title_snapshot || "未命名争点",
      chosen: groups.filter((group) => group.some((item) => selected.has(item.id))),
      others: groups.filter((group) => !group.some((item) => selected.has(item.id))),
    };
  });
  const board = boards.find((item) => item.issueId === activeIssueId) || boards[0];
  const at = boards.indexOf(board);
  const covered = currentQueries.length - missingCoverage.length;
  const preparing = busy === "prepare" || verifying;
  const unacknowledged = warningSelections.filter((item) => !warningAcknowledged.has(item.id)).length;
  const issuesUnpublished = Boolean(workspace.workflow_state?.issues_confirmed && !workspace.issues_adopted);
  const tone: Tone = problem && !run ? "miss" : published ? "ok" : run ? "near" : "none";

  return (
    <StepBoard
      tone={tone}
      count={run ? selectedUniqueSourceCount : undefined}
      unit={published ? "条法律依据已发布" : run ? "条法律依据待确认" : preparing ? "正在准备法律依据" : "尚无法律依据"}
      listLabel="按争点查看法律依据"
      items={boards.map((item) => ({ key: item.issueId, tone: item.covered === item.queries.length ? "ok" : "near", kicker: `${item.queries.length} 个法律问题`, title: item.title, value: `${item.covered}/${item.queries.length}` }))}
      activeKey={board?.issueId}
      onSelect={(key) => setActiveIssueId(Number(key))}
      top={run ? <><Cells label="法律问题已有依据" done={covered} total={currentQueries.length} />
        <p className="step-say">{covered}/{currentQueries.length} 个法律问题有依据{warningSelections.length > 0 ? `，${warningSelections.length} 条需核验效力或版本` : ""}</p></> : undefined}
      foot={<>
        {published
          ? <button type="button" className="btn step-go" onClick={onAdvance}>进入类案参考<ArrowRight /></button>
          : run && <button className="btn step-go" type="button" disabled={Boolean(busy) || !canPublish} onClick={() => void confirmAndPublish()}><Check />确认并发布法律依据<ChevronRight /></button>}
        <button className={run ? "btn glass" : "btn"} type="button" disabled={Boolean(busy) || verifying || !workspace.issues_adopted} onClick={() => void prepare(hasResearchDraft)}>
          <RefreshCw className={preparing ? "animate-spin" : ""} />{busy === "prepare" ? "正在准备法律依据" : verifying ? "正在核对研究任务" : hasResearchDraft ? "重新准备推荐" : "开始准备法律依据"}
        </button>
      </>}
    >
      <PanelNotes problem={problem === failure ? "" : problem} notice={notice} />
      {!published && failure && <div role="alert" className="ban bad"><CircleAlert /><span className="flex-1">{failedCount} 个法律问题没有检索成功：{failure}</span><button className="btn sm" type="button" disabled={Boolean(busy)} onClick={() => void prepare(false)}>重试</button></div>}
      {!run ? <Nil title={preparing ? "正在检索并挑选法律依据" : issuesUnpublished ? "争点还没有发布为正式版本" : workspace.issues_adopted ? "尚未准备法律依据" : "先确认争点，再准备法律依据"}>
        {!preparing && issuesUnpublished && <button type="button" className="button-primary" onClick={onReturnToIssues}>返回争点并发布</button>}
      </Nil> : !board ? <Nil title="当前研究版本没有法律问题" /> : <div className="turn" key={board.issueId}>
        <StageHead kicker={<>核心争点<span>{board.queries.length} 个法律问题</span></>} title={board.title} side={<span className={`chip ${board.covered === board.queries.length ? "ok" : "near"}`}>法律支撑 {board.covered}/{board.queries.length}</span>} />
        {board.chosen.length ? <ul className="sources">{board.chosen.map((group) => <LawCard key={group[0].source_record_id} citation={group[0]} supportCount={group.length} selected
          warningAcknowledged={group.filter((item) => ["VALID_WITH_WARNING", "UNKNOWN"].includes(item.source.validation_status)).every((item) => warningAcknowledged.has(item.id))}
          onToggle={() => toggleCitationGroup(group)} onWarning={(checked) => acknowledgeWarningGroup(group, checked)} />)}</ul> : <p className="sources-none">这个争点还没有选入依据。</p>}
        {board.others.length > 0 && <details className="fold"><summary>其他候选 {board.others.length} 条</summary>
          <ul className="sources">{board.others.map((group) => <LawCard key={group[0].source_record_id} citation={group[0]} supportCount={group.length} selected={false} warningAcknowledged={false} onToggle={() => toggleCitationGroup(group)} onWarning={(checked) => acknowledgeWarningGroup(group, checked)} />)}</ul>
        </details>}
        <details className="fold"><summary>检索记录</summary><ul className="stage-lines">{board.queries.map((query) => <li key={query.id}><Pip tone={query.status === "executed" ? "ok" : query.status === "failed" ? "miss" : "near"} /><div>
          <strong>{query.support_slot_title || query.issue_title}{query.status === "failed" && "（没有检索成功）"}</strong>
          <p>检索词：{query.confirmed_terms.join("、") || "未记录"}</p>
          <small className="text-ink-3">Prompt {query.ranking_prompt_version || "deterministic"} · Query {query.id} · R{query.revision}</small>
        </div></li>)}</ul></details>
        {!published && <details className="fold"><summary>修改确认说明</summary><label className="field"><span className="sr-only">确认说明</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} /></label></details>}
        {!published && unacknowledged > 0 && <div className="ban">还有 {unacknowledged} 条依据带效力提示，勾选核验后才能发布。</div>}
        <StageFoot index={at} total={boards.length} onTurn={(index) => setActiveIssueId(boards[index].issueId)} />
      </div>}
    </StepBoard>
  );
}

function LawCard({ citation, supportCount, selected, warningAcknowledged, onToggle, onWarning }: { citation: IssueLegalCitation; supportCount: number; selected: boolean; warningAcknowledged: boolean; onToggle: () => void; onWarning: (checked: boolean) => void }) {
  const { source } = citation;
  const invalid = source.validation_status === "INVALID";
  const warning = ["VALID_WITH_WARNING", "UNKNOWN"].includes(source.validation_status);
  return <li className="source" data-selected={selected}>
    <span className={`mark s-${invalid ? "miss" : warning ? "near" : "ok"}`} title={validationLabel[source.validation_status] || source.validation_status}><i>{citation.ai_rank || "–"}</i></span>
    <div className="source-main">
      <h4>{source.title} {source.article_number || ""}</h4>
      <p className="source-tags"><span className="chip">{relevanceLabel[citation.ai_relevance || ""] || "相关来源"}</span><span className={`chip ${invalid ? "miss" : warning ? "near" : "ok"}`}>{validationLabel[source.validation_status] || source.validation_status}</span>{supportCount > 1 && <span className="chip">覆盖 {supportCount} 个法律问题</span>}</p>
      <p>{citation.ai_reasoning || source.provider_summary || "尚无相关性说明。"}</p>
      {citation.ai_limitations && <p className="text-near-2">适用提示：{citation.ai_limitations}</p>}
      {warning && selected && <label className="source-ack"><input type="checkbox" checked={warningAcknowledged} onChange={(event) => onWarning(event.target.checked)} /><span>我已核验该来源的效力、版本和案件时点，并确认保留警告。</span></label>}
      <details className="fold"><summary>条文正文与来源</summary><div className="stage-sec">
        <Facts columns={3} items={[["版本", source.version_label || "未提供"], ["施行日期", source.effective_date || "未提供"], ["最后核验", source.validated_at ? new Date(source.validated_at).toLocaleDateString("zh-CN") : "待核验"], ["数据库", legalSourceProviderLabel(source.provider)]]} />
        <p className="quote">{source.article_text || "数据库未返回可核验正文"}</p>
        {source.source_url && !source.source_url.includes("example.invalid") && <a className="lk" href={source.source_url} target="_blank" rel="noreferrer">打开数据库来源 <ExternalLink className="inline" size={13} /></a>}
      </div></details>
    </div>
    <button className={`btn sm ${selected ? "" : "main"}`} type="button" disabled={invalid} onClick={onToggle}>{selected ? <><X />移除</> : <><Plus />选入</>}</button>
  </li>;
}
