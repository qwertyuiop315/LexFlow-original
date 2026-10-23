"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, History, Save, X } from "lucide-react";
import { operationId, type AIOutput, type CaseFact, type CaseWorkspace, type WorkUnit } from "@/lib/api";
import { getWorkflowStepConfig, isRedactionPrerequisiteWorkUnit, isWorkUnitCurrentForMaterial } from "@/lib/workflow-config";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { EmptyState, PanelHeading, StatusBadge, WorkflowStageActions } from "./shared";
import { SourceTag, VersionChip, WorkspaceCard } from "./primitives";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

const factFailureMessages: Record<string, string> = {
  llm_not_configured: "事实整理服务尚未配置，请管理员检查服务端模型设置。",
  llm_authentication_failed: "事实整理服务认证失败，请管理员检查服务端 API Key 和账户权限。",
  llm_quota_exhausted: "模型账户余额或调用额度不足，请管理员检查账户状态。",
  llm_rate_limited: "模型服务当前请求较多，请稍后重新整理事实。",
  llm_timeout: "模型服务响应超时，请稍后重新整理事实。",
  llm_connection_failed: "暂时无法连接模型服务，请稍后重新整理事实。",
  llm_provider_unavailable: "模型服务暂时不可用，请稍后重新整理事实。",
  llm_request_rejected: "模型服务拒绝了当前请求，请管理员检查模型和接口配置。",
  llm_execution_failed: "模型服务调用失败，请管理员查看服务端执行日志。",
  schema_validation_failed: "模型返回内容未通过事实结构校验，请重新整理；如持续失败，请管理员检查执行日志。",
};

function factUnitFailure(unit?: WorkUnit) {
  if (!unit || unit.status !== "失败") return null;
  const failure = unit.output_json as {
    error?: { code?: string; message?: string };
    retryable?: boolean;
  };
  const code = failure.error?.code || "fact_extraction_failed";
  return {
    code,
    message: failure.error?.message || factFailureMessages[code] || "事实整理未能完成，请重新运行或联系管理员查看执行日志。",
    retryable: failure.retryable !== false,
  };
}

