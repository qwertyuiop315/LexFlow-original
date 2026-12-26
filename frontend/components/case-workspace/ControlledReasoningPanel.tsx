"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, ShieldCheck, Sparkles } from "lucide-react";
import { api, apiErrorMessage, operationId, recoverNetworkMutation, type CaseWorkspace } from "@/lib/api";
import { EmptyState, PanelHeading, useTransientNotice } from "./shared";

export function ControlledReasoningPanel({ caseId, workspace, onWorkspaceReload }: { caseId: number; workspace: CaseWorkspace; onWorkspaceReload: () => Promise<boolean> }) {
  const [snapshot, setSnapshot] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useTransientNotice();

  async function loadSnapshot() {
    try {
      const data = await api<Record<string, unknown>>(`/cases/${caseId}/reasoning-snapshots/latest`);
      setSnapshot(data);
    } catch { /* not yet generated */ }
  }
  useEffect(() => { void loadSnapshot(); }, [caseId]);

  async function generate() {
    setBusy(true); setError(""); setNotice("");
    try {
      const id = operationId(`reasoning-${caseId}`);
      const result = await api<Record<string, unknown>>(`/cases/${caseId}/reasoning/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": id },
        body: JSON.stringify({ operation_id: id, reason: "律师审阅后启动受控法律推理。" }),
      });
      setSnapshot(result);
      setNotice("请求权分析已生成，待审阅。");
      await onWorkspaceReload();
    } catch (e) {
      if (await recoverNetworkMutation(e, onWorkspaceReload)) {
        await loadSnapshot();
        setError("");
        setNotice("连接曾短暂中断，已重新读取请求权分析状态。");
      } else {
        setError(apiErrorMessage(e, "请求权分析未能完成，请检查模型与调用配置。"));
      }
    } finally { setBusy(false); }
  }

  const ready = workspace.facts_adopted && workspace.issues_adopted && workspace.case.analysis_version > 0;

  return (
    <section className="space-y-5">
      <PanelHeading
        title="请求权分析模式"

        action={
          ready && (
            <button className="button-primary" type="button" disabled={busy} onClick={() => void generate()}>
              <Sparkles size={16} />{snapshot ? "重新形成分析" : "开始请求权分析"}
            </button>
          )
        }
      />

      {!ready && (
        <div className="feedback-state border-[var(--near)] bg-[var(--near1)] text-[var(--near2)]">
          <AlertTriangle size={17} />需要先确认事实、争点并完成基本分析，才能使用请求权分析模式。
        </div>
      )}

      {error && (
        <div className="feedback-state border-[var(--near)] bg-[var(--near1)] text-[var(--near2)]">
          <AlertTriangle size={17} />{error}
        </div>
      )}

      {notice && (
        <div className="feedback-state border-[var(--ok2)] bg-[var(--ok1)] text-[var(--ok2)]">
          <ShieldCheck size={17} />{notice}
        </div>
      )}

      {!snapshot && ready && (
        <EmptyState
          title="尚未形成请求权分析"

        />
      )}

      {snapshot && (
        <div className="rounded-lg border border-line bg-card px-4 py-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-ink"><ShieldCheck size={16} className="text-[var(--ok)]" />请求权分析记录</div>

          <div className="mt-3 grid gap-2 text-xs sm:grid-cols-3">
            <div className="rounded-md bg-[var(--sunk)] p-3"><span className="text-ink-3">记录版本</span><strong className="mt-1 block text-ink">V{String(snapshot.generation_version || 1)}</strong></div>
            <div className="rounded-md bg-[var(--sunk)] p-3"><span className="text-ink-3">请求权项</span><strong className="mt-1 block text-ink">{Array.isArray(snapshot.claims) ? snapshot.claims.length : 0}</strong></div>
            <div className="rounded-md bg-[var(--sunk)] p-3"><span className="text-ink-3">形成方式</span><strong className="mt-1 block text-ink">系统辅助整理</strong></div>
          </div>
        </div>
      )}
    </section>
  );
}
