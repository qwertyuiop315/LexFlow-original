"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { api, apiErrorMessage, type Evidence } from "@/lib/api";
import type { Tone } from "@/lib/tone";
import { Nil, Pip } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";

interface ProofChainItem { fact_id: number; fact_category: string; fact_text: string; supporting_evidence: Array<{ evidence_id: number; evidence_name: string; strength: string; fact_to_prove: string }>; evidence_count: number; strong_evidence_count: number; linked_issues: Array<{ issue_id: number; issue_title: string }>; }

const strengthMeta: Record<string, { label: string; tone: Tone }> = {
  high: { label: "强", tone: "ok" },
  medium: { label: "中", tone: "near" },
  low: { label: "弱", tone: "miss" },
  weak: { label: "弱", tone: "miss" },
};
const LEVELS = [{ value: "high", label: "强" }, { value: "medium", label: "中" }, { value: "low", label: "弱" }] as const;

type Direction = "none" | "supports" | "refutes" | "pending";
const directions: Record<Direction, string> = {
  none: "未关联", supports: "支持", refutes: "反向", pending: "待核实",
};
type Draft = { direction: Direction; note: string };
type Position = Draft & { evidence_id: number; basis: string; stale: boolean };
type Match = Draft & { artifact_id: number; name: string; card_id?: "S28"; scope?: string };
type EvidenceGap = {
  issue_id: number; issue_title: string;
  supports: number; refutes: number; pending: number;
  missing_evidence: string[]; suggestion: string;
  positions: Position[]; matches: Match[];
};
type Snapshot = { evidences: Evidence[]; gaps: EvidenceGap[]; chain: ProofChainItem[] };

function Positions({caseId, issue}: {caseId: number; issue: EvidenceGap}) {
  return <section className="stage-sec" aria-label="已保存的争点关联">
    <h4>{issue.issue_title}</h4>
    <Link className="btn sm" href={"/counsel?case="+caseId+"&issue="+issue.issue_id}>研究该争点的法条与案例</Link>
    <div className="dossier-bar">
      <span><Pip tone="ok"/> 支持 {issue.supports}</span>
      <span><Pip tone="miss"/> 反向 {issue.refutes}</span>
      <span><Pip tone="near"/> 待核实 {issue.pending}</span>
    </div>
    <p>{issue.suggestion}</p>
    {!!issue.missing_evidence.length && <p className="sub">建议核对 · {issue.missing_evidence.join("、")}</p>}
    {!!issue.matches.length && <>
      <strong>已复核的区间与版本演变</strong>
      <ul className="dossier-grid">{issue.matches.map(match =>
        <li key={match.artifact_id} className="dossier-tile" style={{overflowWrap:"anywhere"}}>
          <span>{directions[match.direction]} · {match.name}</span>
          {match.scope && <small>{match.scope}</small>}
          {match.note && <small>{match.note}</small>}
          {match.card_id==="S28" ?
            <Link className="btn sm" href={`/software-comparison?case=${caseId}&history=${match.artifact_id}`}>查看版本演变与复核记录</Link> :
            <Link className="btn sm" href={`/software-comparison?case=${caseId}&match=${match.artifact_id}`}>查看区间与复核记录</Link>}
        </li>
      )}</ul>
    </>}
  </section>;
}

export function EvidenceManager({ caseId }: { caseId: number }) {
  // A different case must never render the prior case's data or unsaved annotations.
  return <EvidencePanel key={caseId} caseId={caseId}/>;
}