function FactCard({
  confirmed,
  fact,
  busy,
  onReview,
  onEdit,
}: {
  confirmed?: boolean;
  fact: CaseFact;
  busy: boolean;
  onReview: (fact: CaseFact, action: string, humanFact?: string, reason?: string) => void;
  onEdit: (fact: CaseFact) => void;
}) {
  return (
    <article className={`workspace-card ${confirmed ? "border-[var(--mint-border)]" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <EntityCode kind="fact" id={fact.id} />
          <span className="text-xs font-medium text-slate-500">{fact.category || "关键事实"}</span>
          {confirmed && <span className="inline-flex items-center gap-1 rounded-full bg-[var(--mint-subtle)] px-2 py-0.5 text-[10px] text-[var(--mint)]">已确认</span>}
        </div>
        <StatusBadge status={fact.status} />
      </div>

      <p className="mt-3 text-sm leading-7 text-slate-700">{fact.human_fact || fact.ai_fact}</p>

      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs leading-5 text-slate-500">
        <SourceTag>来源：{fact.source_document || "案件输入"}</SourceTag>
        <span>置信度：{fact.confidence || "未标注"}</span>
        <VersionChip label="事实" value={`V${fact.fact_version}`} />
      </div>

      {fact.status === "待确认" && (
        <div className="mt-4 flex flex-wrap gap-2">
          <button className="button-primary" disabled={busy} onClick={() => onReview(fact, "接受", fact.ai_fact, "人工核验材料后确认该项事实。")}>
            <Check size={15} />确认
          </button>
          <button className="button-secondary" disabled={busy} onClick={() => onEdit(fact)}>修改</button>
          <button className="button-secondary" disabled={busy} onClick={() => onReview(fact, "驳回", "", "现有材料不足以支持该事实。")}>驳回</button>
        </div>
      )}
    </article>
  );
}

function FactExtractionHistory({ outputs }: { outputs: AIOutput[] }) {
  const [open, setOpen] = useState(false);
  const [activeVersion, setActiveVersion] = useState<number | null>(null);
  if (outputs.length <= 1) return null;
  const active = outputs.find((item) => item.version === activeVersion) || outputs[0];
  return (
    <div className="rounded-md border border-line bg-white">
      <button type="button" className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left" onClick={() => setOpen((value) => !value)}>
        <span className="flex items-center gap-2 text-sm font-medium text-ink">
          <History size={15} className="text-slate-400" />
          事实整理历史
        </span>
        <span className="text-xs text-slate-500">{outputs.length} 次生成 · 最新 G{outputs[0].version}</span>
      </button>
      {open && (
        <div className="border-t border-line-subtle px-4 py-4">
          <div className="flex flex-wrap gap-2">
            {outputs.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveVersion(item.version)}
                className={`version-chip ${item.version === active.version ? "version-chip-court" : ""}`}
              >
                <span className="text-slate-400">生成 G</span>
                <span className="font-semibold">{item.version}</span>
                {item.review_status && <span className="ml-1 text-[10px] text-slate-400">{item.review_status}</span>}
              </button>
            ))}
          </div>
          <pre className="ai-surface mt-3 max-h-64 overflow-auto whitespace-pre-wrap text-sm leading-6 text-slate-700">{active.reviewed_content || active.content}</pre>
          <p className="mt-2 text-xs text-slate-500">生成于 {new Date(active.created_at).toLocaleString("zh-CN")} · 执行方式 {active.execution_mode === "llm" ? "大模型" : active.execution_mode === "fallback" ? "备用模式" : "未标注"}</p>
        </div>
      )}
    </div>
  );
}

export function FactReviewPanel({ caseId, workspace, busy, request, onAdvance }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance: () => void }) {
  const step = getWorkflowStepConfig("fact_review");
  const [editing, setEditing] = useState<CaseFact | null>(null);
  const [revision, setRevision] = useState("");
  const [reason, setReason] = useState("根据原始材料修订事实表述。");
  const factUnit = workspace.work_units.find((unit) => unit.code === "fact_extraction") as WorkUnit | undefined;
  const factOutputs = workspace.ai_outputs.filter((output) => output.output_type === "fact_extraction").sort((a, b) => b.version - a.version);
  const latestOutput = factOutputs[0] as AIOutput | undefined;
  const isRunning = factUnit?.status === "运行中";
  const pending = workspace.facts.filter((fact) => fact.status === "待确认");
  const confirmed = workspace.facts.filter((fact) => fact.status === "已确认");
  const rejected = workspace.facts.filter((fact) => fact.status === "已驳回");
  const redactionReady = !workspace.workflow_state?.blockers.some((blocker) => blocker.code === "REDACTION_REQUIRED");
  const recoverablePrerequisite = redactionReady && isRedactionPrerequisiteWorkUnit(factUnit);
  const failure = factUnit && !recoverablePrerequisite && isWorkUnitCurrentForMaterial(factUnit, workspace.case.material_version)
    ? factUnitFailure(factUnit)
    : null;

  // Once every current material has a confirmed redaction, form the first fact
  // draft automatically. A parsed document alone is not safe model input.
  const needsRun = !workspace.facts.length && Boolean(factUnit) && (
    recoverablePrerequisite || !["运行中", "待人工复核", "失败"].includes(factUnit?.status || "")
  );
  const autoRanRef = useRef(false);
  useEffect(() => {
    if (!needsRun || autoRanRef.current || !factUnit) return;
    if (!redactionReady) return;
    autoRanRef.current = true;
    void request(`/cases/${caseId}/work-units/${factUnit.id}/run`).catch(() => undefined);
  }, [caseId, factUnit?.id, factUnit?.status, needsRun, redactionReady]);

  const review = (fact: CaseFact, action: string, human_fact = "", revision_reason = "人工核验案件材料后作出判断。") => request(`/facts/${fact.id}/review`, "POST", { action, human_fact, reason: revision_reason });
  const openEdit = (fact: CaseFact) => { setEditing(fact); setRevision(fact.human_fact || fact.ai_fact); setReason("根据原始材料修订事实表述。"); };

  async function adoptAndAdvance() {
    const ok = await request(`/cases/${caseId}/facts/adopt`, "POST", {
      operation_id: operationId(`facts-adopt-${caseId}`),
      reason: "律师审阅后采用当前事实版本，并进入争点确认。",
    });
    if (ok) onAdvance();
  }

  const orderedFacts = [...pending, ...confirmed, ...rejected];

  return (
    <section className="space-y-5">
      <PanelHeading
        title={step.title}

        action={<WorkflowStageActions
          busy={Boolean(busy)}
          runLabel={isRunning ? "正在整理事实" : workspace.facts_adopted ? "重新形成新草稿" : (factUnit?.status === "失败" ? "重新整理事实" : "开始事实整理")}
          runDisabled={!factUnit || isRunning || Boolean(failure && !failure.retryable)}
          onRun={factUnit ? () => { void request(`/cases/${caseId}/work-units/${factUnit.id}/run`); } : undefined}
          confirmLabel="确认事实并进入争点梳理"
          confirmedLabel={`已确认事实 V${workspace.case.fact_version}`}
          confirmDisabled={!pending.length && !confirmed.length}
          confirmed={workspace.facts_adopted}
          onConfirm={() => { void adoptAndAdvance(); }}
        />}
      />

      <div className="flex flex-wrap gap-2 text-sm">
        <VersionChip label="正式事实" value={workspace.case.fact_version > 0 ? `V${workspace.case.fact_version}` : "未发布"} tone="court" />
        <VersionChip label="输入材料" value={workspace.case.material_version > 0 ? `V${workspace.case.material_version}` : "未发布"} />
        <span className="status-badge status-pending">待人工确认 {pending.length}</span>
        <span className="status-badge status-confirmed">已人工确认 {confirmed.length}</span>
        <span className="status-badge status-expired">已驳回 {rejected.length}</span>
      </div>

      {failure && (
        <div role="alert" className="flex flex-wrap items-start justify-between gap-3 rounded-md border-l-2 border-[var(--danger)] bg-[var(--danger-bg)] px-4 py-3 text-sm text-[var(--danger)]">
          <span className="flex min-w-0 items-start gap-2">
            <AlertTriangle className="mt-0.5 shrink-0" size={16} />
            <span>
              <strong className="block">事实整理失败</strong>
              <span className="mt-0.5 block leading-6">{failure.message}</span>
            </span>
          </span>
          {failure.retryable && factUnit && (
            <button className="button-secondary shrink-0" type="button" disabled={Boolean(busy)} onClick={() => { void request(`/cases/${caseId}/work-units/${factUnit.id}/run`); }}>
              重新整理事实
            </button>
          )}
        </div>
      )}

      {latestOutput && <FactExtractionHistory outputs={factOutputs} />}

      {!workspace.facts.length ? (
        <EmptyState
          title={failure ? "事实草稿尚未形成" : "尚未形成事实草稿"}

        />
      ) : (
        <div className="space-y-3">{orderedFacts.map((fact) => <FactCard key={fact.id} fact={fact} confirmed={fact.status === "已确认"} busy={Boolean(busy)} onReview={review} onEdit={openEdit} />)}</div>
      )}

      {editing && (
        <section className="workspace-card">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2"><EntityCode kind="fact" id={editing.id} /><h3 className="font-semibold text-ink">修改事实</h3></div>
            <button title="关闭" onClick={() => setEditing(null)}><X size={18} /></button>
          </div>
          <textarea className="mt-4 min-h-28 w-full rounded-md border border-line px-3 py-2 text-sm leading-6 focus:border-court" value={revision} onChange={(event) => setRevision(event.target.value)} />
          <input className="mt-3 w-full rounded-md border border-line px-3 py-2 text-sm focus:border-court" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="填写修改原因" />
          <button className="button-primary mt-3" onClick={() => void review(editing, "修改", revision, reason).then((ok) => ok && setEditing(null))}>
            <Save size={16} />保存人工版本
          </button>
        </section>
      )}
    </section>
  );
}
