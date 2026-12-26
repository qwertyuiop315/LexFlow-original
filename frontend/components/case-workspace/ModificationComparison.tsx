"use client";

import { ArrowRight, Bot, Pencil, UserCheck } from "lucide-react";
import type { Trace } from "@/lib/api";

export function ModificationComparison({
  traces,
  emptyLabel = "",
}: {
  traces: Trace[];
  emptyLabel?: string;
}) {
  if (!traces.length) {
    return (
      <div className="empty-state py-6">
        <Pencil size={20} />
        <div>
          <div className="font-medium text-ink">暂无修改记录</div>
          {emptyLabel && <p>{emptyLabel}</p>}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {traces.map((trace) => (
        <article
          key={trace.id}
          className="rounded-lg border border-line bg-card p-4"
        >
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <span className="font-medium text-ink-3">
              {new Date(trace.created_at).toLocaleString("zh-CN")}
            </span>
            <span className="rounded-full bg-[var(--sunk)] px-2 py-0.5 text-ink-3">
              {trace.action || trace.object_type}
            </span>
            {trace.tags?.length > 0 && trace.tags.map((tag) => (
              <span
                key={tag}
                className="rounded-full bg-[var(--none1)] px-2 py-0.5 text-xs text-[var(--ink2)]"
              >
                {tag}
              </span>
            ))}
          </div>

          {trace.ai_suggestion && trace.human_revision ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-md border border-[var(--line2)] bg-[var(--sunk)] p-3">
                <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-[var(--ink2)]">
                  <Bot size={13} /> 系统建议
                </div>
                <p className="whitespace-pre-wrap text-sm leading-6 text-ink-2">
                  {trace.ai_suggestion}
                </p>
              </div>
              <div className="rounded-md border border-[var(--ok)] bg-[var(--ok1)] p-3">
                <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-[var(--ok2)]">
                  <UserCheck size={13} /> 律师修改
                </div>
                <p className="whitespace-pre-wrap text-sm leading-6 text-ink-2">
                  {trace.human_revision}
                </p>
                {trace.revision_reason && (
                  <p className="mt-2 border-t border-[var(--ok)] pt-2 text-xs text-ink-3">
                    修改原因：{trace.revision_reason}
                  </p>
                )}
              </div>
            </div>
          ) : (
            <>
              {trace.ai_suggestion ? (
                <div className="rounded-md border border-[var(--line2)] bg-[var(--sunk)] p-3">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-[var(--ink2)]">
                    <Bot size={13} /> 系统建议
                  </div>
                  <p className="whitespace-pre-wrap text-sm leading-6 text-ink-2">
                    {trace.ai_suggestion}
                  </p>
                </div>
              ) : trace.human_revision ? (
                <div className="rounded-md border border-[var(--ok)] bg-[var(--ok1)] p-3">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-[var(--ok)]">
                    <UserCheck size={13} /> 律师操作
                  </div>
                  <p className="whitespace-pre-wrap text-sm leading-6 text-ink-2">
                    {trace.human_revision}
                  </p>
                </div>
              ) : null}
              {trace.revision_reason && (
                <p className="mt-2 text-xs text-ink-3">
                  原因：{trace.revision_reason}
                </p>
              )}
            </>
          )}
        </article>
      ))}
    </div>
  );
}
