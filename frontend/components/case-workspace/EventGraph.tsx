"use client";

import { useState, type ReactNode } from "react";
import type { Quote } from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

type Event = {
  id: string; text: string; parties: string[]; requester: string; payer: string; recipient: string;
  contract: string; stage: string; event: string; topic: string; order: string; blockers: string[];
  span: Quote & {key:string}; start: number; end: number;
};
type Edge = {left:string; right:string; label:string; same_amount:boolean; conflict:boolean};
type Candidate = {pair:string; left:string; right:string; days:(string|null)[]};
export type Graph = {
  events:Event[]; edges:Edge[]; truncated:boolean; links_truncated:boolean;
  cross_candidates:Candidate[]; cross_review:(Edge & {pair:string; timing:string})|null; cross_truncated:boolean;
};
type Props = {graph:Graph; citation:(quote: Quote)=>ReactNode; disabled:boolean; onReview:(pair:string)=>void};

function CrossReview({graph,citation,disabled,onReview}:Props) {
  const result=graph.cross_review;
  const [choice,setChoice]=useState(result?.pair??graph.cross_candidates[0]?.pair);
  const [checked,setChecked]=useState(false);
  const candidate=graph.cross_candidates.find(row=>row.pair===choice);
  if(!candidate) return <p>未找到可核对的跨材料记录，请检查合同、期次、事项和给付方向。</p>;
  const entries=new Map(graph.events.map(e=>[e.id,e]));
  const rows=[entries.get(candidate.left)!,entries.get(candidate.right)!];
  return <section className={styles.stack} aria-label="跨材料核对">
    <small>候选只按文字线索配对。不同材料的脱敏编号各自独立，不能凭称谓或编号认定同一主体。请回查合同、双方身份、支付方向和期次。</small>
    {(graph.cross_truncated||graph.truncated)&&<small className={styles.warn}>最多分析 40 处、展示 80 组跨材料候选，部分内容未展示，请缩小选段范围。</small>}
    <div className={styles.line}>
      <label>选择候选 <select aria-label="跨材料候选" value={choice} onChange={e=>{setChoice(e.target.value);setChecked(false);}}>
        {graph.cross_candidates.map(row=><option key={row.pair} value={row.pair}>{row.left} ↔ {row.right} · {entries.get(row.left)?.topic}</option>)}
      </select></label>
    </div>
    <div className={styles.pair}>
      {rows.map((row,i)=><div className={styles.fact} key={row.id}>
        <strong>{row.id} · 材料 #{row.span.document_id} · {row.text}</strong>
        <span>{[row.contract,row.stage,row.event,row.topic,row.order].filter(Boolean).join(" · ")}</span>
        <span>给付方向 · {row.payer} → {row.recipient}</span>
        {row.requester&&<span>提出方 · {row.requester}</span>}
        <small>句中日期 · {candidate.days[i]||"待核"}</small>
        {citation(row.span)}
      </div>)}
    </div>
    {result?.pair===choice ? <div role="status" className={styles.fact}>
      <strong>{result.conflict?"待核差异":"跨材料对照"} · {result.label} · {result.same_amount?"等额":"不等额"}</strong>
      <span>{result.timing}</span>
      <small>仅按本次人工确认对照，不合并身份或累计金额。句中日期未必是履行日。</small>
    </div> : <>
      <label className={styles.line}><input type="checkbox" checked={checked} disabled={disabled}
        onChange={e=>setChecked(e.target.checked)}/>我已核实两处属于同一合同和事项，双方身份、给付方向及期次一致</label>
      <div><button type="button" className="btn sm" disabled={disabled||!checked} onClick={()=>onReview(candidate.pair)}>确认并跨材料核对</button></div>
    </>}
  </section>;
}

