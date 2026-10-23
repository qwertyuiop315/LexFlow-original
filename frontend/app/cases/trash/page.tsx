"use client";

import Link from "next/link";
import { RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type CaseItem } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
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
    <div className="space-y-6">
      <PageHeading  title="回收站"  action={<Link href="/cases" className="button-secondary">返回案件</Link>} />
      {loading && <LoadingState label="正在读取回收站" />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}
      {!loading && !error && !cases.length && <div className="empty-state">回收站为空。</div>}
      {!loading && !error && cases.length > 0 && <div className="work-queue"><table className="w-full table-fixed"><thead><tr><th className="w-[45%]">案件</th><th>类型</th><th>删除时间</th><th className="w-40">操作</th></tr></thead><tbody>{cases.map((item) => <tr key={item.id}><td><div className="truncate font-medium text-ink">{item.title}</div><div className="truncate text-xs text-slate-500">案件 {item.id} · {item.case_type}</div></td><td className="text-sm text-slate-600">{item.case_type}</td><td className="text-sm text-slate-500">{item.deleted_at ? new Date(item.deleted_at).toLocaleString("zh-CN") : "—"}</td><td><div className="flex gap-2"><button type="button" className="button-secondary h-8 px-2" onClick={() => void restore(item)}><RotateCcw size={14} />恢复</button><button type="button" className="button-ghost h-8 w-8 p-0 text-[var(--danger)]" title="永久删除" aria-label={`永久删除 ${item.title}`} onClick={() => void permanentlyDelete(item)}><Trash2 size={14} /></button></div></td></tr>)}</tbody></table></div>}
    </div>
  );
}
