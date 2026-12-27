"use client";

import type { ReactNode } from "react";
import { CircleAlert } from "lucide-react";
import { Title, Trio } from "@/components/ui/Display";
import { plainError } from "@/lib/api";
import {
  formatEntityCode,
  normalizeProductStatus,
  productStatusMeta,
  type EntityKind,
  type ProductStatus,
} from "@/lib/ui-config";

export function EntityCode({ kind, id, className = "" }: { kind: EntityKind; id: number | string; className?: string }) {
  return <span className={`entity-code ${className}`}>{formatEntityCode(kind, id)}</span>;
}

export function ReasoningStatusBadge({ status, label }: { status: ProductStatus | string; label?: string }) {
  const normalized = status in productStatusMeta ? status as ProductStatus : normalizeProductStatus(status) || "unavailable";
  const meta = productStatusMeta[normalized];
  return <span className={`status-badge ${meta.className}`}>{label || meta.label}</span>;
}

export function PageHeading({ title, action }: { title?: string; action?: ReactNode }) {
  return <header className="page-heading">
    {title && <Title>{title}</Title>}
    {action && <div className="acts">{action}</div>}
  </header>;
}

export function LoadingState({ label = "正在读取案件数据" }: { label?: string }) {
  return <div className="feedback-state" role="status"><Trio small /><span>{label}</span></div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="feedback-state is-error" role="alert"><CircleAlert /><span className="flex-1">{plainError(message)}</span>
    {onRetry && <button type="button" className="btn sm" onClick={onRetry}>重新加载</button>}
  </div>;
}

export function EmptyReasoningState({ title, action }: { title: string; action?: ReactNode }) {
  return <div className="empty-state"><Trio quiet /><strong>{title}</strong>{action}</div>;
}
