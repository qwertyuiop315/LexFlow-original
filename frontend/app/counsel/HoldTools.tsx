"use client";

import {useEffect, useState} from "react";
import {ArrowDownToLine,LocateFixed, RefreshCw} from "lucide-react";
import {api, apiErrorMessage} from "@/lib/api";
import {citation} from "./FactReview";
import type {Advice, Brief} from "./page";
import type {Version} from "./DraftTools";
import css from "./holds.module.css";
import ui from "./counsel.module.css";

type HoldRow = Version & {parent_id:number|null};
type HoldList = {items:HoldRow[]; more:boolean};
type Impact = {kind:"evidence"|"research";id:number;reason:string;lines:number[]};
type Effects = {changes:string[];impacts:Impact[]};
export type HoldDetail = HoldRow & Effects & {
  brief:Brief; text:string; version:string;
  available:Pick<Brief,"selections"|"research">;
};
export type Rebound = Effects & {plan:Advice;text:string;suggested:string;hold_id:number};
export type Receipt = {id:number;docx_sha256:string};

export function HoldHistory({caseId,revision,busy,open}:{
  caseId:string; revision:number; busy:boolean; open:(id:number)=>void;
}){
  const [rows,setRows]=useState<HoldList>();
  const [problem,warn]=useState("");
  const [retry,reload]=useState(0);
  const [loading,setLoading]=useState(true);
  const [before,page]=useState<number>();
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);warn("");
    const url="/counsel/cases/"+caseId+"/holds"+(before?"?before="+before:"");
    api<HoldList>(url,{signal:controller.signal,cache:"no-store"}).then(next=>{
      if(controller.signal.aborted)return;
      setRows(old=>before ? {...next,items:[...(old?.items??[]),...next.items]} : next);
    }).catch(error=>{
      if(!controller.signal.aborted)warn(apiErrorMessage(error,"暂存列表读取失败。"));
    }).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[caseId,before,retry,revision]);
  if(!problem&&!rows?.items.length)return null;
  return <details className={ui.history}>
    <summary>本案待重核稿</summary>
    <small>只保存正文和当时的委托、引用版本。重开后先核对材料，不沿用旧预览或出稿确认。</small>
    <div className={ui.timeline}>
      {rows?.items.map(row=><article key={row.id}>
        <div><strong>{row.title} · 暂存 #{row.id}</strong>
          <small>{new Date(row.created_at).toLocaleString("zh-CN")}
            {row.parent_id?" · 基于暂存 #"+row.parent_id:row.source_id?" · 基于初稿 #"+row.source_id:""}</small></div>
        <button type="button" className="btn sm" disabled={busy||loading} onClick={()=>open(row.id)}>打开待重核稿</button>
      </article>)}
      {problem?<div role="alert">{problem}
        <button type="button" className="btn sm" disabled={busy||loading} onClick={()=>reload(n=>n+1)}>重试</button>
      </div>:rows?.more&&<button type="button" className="btn sm" disabled={busy||loading}
          onClick={()=>page(rows.items[rows.items.length-1].id)}>更早的暂存</button>}
    </div>
  </details>;
}

function material(item:Impact){
  return (item.kind==="evidence"?"证据 #":"争点 #")+item.id;
}

function tagsFor(impacts:Impact[]){
  const tags=new Map<number,string[]>();
  for(const item of impacts){
    const name=material(item);
    for(const n of item.lines){
      const values=tags.get(n)??[];
      if(!values.includes(name))values.push(name);
      tags.set(n,values);
    }
  }
  return tags;
}

