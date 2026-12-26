"use client";

import { useEffect, useRef, useState } from "react";
import { Trash2, X } from "lucide-react";
import { api, type CaseItem } from "@/lib/api";
import { CaseManagementPanel } from "@/components/CaseManagementPanel";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Facts } from "@/components/case-workspace/StepBoard";

const version = (value: number) => value > 0 ? `V${value}` : "未发布";

export function CaseInfoDrawer({ open, caseItem, onClose, onUpdated, onDeleted }: {
  open: boolean;
  caseItem: CaseItem;
  onClose: () => void;
  onUpdated: () => Promise<void>;
  onDeleted?: () => void;
}) {
  const [lifecycleError, setLifecycleError] = useState("");
  const confirmAction = useConfirmation();
  const close = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    close.current?.focus();
    // 确认对话框叠在上面时，Esc 只关对话框
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !document.querySelector('[role="alertdialog"]')) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  async function remove() {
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
  }

  return <div className="info-layer" role="dialog" aria-modal="true" aria-label="案件信息">
    <button type="button" className="scrim" aria-label="关闭案件信息" tabIndex={-1} onClick={onClose} />
    <aside className="info">
      <header><h2>案件信息</h2><button ref={close} type="button" className="x" aria-label="关闭案件信息" onClick={onClose}><X /></button></header>
      <div className="info-sheet">
        <div className="card"><Facts columns={2} items={[
          ["申请人", caseItem.claimant], ["被申请人", caseItem.employer], ["争议金额", caseItem.claim_amount],
          ["承办人", caseItem.handler], ["案件阶段", caseItem.stage], ["案件类型", caseItem.case_type], ["下一步行动", caseItem.next_action],
        ]} /></div>
        <div className="block-ok"><Facts columns={2} items={[
          ["材料", version(caseItem.material_version)], ["事实", version(caseItem.fact_version)], ["争点", version(caseItem.issue_version)],
          ["分析", version(caseItem.analysis_version)], ["意见书", version(caseItem.report_version)],
        ]} /></div>
      </div>
      <CaseManagementPanel caseItem={caseItem} onUpdated={onUpdated} />
      <section className="info-end">
        <div><strong>移入回收站</strong><p>不会立即清理版本或原始材料。永久删除请在回收站中操作。</p>{lifecycleError && <p role="alert"><strong>{lifecycleError}</strong></p>}</div>
        <button type="button" className="button-danger" onClick={() => void remove()}><Trash2 />移入回收站</button>
      </section>
    </aside>
  </div>;
}