function EvidencePanel({caseId}: {caseId:number}) {
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [view, setView] = useState<"list" | "chain">("list");
  const [selected, setSelected] = useState<number>();
  const [changes, setChanges] = useState<Record<string,Draft>>({});
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const [readError, setReadError] = useState("");
  const [reload, setReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const confirm = useConfirmation();

  function refresh() {
    setLoading(true);
    setReadError("");
    setProblem("");
    setReload(n=>n+1);
  }

  useEffect(()=>{
    const controller = new AbortController();
    const {signal} = controller;
    const base = `/cases/${caseId}`;
    Promise.all([
      api<Evidence[]>(base+"/evidences",{signal}),
      api<EvidenceGap[]>(base+"/evidence-gaps",{signal}),
      api<ProofChainItem[]>(base+"/evidence-proof-chain",{signal}),
    ]).then(([evidences,gaps,chain])=>{
      if (signal.aborted) return;
      const ids = new Set(evidences.map(e=>e.id));
      if (gaps.some(g=>g.positions?.length!==ids.size || !Array.isArray(g.matches)
        || g.positions.some(p=>!ids.has(p.evidence_id)))) {
        throw new Error("清单与争点数据不同步，请重新读取。");
      }
      setSnapshot({evidences,gaps,chain});
    }).catch(error=>{
      if (!signal.aborted) setReadError(apiErrorMessage(error,"无法读取证据、争点关联或事实匹配。"));
    }).finally(()=>{if(!signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[caseId,reload]);

  async function write(key: string, path:string, options:RequestInit, success:string, clearDraft?:string) {
    setBusy(key); setNotice(""); setProblem("");
    try {
      await api(path,options);
      if(clearDraft) setChanges(current=>{
        const next = {...current};
        delete next[clearDraft];
        return next;
      });
      setNotice(success);
      refresh();
    } catch(error) {
      setProblem(apiErrorMessage(error,"保存失败，请确认材料版本后重试。"));
    } finally {setBusy("");}
  }

  async function generate() {
    if (snapshot?.evidences.length && !await confirm({
      title:"重新整理证据清单？", description:"自动整理可能替换原有条目。请核对更新后的材料、方向和备注。",
      confirmLabel:"重新整理",
    })) return;
    void write("generate",`/cases/${caseId}/workflow/run-evidence`,{method:"POST"},"证据清单已更新。");
  }

  if (readError) return <div role="alert" className="ban bad">
    {notice} 证据资料读取失败。{readError}
    <button type="button" className="btn sm" onClick={refresh}>重新读取</button>
  </div>;
  if (!snapshot) return <p role="status">正在读取证据及争点关联…</p>;
  const {evidences,gaps,chain} = snapshot;
  const issue = gaps.find(g=>g.issue_id===selected) ?? gaps[0];
  const positions = new Map(issue?.positions.map(p=>[p.evidence_id,p]));
  const disabled = !!busy || loading;
  const strongCount = evidences.filter(e=>e.strength==="high").length;
  const weakCount = evidences.filter(e=>e.strength==="weak" || e.strength==="low").length;
  const figures: Array<[string, number, Tone]> = [
    ["清单证据",evidences.length,"none"],["强证明力",strongCount,"ok"],["需补强",weakCount,"near"],
    ["待核实关联",gaps.reduce((n,g)=>n+g.pending,0),"near"],
  ];

  function editor(evidence:Evidence, position:Position, gap:EvidenceGap) {
    const {basis,stale} = position;
    // Reuse unsubmitted edits only against exactly the same evidence and issue revision.
    const key = [gap.issue_id,evidence.id,basis].join("-");
    const value = changes[key] ?? position;
    const dirty = stale || value.direction!==position.direction ||
      (value.direction!=="none" && value.note.trim()!==position.note);
    function edit(change:Partial<Draft>) {
      setChanges(previous=>({...previous,[key]:{direction:value.direction,note:value.note,...change}}));
      setNotice("");
    }
    async function save() {
      const remove = value.direction==="none";
      if (remove && !await confirm({title:"解除与此争点的关联？",description:"此条关联的备注也会移除，证据仍留在清单中。",confirmLabel:"解除关联",tone:"destructive"}))return;
      const path = `/cases/${caseId}/evidence-gaps/${gap.issue_id}/${evidence.id}`;
      void write(key,path,{method:"PUT",body:JSON.stringify({basis,direction:value.direction,note:remove?"":value.note.trim()})},
        `${evidence.name} · ${remove?"已解除关联":"已保存为"+directions[value.direction]}`,key);
    }
    return <div className="stage-sec" role="group" aria-label={evidence.name+"的争点关联"}>
      {stale && <p className="text-miss-2">材料或争点已更新，旧关联待核实。请重新核对后保存。</p>}
      <label className="field"><span>关联方向</span>
        <select disabled={disabled} value={value.direction} onChange={e=>edit({direction:e.target.value as Direction})}>
          {Object.entries(directions).map(([id,label])=><option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      {value.direction!=="none" && <label className="field"><span>关联备注</span>
        <textarea disabled={disabled} maxLength={1000} rows={2} placeholder="记录出处、证明范围或待核实内容"
          value={value.note} onChange={e=>edit({note:e.target.value})}/>
      </label>}
      <button type="button" className="btn sm" disabled={disabled || !dirty} onClick={()=>void save()}>
        {busy===key ? "正在保存" : value.direction==="none" && position.direction!=="none" ? "解除关联" : "保存关联"}
      </button>
    </div>;
  }

  return <>
    <dl className="dossier-figs">{figures.map(([label,value,tone])=>
      <div key={label} data-tone={value?tone:"none"}><dd>{value}</dd><dt>{label}</dt></div>
    )}</dl>
    <div className="dossier-bar">
      <Seg small label="查看方式" value={view} onChange={setView} options={[{value:"list",label:"清单"},{value:"chain",label:"证明链"}]}/>
      <button className="btn sm" type="button" disabled={disabled} onClick={()=>void generate()}>
        <RefreshCw className={busy==="generate"?"animate-spin":""}/>{busy==="generate"?"正在整理":"更新证据清单"}
      </button>
    </div>
    {problem && <div role="alert" className="ban bad">{problem}
      <button type="button" className="btn sm" disabled={disabled} onClick={refresh}>重新读取</button>
    </div>}
    {(notice || loading) && <div role="status" className="ban ok">{loading?"正在读取最新关联…":notice}</div>}
    {view==="chain" ? <>
      <p>自动匹配仅提供事实核查线索。请回看原文，逐项判断关联性、反向材料与证明范围。</p>
      {!chain.length ? <Nil title="暂无事实匹配线索"/> :
        <ul className="dossier-grid">{chain.map(item=>
          <li key={item.fact_id} className="dossier-tile">
            <small>{item.fact_category}</small>
            <p>{item.fact_text}</p>
            {item.supporting_evidence.length ? <ul>{item.supporting_evidence.map(evidence=>{
              const meta = strengthMeta[evidence.strength] || strengthMeta.medium;
              return <li key={evidence.evidence_id}><Pip tone={meta.tone} label={`证明力${meta.label}`}/> {evidence.evidence_name}</li>;
            })}</ul> : <p>暂未自动匹配到证据，请人工核对。</p>}
            {item.linked_issues.length>0 && <small>可能相关的争点 · {item.linked_issues.map(i=>i.issue_title).join("、")}</small>}
          </li>
        )}</ul>}
    </> : <>
      {issue ? <>
        <label className="field" style={{minWidth:0}}><span>关联争点</span>
          <select style={{maxWidth:"100%"}} value={issue.issue_id} disabled={disabled}
            onChange={e=>{setSelected(Number(e.target.value));setNotice("");setProblem("");}}>
            {gaps.map(g=><option key={g.issue_id} value={g.issue_id}>{g.issue_title}</option>)}
          </select>
        </label>
        <Positions caseId={caseId} issue={issue}/>
        <p>按争点逐条保存方向与备注。统计只计入已保存关联和复核通过的全仓区间。</p>
      </> : <p>请先确认争点，再为每份证据标记关联方向。</p>}
      {evidences.length ? <ul className="dossier-grid">{evidences.map(item=>{
        const meta = strengthMeta[item.strength] || strengthMeta.medium;
        const position = positions.get(item.id);
        return <li key={item.id} className="dossier-tile" style={{minWidth:0,overflowWrap:"anywhere"}}>
          <strong><Pip tone={meta.tone}/> {item.name}</strong>
          <small>{item.category} · {item.source_document}</small>
          <p>{item.fact_to_prove}</p>
          <Seg small label={`${item.name}的证明力`} value={item.strength==="weak"?"low":item.strength}
            onChange={strength=>void write("strength",`/evidences/${item.id}`,{method:"PATCH",body:JSON.stringify({strength})},"证明力已更新。")}
            options={LEVELS.map(level=>({...level,disabled}))}/>
          {issue && position && editor(item,position,issue)}
        </li>;
      })}</ul> : <Nil title="清单中暂无证据，可点「更新证据清单」"/>}
    </>}
  </>;
}
