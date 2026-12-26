"use client";

import { useEffect, useState, type ReactNode } from "react";
import { AlertCircle, AlertTriangle, Check, CheckCircle2, ChevronRight, Loader2, Play, RefreshCw } from "lucide-react";
import type { WorkflowVisualState } from "@/lib/workflow-config";
import { EmptyReasoningState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

export const visualStateMeta: Record<WorkflowVisualState, { label: string; className: string }> = {
  waiting: { label: "等待前序步骤", className: "bg-[var(--none1)] text-[var(--ink3)]" },
  ai_generated: { label: "系统草稿", className: "bg-[var(--none1)] text-[var(--ink2)]" },
  pending_review: { label: "待人工确认", className: "bg-[var(--near1)] text-[var(--near2)]" },
  human_confirmed: { label: "已人工确认", className: "bg-[var(--ok1)] text-[var(--ok2)]" },
  rerun_required: { label: "需要更新", className: "bg-[var(--miss1)] text-[var(--miss2)]" },
  failed: { label: "失败", className: "bg-[var(--miss1)] text-[var(--miss2)]" },
  ready: { label: "可以开始", className: "bg-[var(--ok1)] text-[var(--ok)]" },
  expired: { label: "已过期", className: "bg-[var(--none1)] text-[var(--ink3)]" },
  unavailable: { label: "尚未接入", className: "bg-[var(--none1)] text-[var(--ink3)]" },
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
  已批准: "bg-[var(--ok1)] text-[var(--ok2)]",
  已接受: "bg-[var(--ok1)] text-[var(--ok2)]",
  已修改: "bg-[var(--ok1)] text-[var(--ok2)]",
  已完成: "bg-[var(--ok1)] text-[var(--ok2)]",
  已确认: "bg-[var(--ok1)] text-[var(--ok2)]",
  人工确认: "bg-[var(--ok1)] text-[var(--ok2)]",
  可生成: "bg-[var(--ok1)] text-[var(--ok2)]",
  部分已批准: "bg-[var(--ok1)] text-[var(--ok)]",
  待人工复核: "bg-[var(--near1)] text-[var(--near2)]",
  待复核: "bg-[var(--near1)] text-[var(--near2)]",
  待确认: "bg-[var(--near1)] text-[var(--near2)]",
  AI建议: "bg-[var(--none1)] text-[var(--ink2)]",
  分析中: "bg-[var(--none1)] text-[var(--ink2)]",
  已驳回: "bg-[var(--miss1)] text-[var(--miss2)]",
  需修改: "bg-[var(--miss1)] text-[var(--miss2)]",
  需重新生成: "bg-[var(--near1)] text-[var(--near2)]",
  失败: "bg-[var(--miss1)] text-[var(--miss2)]",
  已失效: "bg-[var(--none1)] text-[var(--ink3)]",
  候选: "bg-[var(--none1)] text-[var(--ink2)]",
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
  if (status === "候选") return <span className="status-badge bg-[var(--none1)] text-[var(--ink2)]">候选</span>;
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
    <section className="rounded-md border border-[var(--near)] bg-[var(--near1)] p-4" aria-label={title}>
      <div className="flex items-center gap-2 text-sm font-semibold text-[var(--near2)]"><AlertTriangle size={16} />{title} · {items.length}</div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {items.map((item) => (
          <div key={item.key} className={`rounded-md border px-3 py-2 text-xs leading-5 ${item.tone === "danger" ? "border-[var(--miss)] bg-[var(--miss1)]" : "border-[var(--near)] bg-[var(--none1)]"}`}>
            <div className={`font-semibold ${item.tone === "danger" ? "text-[var(--miss2)]" : "text-[var(--near2)]"}`}>{item.label}</div>
            {item.detail && <div className="mt-0.5 text-[var(--ink2)]">{item.detail}</div>}
          </div>
        ))}
      </div>
    </section>
  );
}

export function WorkspaceFeedback({ loading, error, notice, onRetry }: { loading?: boolean; error?: string; notice?: string; onRetry?: () => void }) {
  if (loading) return <div className="flex items-center gap-2 rounded-md border-l-2 border-[var(--ok)] bg-[var(--ok1)] px-4 py-3 text-sm text-[var(--ok)]"><Loader2 className="animate-spin" size={16} />正在处理…</div>;
  if (error) return <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md border-l-2 border-[var(--miss2)] bg-[var(--miss1)] px-4 py-3 text-sm text-[var(--miss2)]"><span className="flex items-center gap-2"><AlertCircle size={16} />{error}</span>{onRetry && <button className="button-secondary" type="button" onClick={onRetry}>重新加载</button>}</div>;
  if (notice) return <div role="status" className="flex items-center gap-2 rounded-md border-l-2 border-[var(--ok2)] bg-[var(--ok1)] px-4 py-3 text-sm text-[var(--ok2)]"><CheckCircle2 size={16} />{notice}</div>;
  return null;
}

export function formatUnknown(value: unknown) {
  if (Array.isArray(value)) return value.map((item) => `• ${String(item)}`).join("\n");
  if (value && typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value || "待生成");
}
