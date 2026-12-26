"use client";

import { useState } from "react";
import { Check, Pencil, Plus, Save, Trash2 } from "lucide-react";
import { operationId, type CaseIssue, type CaseWorkspace, type WorkUnit } from "@/lib/api";
import { isReviewedIssueStatus } from "@/lib/workflow-config";
import { Nil, Pip } from "@/components/ui/Display";
import { EntityCode } from "@/components/ui/ReasoningUI";
import { nextPending, recordTone, StatusBadge } from "./shared";
import { Cells, StageFoot, StageHead, StepActions, StepBoard } from "./StepBoard";

type Request = (path: string, method?: string, body?: unknown) => Promise<boolean>;

export function IssueReviewPanel({ caseId, workspace, busy, request, onAdvance }: { caseId: number; workspace: CaseWorkspace; busy: string; request: Request; onAdvance: () => void }) {
  const [activeId, setActiveId] = useState<number | null>(null);
  const [mode, setMode] = useState<"read" | "edit" | "add">("read");
  const [draft, setDraft] = useState({ title: "", description: "" });

  const issueUnit = workspace.work_units.find((unit) => unit.code === "issue_identification") as WorkUnit | undefined;
  const isRunning = issueUnit?.status === "运行中";

  const confirmed = workspace.issues.filter((i) => isReviewedIssueStatus(i.status));
  const pending = workspace.issues.filter((i) => !isReviewedIssueStatus(i.status));
  const ordered = [...pending, ...confirmed];
  const issue = ordered.find((item) => item.id === activeId) || ordered[0];
  const at = ordered.indexOf(issue);
  const reviewed = Boolean(issue && isReviewedIssueStatus(issue.status));

  function show(id: number) { setActiveId(id); setMode("read"); }
  const following = (id: number) => nextPending(ordered, id, (item) => !isReviewedIssueStatus(item.status));

  async function adopt(item: CaseIssue) {
    const next = following(item.id);
    setActiveId(item.id);
    const ok = await request(`/issues/${item.id}/action`, "POST", {
      action: "确认",
      reason: "人工核验后采用该争点。",
    });
    if (ok && next) setActiveId(next);
  }
  async function modify(item: CaseIssue) {
    if (!draft.title.trim()) return;
    const ok = await request(`/issues/${item.id}`, "PATCH", {
      title: draft.title,
      description: draft.description,
      reason: "人工修改争点表述。",
    });
    if (ok) setMode("read");
  }
  async function deleteIssue(item: CaseIssue) {
    const next = following(item.id);
    const ok = await request(`/issues/${item.id}`, "DELETE", {
      action: "删除",
      reason: "经核验该争点不成立，予以排除。",
    });
    if (ok) setActiveId(next);
  }
  async function add() {
    const ok = await request(`/cases/${caseId}/issues`, "POST", {
      title: draft.title,
      description: draft.description,
      issue_type: "一般法律争点",
      reason: "律师根据案件材料手动补充争点。",
    });
    if (ok) setMode("read");
  }

  async function adoptAndAdvance() {
    const ok = await request(`/cases/${caseId}/issues/adopt`, "POST", {
      operation_id: operationId(`issues-adopt-${caseId}`),
      reason: "律师审阅后采用当前争点版本，并进入法律研究。",
    });
    if (ok) onAdvance();
  }

  const failed = issueUnit?.status === "失败" && !ordered.length;
  const editor = <div className="stage-form">
    <label className="field"><span>争点标题</span><input autoFocus value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
    <label className="field"><span>争点描述</span><textarea value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>
  </div>;

  return (
    <StepBoard
      tone={failed ? "miss" : workspace.issues_adopted ? "ok" : ordered.length ? "near" : "none"}
      count={ordered.length ? (pending.length || confirmed.length) : undefined}
      unit={failed ? "争点梳理失败" : !ordered.length ? (isRunning ? "正在梳理争点" : "尚无争点草稿") : pending.length ? "个争点待确认" : "个争点已确认"}
      listLabel="争点清单"
      items={ordered.map((item) => ({ key: item.id, tone: recordTone(item.status), kicker: item.issue_type || "法律争点", title: item.title }))}
      activeKey={mode === "add" ? null : issue?.id}
      onSelect={(key) => show(Number(key))}
      top={ordered.length ? <Cells label="已确认争点" done={confirmed.length} total={ordered.length} /> : undefined}
      foot={<>
        <StepActions
          busy={Boolean(busy)}
          runLabel={isRunning ? "正在梳理争点" : workspace.issues_adopted ? "重新形成新草稿" : (issueUnit?.status === "失败" ? "重新梳理争点" : "开始争点梳理")}
          runDisabled={!issueUnit || isRunning}
          onRun={issueUnit ? () => { void request(`/cases/${caseId}/work-units/${issueUnit.id}/run`); } : undefined}
          confirmLabel={workspace.case.workflow_mode === "ai_case" ? "确认争点并进入法律依据" : "确认争点并进入分析意见"}
          confirmedLabel={`已确认争点 V${workspace.case.issue_version}`}
          confirmDisabled={!workspace.issues?.length}
          confirmed={workspace.issues_adopted}
          onConfirm={() => { void adoptAndAdvance(); }}
        />
        <button className="btn glass" type="button" disabled={mode === "add"} onClick={() => { setDraft({ title: "", description: "" }); setMode("add"); }}><Plus />手动增加争点</button>
      </>}
    >
      {mode === "add" ? <div className="turn" key="add">
        <StageHead title="手动增加争点" />
        {editor}
        <StageFoot>
          <button className="button-primary" type="button" disabled={Boolean(busy) || !draft.title.trim()} onClick={() => void add()}><Save />保存争点</button>
          <button className="btn quiet" type="button" onClick={() => setMode("read")}>取消</button>
        </StageFoot>
      </div> : !issue ? <Nil title={isRunning ? "正在根据已确认的事实梳理争点" : "尚未形成争点草稿"} /> : <div className="turn" key={issue.id}>
        <StageHead
          kicker={<><EntityCode kind="issue" id={issue.id} />{issue.issue_type || "法律争点"}<span>{issue.issue_version > 0 ? `争点 V${issue.issue_version}` : "未发布"}</span></>}
          title={mode === "edit" ? "修改争点" : issue.title}
          side={<StatusBadge status={issue.status} />}
        />
        {mode === "edit" ? editor : <div className="stage-cols">
          <div className="stage-sec">
            <p className="stage-lead">{issue.description || "尚无争点描述。"}</p>
            {issue.elements?.length > 0 && <div className="stage-sec"><h4>要件</h4><div className="stage-chips">{issue.elements.map((element, index) => <span className="chip" key={index}>{element}</span>)}</div></div>}
            {issue.related_facts?.length > 0 && <div className="stage-sec"><h4>关联事实</h4><ul className="stage-lines">{issue.related_facts.map((fact, index) => <li key={index}><Pip tone="ok" /><span>{fact}</span></li>)}</ul></div>}
          </div>
          {issue.analysis_hint && <aside className="note"><h3>分析提示</h3><p>{issue.analysis_hint}</p></aside>}
        </div>}
        <StageFoot index={at} total={ordered.length} onTurn={(index) => show(ordered[index].id)}>
          {mode === "edit" ? <>
            <button className="button-primary" type="button" disabled={Boolean(busy) || !draft.title.trim()} onClick={() => void modify(issue)}><Save />保存修改</button>
            <button className="btn quiet" type="button" onClick={() => setMode("read")}>取消</button>
          </> : !reviewed && <>
            <button className="button-primary" type="button" disabled={Boolean(busy)} onClick={() => void adopt(issue)}><Check />采用</button>
            <button className="btn" type="button" disabled={Boolean(busy)} onClick={() => { setDraft({ title: issue.title, description: issue.description }); setMode("edit"); }}><Pencil />修改</button>
            <button className="btn quiet" type="button" disabled={Boolean(busy)} onClick={() => void deleteIssue(issue)}><Trash2 />删除</button>
          </>}
        </StageFoot>
      </div>}
    </StepBoard>
  );
}
