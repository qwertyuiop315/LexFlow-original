"use client";

import Link from "next/link";
import { Briefcase, FileText, Inbox, ScanSearch, Plus, ArrowUpRight, ArrowRight } from "lucide-react";
import type { CaseItem } from "@/lib/api";

export type PendingCaseRow = {
  id: number;
  title: string;
  stage: string;
  pending: number;
};

export function CaseProgressDashboard({
  cases,
  pending,
  loading,
}: {
  cases: CaseItem[];
  pending: PendingCaseRow[];
  loading: boolean;
}) {
  const activeCases = cases.filter((c) => !c.deleted_at && c.status !== "归档").length;
  const pendingReview = cases.filter((c) => c.status === "待复核" || c.status === "进行中").length;
  const draftDocs = cases.filter((c) => c.report_version === 0 && !c.deleted_at).length;

  return (
    <div className="case-progress-dashboard">
      <div className="cpd-metrics">
        <Link href="/cases" className="cpd-metric-card">
          <Briefcase size={18} />
          <div>
            <strong>{loading ? "—" : activeCases}</strong>
            <span>进行中案件</span>
          </div>
          <ArrowUpRight size={14} className="cpd-metric-go" />
        </Link>
        <Link href="/cases" className="cpd-metric-card">
          <ScanSearch size={18} />
          <div>
            <strong>{loading ? "—" : pendingReview}</strong>
            <span>待复核检测</span>
          </div>
          <ArrowUpRight size={14} className="cpd-metric-go" />
        </Link>
        <Link href="/cases" className="cpd-metric-card">
          <FileText size={18} />
          <div>
            <strong>{loading ? "—" : draftDocs}</strong>
            <span>草稿文书</span>
          </div>
          <ArrowUpRight size={14} className="cpd-metric-go" />
        </Link>
      </div>

      <div className="cpd-bottom">
        <div className="cpd-pending">
          <header>
            <Inbox size={14} />
            <h3>待处理案件</h3>
          </header>
          {loading ? (
            <p className="cpd-empty">正在读取案件进度…</p>
          ) : pending.length === 0 ? (
            <p className="cpd-empty">当前没有待处理案件</p>
          ) : (
            <ul className="cpd-pending-list">
              {pending.slice(0, 6).map((row) => (
                <li key={row.id}>
                  <Link href={`/cases/${row.id}`}>
                    <span className="cpd-pending-title">{row.title}</span>
                    <span className="cpd-pending-meta">
                      <span className="cpd-pending-stage">{row.stage}</span>
                      {row.pending > 0 && <span className="cpd-pending-count">{row.pending} 项待确认</span>}
                    </span>
                    <ArrowRight size={13} className="cpd-pending-go" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="cpd-actions">
          <header><h3>快速操作</h3></header>
          <Link href="/cases/new" className="cpd-action-btn">
            <Plus size={14} />
            新建案件
          </Link>
          <Link href="/aigc" className="cpd-action-btn">
            <ScanSearch size={14} />
            AI 检测
          </Link>
          <Link href="/cases" className="cpd-action-btn">
            <ArrowUpRight size={14} />
            全部案件
          </Link>
        </div>
      </div>
    </div>
  );
}
