"use client";

import { useEffect, useRef, useState } from "react";
import { Check, CircleAlert, Pencil, Save, X } from "lucide-react";
import { operationId, type AIOutput, type CaseFact, type CaseWorkspace, type WorkUnit } from "@/lib/api";
import { isRedactionPrerequisiteWorkUnit, isWorkUnitCurrentForMaterial } from "@/lib/workflow-config";
import { Nil } from "@/components/ui/Display";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import { nextPending, recordTone, StatusBadge } from "./shared";
import { Cells, Facts, StageFoot, StageHead, StepActions, StepBoard } from "./StepBoard";
import ImprovementPanel from "./ImprovementPanel";
import LongReadPanel, { type ReadMode } from "./LongReadPanel";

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

type ReadingAnchor = {
  document_id: number; version: number; quote: string;
  start: number | null; end: number | null; range: [number, number];
};

function ReadingQuotes({ fact, outputs }: { fact: CaseFact; outputs: AIOutput[] }) {
  for (const output of outputs) {
    if (output.material_version !== fact.material_version || !output.input_snapshot_json?.reading) continue;
    const meta = output.meta_json as { structured?: { key_facts?: {
      fact_id: number; content: string; source: string; anchors?: ReadingAnchor[];
    }[] } } | undefined;
    const record = meta?.structured?.key_facts?.find(item =>
      item.fact_id === fact.id && item.content === fact.ai_fact && item.source === fact.source_document);
    if (!record?.anchors?.length) continue;
    return <details className="fold" key={output.id}>
      <summary>查看提取时的脱敏引文（{record.anchors.length} 处）</summary>
      <p>以下为整理时的副本，请对照当前材料核验。位置按字符计。</p>
      {record.anchors.map((a, index) => <div key={index}>
        <small>材料 #{a.document_id} · 脱敏 V{a.version} · {a.start == null
          ? `片段 ${a.range[0] + 1}–${a.range[1]} 内多处匹配`
          : `字符 ${a.start + 1}–${a.end}`}</small>
        <p className="quote">{a.quote}</p>
      </div>)}
    </details>;
  }
  return null;
}

/** 每次整理都留底，可以翻回去看当时的草稿。 */
function FactExtractionHistory({ outputs }: { outputs: AIOutput[] }) {
  const [activeVersion, setActiveVersion] = useState<string | null>(null);
  if (outputs.length <= 1) return null;
  const active = outputs.find((item) => String(item.version) === activeVersion) || outputs[0];
  return <details className="fold">
    <summary>事实整理历史，共 {outputs.length} 次</summary>
    <div className="stage-sec">
      <Seg small label="选择一次整理" value={String(active.version)} onChange={setActiveVersion} options={outputs.map((item) => ({ value: String(item.version), label: `G${item.version}` }))} />
      <pre className="quote tall">{active.reviewed_content || active.content}</pre>
      <p>{active.review_status ? `${active.review_status}，` : ""}生成于 {new Date(active.created_at).toLocaleString("zh-CN")}，执行方式：{active.execution_mode === "llm" ? "大模型" : active.execution_mode === "fallback" ? "备用模式" : "未标注"}</p>
    </div>
  </details>;
}

