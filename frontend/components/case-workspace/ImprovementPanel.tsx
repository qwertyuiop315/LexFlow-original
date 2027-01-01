"use client";

import { useState } from "react";
import { api, apiErrorMessage, type CaseFact } from "@/lib/api";

const reasons = {
  incorrect_fact: "事实有误",
  missing_evidence: "依据不足或有遗漏",
  wrong_source: "来源定位不准",
  evidence_changed: "证据已变更",
  wording: "仅调整表述",
  uncertain: "暂不确定",
};

type Overview = {
  case_id: number;
  enabled: boolean;
  revision: string;
  items: { fact_id: number; reason: keyof typeof reasons }[];
};

type Props = { caseId: number; fact?: CaseFact };

export function ImprovementPanel({ caseId, fact }: Props) {
  return <CaseFeedback key={caseId} caseId={caseId} fact={fact} />;
}

function CaseFeedback({ caseId, fact }: Props) {
  const [state, setState] = useState<Overview | null>(null);
  const [checked, setChecked] = useState(false);
  const [revoking, setRevoking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const reviewed = fact?.case_id === caseId && ["已确认", "已驳回"].includes(fact.status);
  const current = state?.items.find((item) => item.fact_id === fact?.id)?.reason;

  async function load(path = "", body?: object, message = "") {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const data = await api<Overview>(`/cases/${caseId}/improvement${path}`,
        body ? { method: "POST", body: JSON.stringify(body) } : undefined);
      if (data.case_id !== caseId) throw new Error("请刷新当前案件。");
      setState(data);
      setNotice(message);
    } catch (problem) {
      setState(null);
      setError(apiErrorMessage(problem, "无法确认本案反馈状态，请重新读取。"));
    } finally {
      setBusy(false);
      setChecked(false);
      setRevoking(false);
    }
  }

  function consent(enabled: boolean) {
    if (!state || (enabled ? !checked : !revoking)) return;
    void load("/consent", {
      enabled, revision: state.revision, confirmed: true, scope: "case_fact_feedback",
    }, enabled ? "本案反馈已开启。" : "已撤回授权并清除本案反馈。");
  }

  return <details className="fold" onToggle={(event) => {
    if (event.currentTarget.open) void load();
    else { setChecked(false); setRevoking(false); }
  }}>
    <summary>本案纠错反馈{state && (state.enabled ? " · 已开启" : " · 已关闭")}</summary>
    <div className="stage-sec">
      <p>自愿参与。仅在本案数据库记录所选事实的编号、版本、时间和纠错分类。反馈不复制正文，不用于跨案共享、模型训练或外发。</p>
      {error && <div role="alert">{error} <button type="button" className="btn sm" disabled={busy} onClick={() => void load()}>重新读取</button></div>}
      <p role="status">{busy ? "正在核对反馈状态…" : notice}</p>
      {state && (!state.enabled ? <>
        <label><input type="checkbox" checked={checked} disabled={busy} onChange={(event) => setChecked(event.target.checked)} /> 我同意仅在本案记录纠错反馈</label>
        <div><button type="button" className="btn sm" disabled={!checked || busy} onClick={() => consent(true)}>开启本案反馈</button></div>
      </> : <>
        <p>当前版本已记录 {state.items.length} 条。每条事实只保留最后一次分类。</p>
        {reviewed && fact ? <div key={`${fact.id}-${fact.updated_at}-${current}`} className="stage-form">
          <FeedbackEditor fact={fact} current={current} busy={busy} onSave={(reason) => void load("/feedback", {
            revision: state.revision, fact_id: fact.id, fact_version: fact.fact_version,
            material_version: fact.material_version, fact_updated_at: fact.updated_at, reason,
          }, `事实 #${fact.id} 的反馈已保存。`)} />
        </div> : <p>请先确认、修改或驳回事实，再选中该条事实提交反馈。</p>}
        {revoking ? <>
          <p>撤回后将清除本案所有纠错分类，包括历史版本。事实、复核记录及文书均会保留。</p>
          <div><button type="button" className="btn sm" disabled={busy} onClick={() => consent(false)}>确认撤回并清除</button>
            <button type="button" className="btn quiet sm" disabled={busy} onClick={() => setRevoking(false)}>取消撤回</button></div>
        </> : <div><button className="btn quiet sm" type="button" disabled={busy} onClick={() => setRevoking(true)}>撤回授权并清除反馈</button></div>}
      </>)}
    </div>
  </details>;
}

function FeedbackEditor({ fact, current, busy, onSave }: {
  fact: CaseFact; current?: string; busy: boolean; onSave: (reason: string) => void;
}) {
  const [reason, setReason] = useState(current ?? "");
  return <>
    <label className="field"><span>事实 #{fact.id} · 纠错原因</span>
      <select value={reason} disabled={busy} onChange={(event) => setReason(event.target.value)}>
        <option value="">选择分类</option>
        {Object.entries(reasons).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
      </select>
    </label>
    <div><button className="btn sm" type="button" disabled={!reason || reason === current || busy} onClick={() => onSave(reason)}>保存反馈</button></div>
  </>;
}
export default ImprovementPanel;
