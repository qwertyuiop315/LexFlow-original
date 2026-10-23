"use client";

import { useState } from "react";
import { Check, Gavel, X } from "lucide-react";
import { operationId, type CaseIssue, type CaseWorkspace, type WorkUnit } from "@/lib/api";
import { getWorkflowStepConfig, isReviewedIssueStatus } from "@/lib/workflow-config";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { EmptyState, PanelHeading, StatusBadge, WorkflowStageActions } from "./shared";
import { VersionChip, WorkspaceCard } from "./primitives";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

function IssueCard({ issue, busy, onAdopt, onModify, onDelete }: { issue: CaseIssue; busy: boolean; onAdopt: () => void; onModify: () => void; onDelete: () => void }) {
  const confirmed = isReviewedIssueStatus(issue.status);
  return (
    <article className={`workspace-card ${confirmed ? "border-[var(--mint-border)]" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <EntityCode kind="issue" id={issue.id} />
            <h3 className="font-semibold text-ink">{issue.title}</h3>
            <span className="text-xs text-slate-500">{issue.issue_type || "法律争点"}</span>
            <StatusBadge status={issue.status} />
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-600">{issue.description}</p>
          {issue.analysis_hint && (
            <div className="mt-2 rounded-md bg-[var(--ai-50)] px-3 py-2">
              <p className="text-xs text-[var(--ai-600)]">分析提示：{issue.analysis_hint}</p>
            </div>
          )}
          {issue.related_facts?.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              <span className="text-xs text-slate-500">关联事实：</span>
              {issue.related_facts.slice(0, 5).map((f, i) => (
                <span key={i} className="rounded-full bg-[var(--surface-subtle)] px-2 py-0.5 text-xs text-slate-600">{f}</span>
              ))}
            </div>
          )}
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <VersionChip label="争点版本" value={issue.issue_version > 0 ? `V${issue.issue_version}` : "未发布"} />
            {issue.elements?.length > 0 && <span>要件：{issue.elements.slice(0, 3).join("、")}</span>}
          </div>
        </div>
      </div>

      {!confirmed && (
        <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
          <button className="button-primary" disabled={busy} onClick={onAdopt}>
            <Check size={15} />采用
          </button>
          <button className="button-secondary" disabled={busy} onClick={onModify}>
            ✎ 修改
          </button>
          <button className="button-secondary" disabled={busy} onClick={onDelete}>
            <X size={14} />删除
          </button>
        </div>
      )}
    </article>
  );
}

export function IssueReviewPanel({ caseId, workspace, busy, request, onAdvance }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance: () => void }) {
  const step = getWorkflowStepConfig("issue_review");
  const [editing, setEditing] = useState<CaseIssue | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [addTitle, setAddTitle] = useState("");
  const [addDesc, setAddDesc] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const issueUnit = workspace.work_units.find((unit) => unit.code === "issue_identification") as WorkUnit | undefined;
  const issueOutputs = workspace.ai_outputs.filter((o) => o.output_type === "issue_identification").sort((a, b) => b.version - a.version);
  const isRunning = issueUnit?.status === "运行中";

  const confirmed = workspace.issues.filter((i) => isReviewedIssueStatus(i.status));
  const pending = workspace.issues.filter((i) => !isReviewedIssueStatus(i.status));

  const adopt = (issue: CaseIssue) => request(`/issues/${issue.id}/action`, "POST", {
    action: "确认",
    reason: "人工核验后采用该争点。",
  });
  const modify = (issue: CaseIssue) => {
    if (!editTitle.trim()) return;
    request(`/issues/${issue.id}`, "PATCH", {
      title: editTitle,
      description: editDesc,
      reason: "人工修改争点表述。",
    }).then((ok) => ok && setEditing(null));
  };
  const deleteIssue = (issue: CaseIssue) => request(`/issues/${issue.id}`, "DELETE", {
    action: "删除",
    reason: "经核验该争点不成立，予以排除。",
  });

  async function adoptAndAdvance() {
    const ok = await request(`/cases/${caseId}/issues/adopt`, "POST", {
      operation_id: operationId(`issues-adopt-${caseId}`),
      reason: "律师审阅后采用当前争点版本，并进入法律研究。",
    });
    if (ok) onAdvance();
  }

  return (
    <section className="space-y-5">
      <PanelHeading
        title={step.title}

        action={<WorkflowStageActions
          busy={Boolean(busy)}
          runLabel={isRunning ? "正在梳理争点" : workspace.issues_adopted ? "重新形成新草稿" : (issueUnit?.status === "失败" ? "重新梳理争点" : "开始争点梳理")}
          runDisabled={!issueUnit || isRunning}
          onRun={issueUnit ? () => { void request(`/cases/${caseId}/work-units/${issueUnit.id}/run`); } : undefined}
          confirmLabel="确认争点并进入法律依据"
          confirmedLabel={`已确认争点 V${workspace.case.issue_version}`}
          confirmDisabled={!workspace.issues?.length}
          confirmed={workspace.issues_adopted}
          onConfirm={() => { void adoptAndAdvance(); }}
        />}
      />

      <div className="flex flex-wrap gap-2 text-sm">
        <VersionChip label="正式争点" value={workspace.case.issue_version > 0 ? `V${workspace.case.issue_version}` : "未发布"} tone="court" />
        <span className="status-badge status-confirmed">已确认 {confirmed.length}</span>
        <span className="status-badge status-pending">待确认 {pending.length}</span>
      </div>

      {!workspace.issues.length ? (
        <EmptyState title="尚未形成争点草稿"  />
      ) : (
        <div className="space-y-3">
          {[...confirmed, ...pending].map((issue) => (
            <IssueCard
              key={issue.id}
              issue={issue}
              busy={Boolean(busy)}
              onAdopt={() => void adopt(issue)}
              onModify={() => { setEditing(issue); setEditTitle(issue.title); setEditDesc(issue.description); }}
              onDelete={() => void deleteIssue(issue)}
            />
          ))}
        </div>
      )}

      {/* Edit modal */}
      {editing && (
        <section className="workspace-card">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2"><EntityCode kind="issue" id={editing.id} /><h3 className="font-semibold text-ink">修改争点</h3></div>
            <button title="关闭" onClick={() => setEditing(null)}><X size={18} /></button>
          </div>
          <input className="mt-4 w-full rounded-md border border-line px-3 py-2 text-sm" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} placeholder="争点标题" />
          <textarea className="mt-3 min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} placeholder="争点描述" />
          <button className="button-primary mt-3" onClick={() => void modify(editing)}>保存修改</button>
        </section>
      )}

      {/* Manual add */}
      {!showAdd ? (
        <button type="button" className="flex w-full items-center justify-center gap-2 rounded-md border border-dashed border-line bg-white px-4 py-3 text-sm text-slate-500 hover:border-slate-400 hover:text-ink"
          onClick={() => setShowAdd(true)}>
          <Gavel size={16} className="text-[var(--court)]" />
          手动增加争点
        </button>
      ) : (
        <div className="rounded-md border border-dashed border-line bg-white p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-medium text-ink"><Gavel size={16} />手动增加争点</div>
            <button title="关闭" onClick={() => setShowAdd(false)}><X size={18} /></button>
          </div>
          <div className="mt-3 grid gap-2">
            <input className="rounded-md border border-line px-3 py-2 text-sm" value={addTitle} onChange={(e) => setAddTitle(e.target.value)} placeholder="争点标题" />
            <textarea className="min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm" value={addDesc} onChange={(e) => setAddDesc(e.target.value)} placeholder="争点描述" />
          </div>
          <div className="mt-3 flex gap-2">
            <button className="button-primary" type="button" disabled={Boolean(busy) || !addTitle.trim()}
              onClick={() => request(`/cases/${caseId}/issues`, "POST", {
                title: addTitle,
                description: addDesc,
                issue_type: "一般法律争点",
                reason: "律师根据案件材料手动补充争点。",
              }).then((ok) => { if (ok) { setAddTitle(""); setAddDesc(""); setShowAdd(false); } })}>
              保存争点
            </button>
            <button className="button-secondary" type="button" onClick={() => setShowAdd(false)}>取消</button>
          </div>
        </div>
      )}
    </section>
  );
}
