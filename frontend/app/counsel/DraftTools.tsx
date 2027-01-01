"use client";

import { useState } from "react";
import { FileDown } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import { Pip } from "@/components/ui/Display";
import type { Tone } from "@/lib/tone";
import type { ResearchFinding } from "./Research";
import type { Finding } from "./FactReview";
import styles from "./counsel.module.css";

export type Version = {id:number; title:string; source_id:number|null; created_at:string};
export type History = {items:Version[]; more:boolean};
export type Review = {
  status:string; actions:string[]; owner:string; docx?:string; findings:Finding[];
  research_findings?:ResearchFinding[];
  checks:{research?:"none"|"verify"|"exact"|"conflict"; structure:"pass"|"revise"; evidence:"current"|"missing"|"none"; technical:"exact"|"verify"|"conflict"|"none"; placeholders:number};
  external:{ready:boolean; blocks:{line:number;message:string}[]; digest?:string; preview?:string};
};

function VersionChanges({before,after}:{before:string;after:string}){
  const a=before.split("\n"), b=after.split("\n");
  let head=0, tail=0;
  while(head<Math.min(a.length,b.length)&&a[head]===b[head])head++;
  while(tail<Math.min(a.length,b.length)-head&&a[a.length-tail-1]===b[b.length-tail-1])tail++;
  if(before===after)return <p>两个版本正文一致。</p>;
  return <details className="ev-more">
    <summary>与当前初稿比较 · 从第 {head+1} 行开始有变化</summary>
    <strong>历史稿差异范围</strong><article className={styles.historical}>{a.slice(head,a.length-tail).join("\n")||"（无）"}</article>
    <strong>当前稿差异范围</strong><article className={styles.historical}>{b.slice(head,b.length-tail).join("\n")||"（无）"}</article>
    <small>已隐藏首尾相同的整行。差异范围内可能包含未改动的行。</small>
  </details>;
}

