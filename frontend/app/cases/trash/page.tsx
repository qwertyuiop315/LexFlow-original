"use client";

import Link from "next/link";
import { ArrowLeft, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type CaseItem } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Nil } from "@/components/ui/Display";
import { formatEntityCode } from "@/lib/ui-config";
import { ErrorState, LoadingState, PageHeading } from "@/components/ui/ReasoningUI";

export default function CaseTrashPage() {
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const confirmAction = useConfirmation();

  async function load() {
    setLoading(true);
    try {
      setCases(await api<CaseItem[]>("/cases/trash"));
      setError("");
    } catch {
      setError("回收站暂时无法读取，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  async function restore(item: CaseItem) {
    const confirmed = await confirmAction({
      title: "恢复案件工作区？",
      description: `“${item.title}”将重新出现在案件列表中，并保留删除前的材料、版本和审计记录。`,
      confirmLabel: "恢复案件",
    });
    if (!confirmed) return;
    try {
      await api(`/cases/${item.id}/restore`, { method: "POST" });
      await load();
    } catch {
      setError("案件恢复失败，请检查案件状态或后端服务后重试。");
    }
  }

  async function permanentlyDelete(item: CaseItem) {
    const confirmed = await confirmAction({
      title: "永久删除案件？",
      description: "此操作不可恢复，将清理案件版本、原始材料和关联记录。请仅在已完成必要归档后继续。",
      confirmLabel: "永久删除",
      tone: "destructive",
      requiredText: item.title,
      requiredTextLabel: `请输入完整案件标题“${item.title}”`,
    });
    if (!confirmed) return;
    try {
      await api(`/cases/${item.id}/permanent`, {
        method: "DELETE",
        body: JSON.stringify({ confirmation_title: item.title, operation_id: `case-delete-${item.id}-${Date.now()}` }),
      });
      await load();
    } catch {
      setError("永久删除失败，案件仍保留在回收站中。请检查确认标题或后端服务后重试。");
    }
  }

  return (
    <div>
      <PageHeading title={cases.length ? `回收站里有 ${cases.length} 件案件` : "回收站"} action={<Link href="/cases" className="button-secondary"><ArrowLeft />返回案件</Link>} />
      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void load()} /></div>}
      {loading ? <LoadingState label="正在读取回收站" /> : !cases.length && !error ? <Nil title="回收站是空的" /> : cases.length > 0 && <div className="sheetbox">
        <table className="min-w-[46rem]">
          <thead><tr><th>案件</th><th>类型</th><th>删除时间</th><th><span className="sr-only">操作</span></th></tr></thead>
          <tbody>{cases.map((item) => <tr key={item.id}>
            <td><b>{item.title}</b><small className="block text-sm text-ink-3">{formatEntityCode("case", item.id)}{item.case_no && ` · ${item.case_no}`}</small></td>
            <td>{item.case_type}</td>
            <td>{item.deleted_at ? new Date(item.deleted_at).toLocaleString("zh-CN", { dateStyle: "short", timeStyle: "short" }) : "—"}</td>
            <td><div className="flex justify-end gap-2">
              <button type="button" className="btn sm" onClick={() => void restore(item)}><RotateCcw />恢复</button>
              <button type="button" className="x" title="永久删除" aria-label={`永久删除 ${item.title}`} onClick={() => void permanentlyDelete(item)}><Trash2 /></button>
            </div></td>
          </tr>)}</tbody>
        </table>
      </div>}
    </div>
  );
}
