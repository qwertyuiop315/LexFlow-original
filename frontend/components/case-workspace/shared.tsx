"use client";

import { useEffect, useState, type ReactNode } from "react";
import { AlertCircle, AlertTriangle, Check, CheckCircle2, ChevronRight, Loader2, Play, RefreshCw } from "lucide-react";
import type { WorkflowVisualState } from "@/lib/workflow-config";
import { EmptyReasoningState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

export const visualStateMeta: Record<WorkflowVisualState, { label: string; className: string }> = {
  waiting: { label: "等待前序步骤", className: "bg-[var(--inactive-subtle)] text-[var(--inactive)]" },
  ai_generated: { label: "系统草稿", className: "bg-[var(--ai-100)] text-[var(--ai-600)]" },
  pending_review: { label: "待人工确认", className: "bg-[var(--warning-bg)] text-[var(--warning)]" },
  human_confirmed: { label: "已人工确认", className: "bg-[var(--mint-subtle)] text-[var(--mint)]" },
  rerun_required: { label: "需要更新", className: "bg-[var(--danger-bg)] text-[var(--danger)]" },
  failed: { label: "失败", className: "bg-[var(--danger-bg)] text-[var(--danger)]" },
  ready: { label: "可以开始", className: "bg-[var(--court-subtle)] text-[var(--court)]" },
  expired: { label: "已过期", className: "bg-[var(--inactive-subtle)] text-[var(--inactive)]" },
  unavailable: { label: "尚未接入", className: "bg-[var(--inactive-subtle)] text-[var(--inactive)]" },
};

export function useTransientNotice(timeoutMs = 8000) {
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), timeoutMs);
    return () => window.clearTimeout(timer);
  }, [notice, timeoutMs]);

  return [notice, setNotice] as const;
}

export const recordStatusClass: Record<string, string> = {
  已批准: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  已接受: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  已修改: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  已完成: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  已确认: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  人工确认: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  可生成: "bg-[var(--mint-subtle)] text-[var(--mint)]",
  部分已批准: "bg-[var(--court-subtle)] text-[var(--court)]",
  待人工复核: "bg-[var(--warning-bg)] text-[var(--warning)]",
  待复核: "bg-[var(--warning-bg)] text-[var(--warning)]",
  待确认: "bg-[var(--warning-bg)] text-[var(--warning)]",
  AI建议: "bg-[var(--ai-100)] text-[var(--ai-600)]",
  分析中: "bg-[var(--ai-100)] text-[var(--ai-600)]",
  已驳回: "bg-[var(--danger-bg)] text-[var(--danger)]",
  需修改: "bg-[var(--danger-bg)] text-[var(--danger)]",
  需重新生成: "bg-[var(--warning-bg)] text-[var(--warning)]",
  失败: "bg-[var(--danger-bg)] text-[var(--danger)]",
  已失效: "bg-[var(--inactive-subtle)] text-[var(--inactive)]",
  候选: "bg-[var(--ai-100)] text-[var(--ai-600)]",
};

const recordStatusLabel: Record<string, string> = {
  AI建议: "系统草稿",
  待人工复核: "待人工确认",
  待复核: "待人工确认",
  待确认: "待人工确认",
  已批准: "已人工确认",
  已接受: "已人工确认",
  已修改: "已人工确认",
  已确认: "已人工确认",
  人工确认: "已人工确认",
  需修改: "需要更新",
  需重新生成: "需要更新",
};

export function StatusBadge({ status }: { status: string }) {
  if (status === "已驳回") return <span className="status-badge status-expired">已驳回</span>;
  if (status === "候选") return <span className="status-badge bg-[var(--ai-100)] text-[var(--ai-600)]">候选</span>;
  return <ReasoningStatusBadge status={status} label={recordStatusLabel[status]} />;
}

export function PanelHeading({ title, action }: { title: string; description?: string; action?: ReactNode }) {
  return <div className="section-header"><div className="min-w-0"><h2>{title}</h2></div>{action && <div className="shrink-0">{action}</div>}</div>;
}