/** Original line numbers stay immutable. Find current lines anew after every edit. */
function currentReferences(text:string,impacts:Impact[]){
  const wanted=new Set(impacts.map(material));
  const result=new Map<number,string[]>();
  if(!wanted.size)return result;
  text.split("\n").forEach((row,i)=>{
    const labels=new Set<string>();
    for(const match of Array.from(row.normalize("NFKC").matchAll(/(证据|争点)\s*#\s*(\d+)/g))){
      const key=match[1]+" #"+match[2];
      if(wanted.has(key))labels.add(key);
    }
    if(labels.size)result.set(i+1,Array.from(labels));
  });
  return result;
}

function oldReferences(brief:Brief){
  const refs=[
    ...brief.selections.map(item=>"证据 #"+item.id+"（复核 #"+item.review_id+"）"),
    ...(brief.research??[]).map(item=>"争点 #"+item.issue_id+"（"+item.version.slice(0,10)+"）"),
  ];
  return refs.join("、") || "未选择技术证据或争点研究";
}

export function HoldPanel({record,proposal,text,busy,exit,accept,locate,replace}:{
  record:HoldDetail; proposal?:Rebound; text?:string; busy:boolean; exit:()=>void;
  accept:()=>void; locate:(n:number)=>void; replace:(body:string)=>void;
}){
  const [confirmed,setConfirmed]=useState<Rebound>();
  const [originalVisible,setVisible]=useState(text===undefined);
  const {changes,impacts}=proposal??record;
  const labels=tagsFor(impacts);
  const current=text===undefined?undefined:currentReferences(text,impacts);
  const originals=record.text.split("\n");
  const [all,expand]=useState(false);
  const choices=[
    ...(proposal?.plan.facts??[]).map(f=>{
      const quote=citation(f)+"  "+f.observation+(f.history_evidence?"\n"+f.history_evidence.scope:"");
      return {label:citation(f),quote};
    }).filter(item=>proposal?.suggested.includes(item.quote)),
    ...(proposal?.plan.research_blocks??[]).map(b=>({label:"争点 #"+b.issue_id,quote:b.text})),
  ];
  const actual=Array.from(current??[]);
  function reveal(n:number){
    setVisible(true);
    requestAnimationFrame(()=>document.getElementById("hold-line-"+n)?.scrollIntoView({block:"center"}));
  }
  return <section className={"ev-stage "+css.panel} aria-label="待重核稿对照">
    <header><h2>{current?"原稿对照":"待重核稿"} · 暂存 #{record.id}</h2>
      {!current&&<button type="button" className="btn sm quiet" disabled={busy} onClick={exit}>退出重核</button>}</header>
    <small>{record.title}　{new Date(record.created_at).toLocaleString("zh-CN")}</small>
    <p>{current?"编辑区保留了暂存全文。下面的标记对应旧引用，请按当前材料逐条核对，完成后重新检查正文。":
      "暂存原文只读。请在委托区重新选择证据和争点，再核对新材料。系统仅预选仍有效且版本一致的记录。"}</p>
    <small>原稿选材　{oldReferences(record.brief)}</small>
    {changes.filter(message=>!impacts.some(item=>item.reason===message)).map((message,i)=><p key={i} className={css.notice}>{message}</p>)}
    {impacts.length>0&&<section aria-label="材料变化与原文行号" className={css.impacts}>
      {impacts.map((item,i)=><div key={i}>
        <b>{material(item)}</b>　{item.reason.replace(material(item),"")}
        <div className={css.actions}>{item.lines.length?item.lines.slice(0,12).map(n=>
          <button type="button" key={n} className="btn sm quiet" onClick={()=>reveal(n)}>原第 {n} 行</button>
        ):<small>未识别到明确行号，请核对相关陈述。</small>}
        {item.lines.length>12&&<small>共 {item.lines.length} 行，全部标在原文内。</small>}</div>
      </div>)}
    </section>}
    <details open={originalVisible} onToggle={e=>setVisible(e.currentTarget.open)}>
      <summary>暂存原文 · 只读　{labels.size} 行需核对</summary>
      <article className={css.original} aria-label="待重核原文">{originals.map((line,i)=>
        <div key={i} id={"hold-line-"+(i+1)} data-impact={labels.has(i+1)}>
          <i>{i+1}</i><span>{labels.get(i+1)?.map(name=><mark key={name}>{name}</mark>)}{line||"\n"}</span>
        </div>)}</article>
    </details>
    {proposal&&<>
      <details><summary>新材料生成的参考模板 · 只读</summary>
        <article className={ui.historical} aria-label="新材料参考模板">{proposal.suggested}</article>
      </details>
      {!current?<div className={css.confirm}>
        <small>新材料　{proposal.plan.records.map(row=>"证据 #"+row.id+"（复核 #"+row.review_id+"）").concat(
          (proposal.plan.research_blocks??[]).map(row=>"争点 #"+row.issue_id)).join("、")||"未选择技术证据或争点研究"}</small>
        <label className={ui.trace}>
          <input type="checkbox" disabled={busy} checked={confirmed===proposal}
            onChange={e=>setConfirmed(e.target.checked?proposal:undefined)}/>
          <span>我已核对本次选材与变化，保留原文并逐项检查旧引用。<small>不会套用新模板或覆盖暂存原文。</small></span>
        </label>
        <button type="button" disabled={busy||confirmed!==proposal} className="button-primary" onClick={accept}>
          <ArrowDownToLine/>保留全文继续编辑</button>
      </div>:<>
        {!!impacts.length&&<div className={css.actions}>
          {actual.length?actual.slice(0,all?actual.length:12).map(([n,names])=>
            <button key={n} type="button" className="btn sm quiet" disabled={busy} onClick={()=>locate(n)}>
              <LocateFixed/>正文第 {n} 行 · {names.join("、")}</button>):
            <small>当前正文未检出这些旧编号，仍需核对相关语句和出处。</small>}
          {!all&&actual.length>12&&<button type="button" className="btn sm" onClick={()=>expand(true)}>显示其余 {actual.length-12} 行</button>}
        </div>}
        {!!choices.length&&<details><summary>用新材料替换选区</summary>
          <small>在下方编辑正文中选中需要替换的完整引用，再核对这里的原文。将仅替换选中部分。</small>
          {choices.map((choice,i)=><div key={i} className={css.choice}>
            <article className={ui.historical}>{choice.quote}</article>
            <button type="button" className="btn sm" disabled={busy} onClick={()=>replace(choice.quote)}>
              <RefreshCw/>用{choice.label}替换选区</button>
          </div>)}
        </details>}
      </>}
    </>}
  </section>;
}

export function ReleaseReceipt({receipt}:{receipt:Receipt}){
  return <section role="status" aria-label="出稿留档结果" className={css.receipt}>
    <strong>对外稿已生成 · 留档 #{receipt.id}</strong>
    <small>Word 文件 SHA-256</small><code>{receipt.docx_sha256}</code>
    <a className="btn sm" href="#counsel-ledger">查看台账</a>
  </section>;
}
