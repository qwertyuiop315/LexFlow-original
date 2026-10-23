"use client";

import { useEffect, useState } from "react";
import { Trash2, X } from "lucide-react";
import { api, type CaseItem } from "@/lib/api";
import { CaseManagementPanel } from "@/components/CaseManagementPanel";
import { useConfirmation } from "@/components/ConfirmationProvider";

export function CaseInfoDrawer({
  open,
  caseItem,
  onClose,
  onUpdated,
  onDeleted,
}: {
  open: boolean;
  caseItem: CaseItem;
  onClose: () => void;
  onUpdated: () => Promise<void>;
  onDeleted?: () => void;
}) {
  const [lifecycleError, setLifecycleError] = useState("");
  const confirmAction = useConfirmation();

  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [onClose, open]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="案件管理信息">
      <button className="absolute inset-0 bg-slate-950/25" aria-label="关闭案件信息" onClick={onClose} />
      <aside className="absolute inset-y-0 right-0 w-full max-w-3xl overflow-y-auto border-l border-line bg-[var(--surface-subtle)] p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-ink">案件信息</h2>

          </div>
          <button type="button" className="button-secondary h-9 w-9 p-0" title="关闭" onClick={onClose}><X size={17} /></button>
        </div>
        <dl className="mb-4 grid gap-3 rounded-md border border-line bg-white p-4 sm:grid-cols-3">
          <CaseMeta label="申请人" value={caseItem.claimant} />
          <CaseMeta label="被申请人" value={caseItem.employer} />
          <CaseMeta label="争议金额" value={caseItem.claim_amount} />
          <CaseMeta label="承办人" value={caseItem.handler} />
          <CaseMeta label="案件阶段" value={caseItem.stage} />
          <CaseMeta label="下一步行动" value={caseItem.next_action} />
        </dl>
        <section className="mb-4 rounded-md border border-line bg-white p-4">
          <h3 className="text-sm font-semibold text-ink">版本链</h3>
          <div className="mt-3 grid gap-2 sm:grid-cols-3">
            <CaseMeta label="材料" value={versionLabel(caseItem.material_version)} />
            <CaseMeta label="事实" value={versionLabel(caseItem.fact_version)} />
            <CaseMeta label="争点" value={versionLabel(caseItem.issue_version)} />
            <CaseMeta label="分析" value={versionLabel(caseItem.analysis_version)} />
            <CaseMeta label="报告" value={versionLabel(caseItem.report_version)} />
            <CaseMeta label="案件类型" value={caseItem.case_type} />
          </div>
        </section>
        <CaseManagementPanel caseItem={caseItem} onUpdated={onUpdated} />
        <section className="mt-5 rounded-md border border-rose-200 bg-rose-50 p-4">
          <h3 className="text-sm font-semibold text-rose-800">案件生命周期</h3>
          <p className="mt-1 text-xs leading-5 text-rose-700">删除会将案件移入回收站，不会立即清理版本或原始材料。永久删除请在回收站中操作。</p>
          {lifecycleError && <p role="alert" className="mt-2 text-xs font-medium text-rose-800">{lifecycleError}</p>}
          <button
            type="button"
            className="button-secondary mt-3 border-rose-300 text-rose-700"
            onClick={async () => {
              const confirmed = await confirmAction({
                title: "将案件移入回收站？",
                description: `“${caseItem.title}”将从当前工作区移除，但不会立即清理版本或原始材料，可从回收站恢复。`,
                confirmLabel: "移入回收站",
                tone: "destructive",
              });
              if (!confirmed) return;
              setLifecycleError("");
              try {
                await api(`/cases/${caseItem.id}`, { method: "DELETE" });
                onDeleted?.();
              } catch {
                setLifecycleError("案件未能移入回收站，请检查后端服务状态后重试。");
              }
            }}
          >
            <Trash2 size={15} />移入回收站
          </button>
        </section>
      </aside>
    </div>
  );
}

function versionLabel(value: number) {
  return value > 0 ? `V${value}` : "未发布";
}

function CaseMeta({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="mt-1 break-words text-sm font-medium text-ink">{value || "未填写"}</dd>
    </div>
  );
}