/**
 * The single action pattern used by every review stage:
 * run/re-run the AI step, then confirm and move to the next stage in one action.
 * Keeping this in one component prevents stage pages from drifting into
 * different button meanings and duplicate "next" actions.
 */
export function WorkflowStageActions({
  busy,
  runLabel,
  runDisabled = false,
  onRun,
  confirmLabel,
  confirmedLabel = "已确认",
  confirmDisabled = false,
  confirmed = false,
  confirmedAction = false,
  onConfirm,
}: {
  busy?: boolean;
  runLabel: string;
  runDisabled?: boolean;
  onRun?: () => void;
  confirmLabel: string;
  confirmedLabel?: string;
  confirmDisabled?: boolean;
  confirmed?: boolean;
  confirmedAction?: boolean;
  onConfirm?: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {onRun && (
        <button className="button-secondary" type="button" disabled={Boolean(busy) || runDisabled} onClick={onRun}>
          {busy ? <RefreshCw size={16} className="animate-spin" /> : <Play size={16} />}
          {busy ? "处理中" : runLabel}
        </button>
      )}
      <button className="button-primary" type="button" disabled={Boolean(busy) || confirmDisabled || (confirmed && !confirmedAction)} onClick={onConfirm}>
        <Check size={16} />{confirmed ? confirmedLabel : confirmLabel}{(!confirmed || confirmedAction) && <ChevronRight size={16} />}
      </button>
    </div>
  );
}

export function EmptyState({ title, action }: { title: string; description?: string; action?: ReactNode }) {
  return <EmptyReasoningState title={title}  action={action} />;
}

export type ExceptionItem = {
  key: string;
  label: string;
  detail?: string;
  tone?: "warning" | "danger" | "neutral";
};

export function ExceptionQueue({ title = "优先处理", items }: { title?: string; items: ExceptionItem[] }) {
  if (!items.length) return null;
  return (
    <section className="rounded-md border border-[var(--warning-border)] bg-[var(--warning-bg)] p-4" aria-label={title}>
      <div className="flex items-center gap-2 text-sm font-semibold text-[var(--warning)]"><AlertTriangle size={16} />{title} · {items.length}</div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {items.map((item) => (
          <div key={item.key} className={`rounded-md border px-3 py-2 text-xs leading-5 ${item.tone === "danger" ? "border-[var(--danger-border)] bg-[var(--danger-bg)]" : "border-[var(--warning-border)] bg-[var(--surface-sunken)]"}`}>
            <div className={`font-semibold ${item.tone === "danger" ? "text-[var(--danger)]" : "text-[var(--warning)]"}`}>{item.label}</div>
            {item.detail && <div className="mt-0.5 text-[var(--ink-subtle)]">{item.detail}</div>}
          </div>
        ))}
      </div>
    </section>
  );
}

export function WorkspaceFeedback({ loading, error, notice, onRetry }: { loading?: boolean; error?: string; notice?: string; onRetry?: () => void }) {
  if (loading) return <div className="flex items-center gap-2 rounded-md border-l-2 border-[var(--court)] bg-[var(--court-subtle)] px-4 py-3 text-sm text-[var(--court)]"><Loader2 className="animate-spin" size={16} />正在处理…</div>;
  if (error) return <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md border-l-2 border-[var(--danger)] bg-[var(--danger-bg)] px-4 py-3 text-sm text-[var(--danger)]"><span className="flex items-center gap-2"><AlertCircle size={16} />{error}</span>{onRetry && <button className="button-secondary" type="button" onClick={onRetry}>重新加载</button>}</div>;
  if (notice) return <div role="status" className="flex items-center gap-2 rounded-md border-l-2 border-[var(--mint)] bg-[var(--mint-subtle)] px-4 py-3 text-sm text-[var(--mint)]"><CheckCircle2 size={16} />{notice}</div>;
  return null;
}

export function formatUnknown(value: unknown) {
  if (Array.isArray(value)) return value.map((item) => `• ${String(item)}`).join("\n");
  if (value && typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value || "待生成");
}
