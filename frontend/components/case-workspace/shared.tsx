"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, CircleAlert } from "lucide-react";
import type { WorkflowVisualState } from "@/lib/workflow-config";
import { statusTone, type Tone } from "@/lib/tone";
import { Trio } from "@/components/ui/Display";
import { ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

export const visualStateMeta: Record<WorkflowVisualState, { label: string; tone: Tone }> = {
  waiting: { label: "等待前序步骤", tone: "none" },
  ai_generated: { label: "系统草稿", tone: "draft" },
  pending_review: { label: "待人工确认", tone: "near" },
  human_confirmed: { label: "已人工确认", tone: "ok" },
  rerun_required: { label: "需要更新", tone: "miss" },
  failed: { label: "失败", tone: "miss" },
  ready: { label: "可以开始", tone: "none" },
  expired: { label: "已过期", tone: "miss" },
  unavailable: { label: "尚未接入", tone: "none" },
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
  if (status === "候选") return <span className="status-badge status-ai">候选</span>;
  return <ReasoningStatusBadge status={status} label={recordStatusLabel[status]} />;
}

/** 单条记录的状态色；驳回的记录不再需要处理，归为灰。 */
export function recordTone(status: string): Tone {
  return status === "已驳回" ? "none" : statusTone(status);
}

/** 审阅完一条后跳到下一条还没处理的；没有了就停在原地。 */
export function nextPending<T extends { id: number }>(items: T[], currentId: number, pending: (item: T) => boolean) {
  const at = items.findIndex((item) => item.id === currentId);
  const rest = [...items.slice(at + 1), ...items.slice(0, Math.max(at, 0))];
  return rest.find(pending)?.id ?? null;
}

/** 处理中和完成提示浮在底部，不推动正文；出错留在正文上方，直到下一次操作。 */
export function WorkspaceFeedback({ loading, error, notice, onRetry }: { loading?: boolean; error?: string; notice?: string; onRetry?: () => void }) {
  if (loading) return <div className="case-toast" role="status"><Trio small />正在处理…</div>;
  if (error) return <div role="alert" className="ban bad case-error"><CircleAlert /><span className="flex-1">{error}</span>{onRetry && <button className="btn sm" type="button" onClick={onRetry}>重新加载</button>}</div>;
  if (notice) return <div role="status" className="case-toast"><CheckCircle2 />{notice}</div>;
  return null;
}

/** 面板自己的提示条。 */
export function PanelNotes({ problem, notice }: { problem?: string; notice?: string }) {
  return <>
    {problem && <div role="alert" className="ban bad"><CircleAlert /><span className="flex-1">{problem}</span></div>}
    {notice && <div role="status" className="ban ok"><CheckCircle2 /><span className="flex-1">{notice}</span></div>}
  </>;
}