export function DraftHistory({caseId, history, busy, restore, current,hold}:{
  current?:string;
  hold:(id:number)=>void;
  caseId:string; history:History; busy:boolean; restore:(id:number)=>void;
}) {
  const [older,setOlder]=useState<History>();
  const [preview,setPreview]=useState<{id:number;text:string}>();
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(false);
  const items=[...history.items,...(older?.items??[])];
  const base="/counsel/cases/"+caseId+"/drafts";
  async function read(id?:number){
    setError("");setLoading(true);
    try{
      if(id){
        const result=await api<{text:string}>(base+"/"+id+"/preview",{cache:"no-store"});
        setPreview({id,text:result.text});
      }else{
        const next=await api<History>(base+"?before="+items[items.length-1].id,{cache:"no-store"});
        setOlder({items:[...(older?.items??[]),...next.items],more:next.more});
      }
    }catch(reason){setError(apiErrorMessage(reason,"无法读取初稿历史。"));}
    finally{setLoading(false);}
  }
  if(!history.items.length)return null;
  return <details className={styles.history}>
    <summary>本案初稿历史</summary>
    <small>恢复前会重新核对所选证据。历史版本保留原文，修改后另存。</small>
    <div className={styles.timeline}>
      {items.map(row=><article key={row.id}>
        <div>
          <strong>{row.title} · 版本 #{row.id}</strong>
          <small>{new Date(row.created_at).toLocaleString("zh-CN")}{row.source_id && " · 基于 #"+row.source_id}</small>
        </div>
        <button type="button" className="btn sm quiet" disabled={busy||loading} onClick={()=>void read(row.id)}>查看原文</button>
        <button type="button" className="btn sm" disabled={busy||loading} onClick={()=>restore(row.id)}>恢复此版</button>
      </article>)}
      {(older?.more??history.more) && <button type="button" className="btn sm quiet" disabled={busy||loading} onClick={()=>void read()}>更早的版本</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {preview && <section aria-label="历史原文">
      <strong>版本 #{preview.id} · 只读，未复查证据</strong>
      <button type="button" className="btn sm quiet" onClick={()=>setPreview(undefined)}>收起原文</button>
      <button type="button" className="btn sm" disabled={busy||loading} onClick={()=>hold(preview.id)}>转存为待重核稿</button>
      <small>原版本保留。转存后先选择材料，再继续编辑。</small>
      {current!==undefined&&<VersionChanges before={preview.text} after={current}/>}
      <article className={styles.historical}>{preview.text}</article>
    </section>}
  </details>;
}

const technical={
  exact:"已引数值相符",verify:"需核对出处或语义",conflict:"数值或指标不符",none:"未引用可核对数值",
};

function Indicator({tone,label}:{tone:Tone;label:string}){
  return <span className={styles.indicator}><Pip tone={tone}/>{label}</span>;
}

export function CheckList({review,stale}:{review?:Review; stale:boolean}){
  const checks=review?.checks;
  return <section aria-label="检查明细" className={styles.checks}>
    <Indicator tone={!checks?"none":checks.structure==="pass"?"ok":"miss"}
      label={"文书结构 · "+(!checks?"待检查":checks.structure==="pass"?"通过":"需修改")}/>
    <Indicator tone={stale?"miss":!checks?"none":checks.evidence==="current"?"ok":"near"}
      label={"证据版本 · "+(stale?"需重核":!checks?"待检查":checks.evidence==="current"?"已复查":checks.evidence==="none"?"未引用技术报告":"待补证")}/>
    {checks?.research&&checks.research!=="none"&&<Indicator
      tone={checks.research==="exact"?"ok":checks.research==="conflict"?"miss":"near"}
      label={"争点引用 · "+({exact:"原文相符",conflict:"引文不符",verify:"待核对依据"}[checks.research])}/>}
    <Indicator tone={!checks||checks.technical==="none"?"none":checks.technical==="exact"?"ok":checks.technical==="verify"?"near":"miss"}
      label={"技术事实 · "+(checks?technical[checks.technical]:"待检查")}/>
    <Indicator tone={!checks?"none":checks.placeholders?"near":"ok"}
      label={"占位内容 · "+(!checks?"待检查":checks.placeholders?checks.placeholders+" 处待确认":"已清除")}/>
  </section>;
}

export function ExternalDraft({review,title,busy,locate,release}:{
  review?:Review; title:string; busy:boolean; locate:(line:number)=>void; release:(digest:string)=>void;
}){
  const [confirmed,setConfirmed]=useState(false);
  const result=review?.external;
  return <section aria-label="对外稿" className={styles.external}>
    <header><h3>对外稿</h3><Indicator tone={result?.ready&&confirmed?"ok":"near"}
      label={!result?"待检查":!result.ready?"暂不可导出":confirmed?"已确认本次预览":"待律师复核"}/></header>
    {!result && <p>请先做出稿前检查。对外稿只含标题和预览正文，下载后不会自动发送。</p>}
    {result?.blocks.map((block,i)=><p key={i}>
      {!!block.line && <button type="button" className="btn sm quiet" onClick={()=>locate(block.line)}>定位第 {block.line} 行</button>}
      {block.message}
    </p>)}
    {result?.ready && <>
      <p>本次预览省去内部引用编号和核验附页。请通读全文，另行核实法源、委托权限及披露范围。</p>
      <small>导出时将把本版对外正文、引用版本和文件摘要记入本案台账。请自行保管 Word 原件。系统不会发送文件。</small>
      <article className={styles.historical} aria-label="对外稿预览"><h3>{title}</h3>{result.preview}</article>
      <label className={styles.trace}>
        <input type="checkbox" checked={confirmed} disabled={busy} onChange={event=>setConfirmed(event.target.checked)}/>
        我已复核以上对外稿正文、依据与披露范围，确认导出本版。
      </label>
    </>}
    <button type="button" className="button-primary" disabled={busy||!result?.digest||!confirmed}
      onClick={()=>{if(result?.digest&&confirmed){setConfirmed(false);release(result.digest);}}}>
      <FileDown/>导出对外稿 Word
    </button>
  </section>;
}
