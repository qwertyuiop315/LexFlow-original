"use client";

import { useEffect, useState } from "react";
import { RefreshCw, Sparkles } from "lucide-react";
import { api, apiErrorMessage, operationId, recoverNetworkMutation, type CaseWorkspace } from "@/lib/api";
import { PanelNotes, useTransientNotice } from "./shared";
import { Facts } from "./StepBoard";

type ReasoningWorkspace = { active_snapshot: { generation_version: number } | null; claims: unknown[] };

export function ControlledReasoningPanel({ caseId, workspace, onWorkspaceReload }: { caseId: number; workspace: CaseWorkspace; onWorkspaceReload: () => Promise<boolean> }) {
  const [reasoning, setReasoning] = useState<ReasoningWorkspace | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useTransientNotice();

  async function loadSnapshot() {
    try {
      setReasoning(await api<ReasoningWorkspace>(`/cases/${caseId}/reasoning-snapshots/latest`));
      return true;
    } catch {
      setError("请求权分析没有读出来，请刷新页面重试。");
      return false;
    }
  }
  useEffect(() => { void loadSnapshot(); }, [caseId]);

  async function generate() {
    setBusy(true); setError(""); setNotice("");
    try {
      const id = operationId(`reasoning-${caseId}`);
      const result = await api<ReasoningWorkspace>(`/cases/${caseId}/reasoning/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": id },
        body: JSON.stringify({ operation_id: id, reason: "律师审阅后启动受控法律推理。" }),
      });
      setReasoning(result);
      setNotice("请求权分析已生成，待审阅。");
      await onWorkspaceReload();
    } catch (e) {
      if (await recoverNetworkMutation(e, onWorkspaceReload)) {
        if (await loadSnapshot()) setNotice("连接曾短暂中断，已重新读取请求权分析状态。");
      } else {
        setError(apiErrorMessage(e, "请求权分析未能完成，请检查模型与调用配置。"));
      }
    } finally { setBusy(false); }
  }

  const snapshot = reasoning?.active_snapshot;
  const ready = workspace.facts_adopted && workspace.issues_adopted && workspace.case.analysis_version > 0;

  return <section>
    <div className="section-header">
      <h2>请求权分析</h2>
      {ready ? <button className="btn" type="button" disabled={busy} onClick={() => void generate()}>{busy ? <RefreshCw className="animate-spin" /> : <Sparkles />}{busy ? "正在分析" : snapshot ? "重新形成分析" : "开始请求权分析"}</button>
        : <span className="text-ink-3">确认事实、争点并完成基本分析后可用</span>}
    </div>
    <PanelNotes problem={error} notice={notice} />
    {snapshot && <Facts columns={3} items={[["记录版本", `V${snapshot.generation_version}`], ["请求权项", String(reasoning.claims.length)], ["形成方式", "系统辅助整理"]]} />}
  </section>;
}
