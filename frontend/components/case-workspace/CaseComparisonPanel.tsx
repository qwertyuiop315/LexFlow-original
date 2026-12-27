"use client";

import { useEffect, useState } from "react";
import { ArrowRight, RefreshCw, Sparkles } from "lucide-react";
import { api, apiErrorMessage, operationId, recoverNetworkMutation, type CaseComparisonItem, type CaseComparisonWorkspace, type CaseWorkspace } from "@/lib/api";
import { Nil } from "@/components/ui/Display";
import { PanelNotes } from "./shared";
import { Facts } from "./StepBoard";

const legalValueLabels: Record<string, string> = { supporting: "支持本案", adverse: "对本案不利", distinguished: "可区分", neutral: "中性参考", mixed: "部分支持", unknown: "待律师判断" };

function values(value: unknown) {
  if (Array.isArray(value)) return value.length ? value.map(String).join("；") : "暂无记录";
  if (typeof value === "string") return value || "暂无记录";
  return value ? JSON.stringify(value) : "暂无记录";
}

function matrixRows(item: CaseComparisonItem) {
  return [
    ["相似事实", item.similarity.similar_facts || item.similarity.similarFacts],
    ["相似争点", item.similarity.similar_issues || item.similarity.similarIssues],
    ["相似法律关系", item.similarity.similar_legal_relationships || item.similarity.similarLegalRelationships],
    ["关键事实差异", item.difference.key_fact_differences || item.difference.keyFactDifferences || item.similarity.key_fact_differences],
    ["程序差异", item.difference.procedural_differences || item.difference.proceduralDifferences],
    ["法律适用差异", item.difference.legal_application_differences || item.difference.legalApplicationDifferences],
  ] as Array<[string, unknown]>;
}

export function CaseComparisonPanel({
  caseId,
  workspace,
  retrievalReady = false,
  onWorkspaceReload,
  onAdvance,
}: {
  caseId: number;
  workspace: CaseWorkspace;
  retrievalReady?: boolean;
  onWorkspaceReload: () => Promise<boolean>;
  onAdvance?: () => void;
}) {
  const [comparison, setComparison] = useState<CaseComparisonWorkspace | null>(workspace.case_comparison || null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => setComparison(workspace.case_comparison || null), [workspace.case_comparison]);

  async function refresh() {
    const next = await api<CaseComparisonWorkspace>(`/cases/${caseId}/case-comparison`);
    setComparison(next);
  }

  async function generate() {
    const id = operationId(`case-comparison-${caseId}`);
    setBusy(true); setProblem(""); setNotice("");
    try {
      await api(`/cases/${caseId}/case-comparison/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": id },
        body: JSON.stringify({ operation_id: id, reason: "基于已发布类案研究生成可审查比较矩阵。" }),
      });
      await refresh();
      await onWorkspaceReload();
      setNotice("类案比较草稿已形成。");
    } catch (error) {
      if (await recoverNetworkMutation(error, onWorkspaceReload)) {
        setProblem("");
        setNotice("连接曾短暂中断，已重新读取类案比较状态；已完成的草稿会直接显示。");
      } else {
        setProblem(apiErrorMessage(error, "类案比较草稿未能形成，请重试。"));
      }
    }
    finally { setBusy(false); }
  }

  const output = comparison?.current_output;
  const items = (output?.content.items || []) as CaseComparisonItem[];
  const snapshot = output?.input_snapshot || {};
  const llmMeta = output?.content._llm && typeof output.content._llm === "object"
    ? output.content._llm as Record<string, unknown>
    : {};
  const curatedComparison = ["FAKE_CASE_AI", "VERIFIED_CASE_RULES"].includes(String(llmMeta.provider));

  const stale = Boolean(output && (comparison?.stale || output.stale));

  return <section id="case-comparison" className="compare">
    <header>
      <h2>类案比较</h2>
      {output && <span className="chip ok">{curatedComparison ? (llmMeta.provider === "VERIFIED_CASE_RULES" ? "官方案例规则对照" : "测试资料对照") : "模型分析"}</span>}
      {output && <span>{items.length} 个已采用案例</span>}
      <div className="acts">
        <button className="btn" type="button" disabled={busy || (!output && !retrievalReady && !workspace.case_retrieval?.current_published_run)} onClick={() => void generate()}>{busy ? <RefreshCw className="animate-spin" /> : <Sparkles />}{busy ? "正在比较" : output ? "重新形成比较" : "形成比较草稿"}</button>
        {onAdvance && <button type="button" className="button-primary" onClick={onAdvance}>进入分析意见<ArrowRight /></button>}
      </div>
    </header>
    <PanelNotes problem={problem} notice={notice} />
    {!output ? <Nil title="尚未形成类案比较，也可以直接进入分析意见" /> : <>
      {stale && <div className="ban"><RefreshCw /><span className="flex-1">当前比较已失效：{comparison?.stale_reason || output.stale_reason || "类案研究输入已经变化"}。请重新生成。</span></div>}
      <p className="compare-origin">{curatedComparison ? "比较结论按已核验的案例规则生成，仅供律师复核。" : "比较结论由模型在已采用、已验证的候选案例范围内生成，仅供律师复核。"}</p>
      {items.map((item) => <article key={`${item.citation_id}:${item.source_record_id}`} className="compare-case">
        <div className="stage-head"><div><h3>{item.case_name || "未提供案例名称"}</h3><p>{item.case_number || "案号未提供"} · {item.court || "法院未提供"} · {item.judgment_date || "日期未提供"}</p></div>{item.legal_value && <span className="chip">{legalValueLabels[item.legal_value] || item.legal_value}</span>}</div>
        <dl className="factors">{matrixRows(item).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{values(value)}</dd></div>)}</dl>
        <aside className="note"><h3>使用风险与适用限制</h3><p>{values(item.risk.usage_risks || item.risk.usageRisks)}</p><p>{values(item.risk.applicability_limits || item.risk.applicabilityLimits)}</p></aside>
      </article>)}
      <details className="fold"><summary>比较输入与技术审计信息</summary><Facts columns={3} items={[
        ["检索批次", String(snapshot.retrieval_run_id || "未记录")], ["检索版本", String(snapshot.retrieval_version || "未记录")], ["争点", values(snapshot.issue_ids)],
        ["引用", values(snapshot.citation_ids)], ["来源记录", values(snapshot.source_record_ids)], ["内容摘要", String(snapshot.content_hash || "未记录")],
      ]} /></details>
    </>}
  </section>;
}