export default function EventGraph(props:Props) {
  const {graph,citation}=props;
  const [cross,setCross]=useState(Boolean(graph.cross_review));
  const [party,setParty]=useState("");
  const [contract,setContract]=useState("");
  const [onlyConflicts,setOnlyConflicts]=useState(false);
  const [pair,setPair]=useState<Edge|null>(null);
  const events=graph.events;
  const parties=Array.from(new Set(events.flatMap(e=>e.parties)));
  const contracts=Array.from(new Set(events.map(e=>e.contract).filter(Boolean)));
  const matching=events.filter(e=>(!party||e.parties.includes(party))&&(!contract||e.contract===contract));
  const index=new Map(matching.map(e=>[e.id,e]));
  const links=graph.edges.filter(edge=>index.has(edge.left)&&index.has(edge.right)&&(!onlyConflicts||edge.conflict));
  const active=pair?[pair]:links;
  const selected=new Set(active.flatMap(edge=>[edge.left,edge.right]));
  const visible=pair||onlyConflicts ? matching.filter(e=>selected.has(e.id)):matching;
  const conflicts=graph.edges.filter(e=>e.conflict).length;
  const label=(id:string)=>{
    const row=index.get(id);
    return [id,row?.stage,row?.event,row?.text].filter(Boolean).join(" ");
  };
  return <article className={styles.card} aria-label="事实关系图谱">
    <div className={styles.toolbar}><strong>事实关系图谱 · {events.length} 处</strong>
      <span className={styles.badge}>单份内待核差异 {conflicts} 组</span></div>
    {new Set(events.map(e=>e.span.document_id)).size>1&&<div className={styles.line}>
      <button type="button" className="btn sm" aria-pressed={!cross} onClick={()=>setCross(false)}>单份内关联</button>
      <button type="button" className="btn sm" aria-pressed={cross} onClick={()=>setCross(true)}>跨材料核对 · {graph.cross_candidates.length} 组</button>
    </div>}
    {cross ? <CrossReview {...props} /> : <>
    <small>按原文称谓筛选。同名不代表同一人。仅对照同一份材料内合同、双方和事项等线索一致的金额，不能据此认定履行或裁判效力。</small>
    {(graph.truncated||graph.links_truncated)&&<p role="status" className={styles.warn}>最多分析 40 处、显示 80 组关联，部分内容未展示，请缩小选段范围。</p>}
    {!events.length ? <p>没有可定位的金额或日期，请更换核对材料。</p> : <>
      <div className={styles.line}>
        <select aria-label="图谱主体" value={party} onChange={e=>{setParty(e.target.value);setPair(null);}}>
          <option value="">全部主体</option>{parties.map(v=><option key={v}>{v}</option>)}
        </select>
        <select aria-label="图谱合同" value={contract} onChange={e=>{setContract(e.target.value);setPair(null);}}>
          <option value="">全部合同</option>{contracts.map(v=><option key={v}>{v}</option>)}
        </select>
        <label className={styles.line}><input type="checkbox" checked={onlyConflicts}
          onChange={e=>{setOnlyConflicts(e.target.checked);setPair(null);}} />仅看待核差异</label>
        <button type="button" className="btn quiet sm" onClick={()=>{setContract("");setParty("");setOnlyConflicts(false);setPair(null);}}>重置图谱</button>
      </div>
      {links.length ? <div className={styles.stack}>
        <div className={styles.toolbar}><b>关联对照 · {links.length} 组</b>{pair&&<button className="btn sm" type="button" onClick={()=>setPair(null)}>返回全部关联</button>}</div>
        {active.map(edge=><button key={edge.left+edge.right} type="button" className={styles.relation}
          aria-pressed={pair===edge} onClick={()=>setPair(pair===edge?null:edge)}>
          <span>{label(edge.left)}</span>
          <span className={edge.conflict?styles.badge:styles.muted}>↔ {edge.label} · {edge.same_amount?"等额":"不等额"}</span>
          <span>{label(edge.right)}</span>
        </button>)}
        <small>点击关联可单独查看两处原文。金额相同也可能是不同款项。</small>
      </div> : <p className={styles.muted}>当前没有匹配的关联。未连线的事实仍需逐项核对。</p>}
      <div className={styles.pair}>
        {visible.map(row=><div key={row.id} className={styles.fact}>
          <div className={styles.line}><strong>{row.id} · {row.text}</strong><span className={styles.badge}>{row.event}</span><b>{row.stage}</b></div>
          <span>{[row.contract,row.topic,row.order].filter(Boolean).join(" · ")||"事项待核"}</span>
          {row.requester&&<span>提出方 · {row.requester}</span>}
          <span>{row.payer?`给付方向 · ${row.payer} → ${row.recipient}`:`提及主体 · ${row.parties.join("、")||"待核"}`}</span>
          {row.blockers.length>0&&<small>单列 · {row.blockers.join("、")}</small>}
          <small>[{row.span.key}] 数值位置 {row.start+1}–{row.end}</small>
          {citation(row.span)}
        </div>)}
      </div>
    </>}
    </>}
  </article>;
}