export function FactReviewPanel({ caseId, workspace, busy, request, onAdvance, onReload }: {
  caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance: () => void;
  onReload: (options?: { silent?: boolean }) => Promise<boolean>;
}) {
  const [activeId, setActiveId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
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
  const [readMode, setReadMode] = useState<ReadMode>("checking");
  const canPlan = Boolean(factUnit) && workspace.case.workflow_mode === "ai_case" && redactionReady;
  const direct = !canPlan || readMode === "short";
  const locked = Boolean(busy) || (canPlan && readMode === "active");
  const recoverablePrerequisite = redactionReady && isRedactionPrerequisiteWorkUnit(factUnit);
  const failure = factUnit && !recoverablePrerequisite && isWorkUnitCurrentForMaterial(factUnit, workspace.case.material_version)
    ? factUnitFailure(factUnit)
    : null;

  // Only short, confirmed copies can use the automatic single-call path.
  // The backend measures the actual redacted input before this choice.
  const needsRun = !workspace.facts.length && Boolean(factUnit) && (
    recoverablePrerequisite || !["运行中", "待人工复核", "失败"].includes(factUnit?.status || "")
  );
  const autoRanRef = useRef(false);
  useEffect(() => {
    if (!needsRun || autoRanRef.current || !factUnit) return;
    if (!redactionReady || !direct) return;
    autoRanRef.current = true;
    void request(`/cases/${caseId}/work-units/${factUnit.id}/run`).catch(() => undefined);
  }, [caseId, factUnit?.id, factUnit?.status, needsRun, redactionReady, direct]);

  const orderedFacts = [...pending, ...confirmed, ...rejected];
  const fact = orderedFacts.find((item) => item.id === activeId) || orderedFacts[0];
  const at = orderedFacts.indexOf(fact);
  const editing = Boolean(fact && editingId === fact.id);

  function show(id: number) { setActiveId(id); setEditingId(null); }
  async function review(item: CaseFact, action: string, human_fact = "", revision_reason = "人工核验案件材料后作出判断。") {
    const next = nextPending(orderedFacts, item.id, (candidate) => candidate.status === "待确认");
    // 确认后这条会换到「已确认」一组，先记住它，再翻到下一条待确认的
    setActiveId(item.id);
    const ok = await request(`/facts/${item.id}/review`, "POST", { action, human_fact, reason: revision_reason });
    if (ok) { setEditingId(null); if (next) setActiveId(next); }
    return ok;
  }
  function openEdit(item: CaseFact) { setActiveId(item.id); setEditingId(item.id); setRevision(item.human_fact || item.ai_fact); setReason("根据原始材料修订事实表述。"); }

  async function adoptAndAdvance() {
    const ok = await request(`/cases/${caseId}/facts/adopt`, "POST", {
      operation_id: operationId(`facts-adopt-${caseId}`),
      reason: "律师审阅后采用当前事实版本，并进入争点确认。",
    });
    if (ok) onAdvance();
  }

  const run = factUnit && direct && redactionReady ? () => { void request(`/cases/${caseId}/work-units/${factUnit.id}/run`); } : undefined;
  const tone = failure ? "miss" : workspace.facts_adopted ? "ok" : orderedFacts.length ? "near" : "none";

  return (
    <StepBoard
      tone={tone}
      count={orderedFacts.length ? (pending.length || confirmed.length) : undefined}
      unit={failure ? "事实整理失败" : !orderedFacts.length ? (isRunning ? "正在整理事实" : "尚无事实草稿") : pending.length ? "条事实待确认" : "条事实已确认"}
      listLabel="事实清单"
      items={orderedFacts.map((item) => ({ key: item.id, tone: recordTone(item.status), kicker: item.category || "关键事实", title: item.human_fact || item.ai_fact }))}
      activeKey={fact?.id}
      onSelect={(key) => show(Number(key))}
      top={orderedFacts.length ? <Cells label="已确认事实" done={confirmed.length} total={confirmed.length + pending.length} /> : undefined}
      foot={<StepActions
        busy={locked}
        runLabel={isRunning ? "正在整理事实" : workspace.facts_adopted ? "重新形成新草稿" : (factUnit?.status === "失败" || workspace.facts.length ? "重新整理事实" : "开始事实整理")}
        runDisabled={!factUnit || isRunning || Boolean(failure && !failure.retryable)}
        onRun={run}
        confirmLabel="确认事实并进入争点梳理"
        confirmedLabel={`已确认事实 V${workspace.case.fact_version}`}
        confirmDisabled={!pending.length && !confirmed.length}
        confirmed={workspace.facts_adopted}
        onConfirm={() => { void adoptAndAdvance(); }}
      />}
    >
      {canPlan && factUnit && <LongReadPanel
        key={caseId + ":" + workspace.case.material_version + ":" + factUnit.id} caseId={caseId} unitId={factUnit.id} disabled={Boolean(busy) || editing}
        onMode={setReadMode} onReload={onReload}
      />}
      {failure && <div role="alert" className="ban bad"><CircleAlert /><span className="flex-1">{failure.message}</span>
        {failure.retryable && run && <button className="btn sm" type="button" disabled={Boolean(busy)} onClick={run}>重试</button>}
      </div>}

      {!fact ? <Nil title={failure ? "事实草稿尚未形成" : isRunning ? "正在从材料里整理事实" : redactionReady ? "尚未形成事实草稿" : "先确认材料脱敏，再整理事实"} /> : <div className="turn" key={fact.id}>
        <StageHead kicker={<><EntityCode kind="fact" id={fact.id} />{fact.category || "关键事实"}</>} side={<StatusBadge status={fact.status} />} />
        <div className="stage-cols">
          {editing ? <div className="stage-form">
            <label className="field"><span>事实表述</span><textarea autoFocus value={revision} onChange={(event) => setRevision(event.target.value)} /></label>
            <label className="field"><span>修改原因</span><input value={reason} onChange={(event) => setReason(event.target.value)} /></label>
          </div> : <div className="stage-sec">
            <p className="stage-lead">{fact.human_fact || fact.ai_fact}</p>
            <ReadingQuotes fact={fact} outputs={factOutputs} />
            {fact.human_fact && fact.human_fact !== fact.ai_fact && <details className="fold"><summary>查看系统原表述</summary><p className="quote">{fact.ai_fact}</p></details>}
          </div>}
          <aside className="note"><Facts items={[["来源", fact.source_document || "案件输入"], ["置信度", fact.confidence || "未标注"], ["事实版本", fact.fact_version > 0 ? `V${fact.fact_version}` : "未发布"], ["输入材料", workspace.case.material_version > 0 ? `V${workspace.case.material_version}` : "未发布"]]} /></aside>
        </div>
        <StageFoot index={at} total={orderedFacts.length} onTurn={(index) => show(orderedFacts[index].id)}>
          {editing ? <>
            <button className="button-primary" type="button" disabled={Boolean(busy) || !revision.trim()} onClick={() => void review(fact, "修改", revision, reason)}><Save />保存人工版本</button>
            <button className="btn quiet" type="button" onClick={() => setEditingId(null)}>取消</button>
          </> : fact.status === "待确认" && <>
            <button className="button-primary" type="button" disabled={locked} onClick={() => void review(fact, "接受", fact.ai_fact, "人工核验材料后确认该项事实。")}><Check />确认</button>
            <button className="btn" type="button" disabled={locked} onClick={() => openEdit(fact)}><Pencil />修改</button>
            <button className="btn quiet" type="button" disabled={locked} onClick={() => void review(fact, "驳回", "", "现有材料不足以支持该事实。")}><X />驳回</button>
          </>}
        </StageFoot>
      </div>}
      {latestOutput && <FactExtractionHistory outputs={factOutputs} />}
      {workspace.case.workflow_mode === "ai_case" && <ImprovementPanel caseId={workspace.case.id} fact={fact} />}
    </StepBoard>
  );
}
