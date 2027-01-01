"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { api, API_BASE, apiErrorMessage, downloadApiFile } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import desk from "./desk.module.css";
import styles from "./repository-index.module.css";

type Position={batch:string;path:string;name:string;start:number;end:number;digest:string};
type Proof={matched_tokens:number;method:string;ranges:{left:[number,number];right:[number,number]}[]};
type Excerpt={left:string;right:string;verification:Proof};
const decisions={confirmed:"采纳",rejected:"排除或撤回",needs_more:"待补证"};
const reasons={expression:"具体表达对应",common:"模板或通用写法",upstream:"共同来源",independent:"可独立实现",unknown:"来源待核实"};
const directions={supports:"支持",refutes:"反向",pending:"待核实"};
type Issue={id:number;title:string;key:string};
type RecordItem={
  id:number;title:string;status:string;digest:string;missing:boolean;warning?:string;
  card:{sha256:string;cards:{observation:string;limit:string}[]};
  report:{index_id:string;revision:number;position:number;name:string;version:string;retained:boolean;
    left:Position;right:Position;verification:Proof;issues:string[];excluded:number;check_mode:string;
    upstream:{batch:string;kind?:string;sha256?:string;commit?:string}[];
    origins:Record<"A"|"B",{commit?:string;sha256?:string}>};
  reviews:{id:number;time:string;decision:keyof typeof decisions;reviewer:string;note:string;reason:keyof typeof reasons;issue?:Issue & {direction:keyof typeof directions}}[];
};
type Catalog={items:RecordItem[];issues:Issue[];invalid:number[]};
type Selection={url:string;id:number;position:number};
const ReviewContext=createContext<{base:string;focus:(id:number)=>void;reload:()=>void;items:RecordItem[]}|null>(null);

export function AddMatch({url,id,position}:Selection){
  const context=useContext(ReviewContext);
  const [retain,setRetain]=useState(false);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  if(!context)return null;
  const {base,focus}=context;
  async function add(){
    setBusy(true);setError("");
    try{
      const row=await api<RecordItem>(base,{method:"POST",body:JSON.stringify({
        index_id:url.split("/").at(-1),query:id,position,retained:retain,
      })});
      focus(row.id);
    }catch(e){setError(apiErrorMessage(e,"加入复核失败，请检查版本。"));}
    finally{setBusy(false);}
  }
  return <div className={styles.box}>
    <label className={desk.check}>
      <input type="checkbox" checked={retain} onChange={event=>setRetain(event.target.checked)}/>
      独立留存 A、B 两份完整源文件
    </label>
    <small>{retain?"将另存至本机案件库，删除临时索引后仍可复验。请确认已获授权。":"只固化摘要、位置与核验结果。删除索引前请完成采纳并自行保管原件。"}</small>
    <div><button className="button-primary" type="button" disabled={busy} onClick={()=>void add()}>加入本案复核</button></div>
    {error && <p role="alert">{error}</p>}
  </div>;
}

function RecordPanel({row,base,caseId,issues,reload}:{row:RecordItem;base:string;caseId:string;issues:Issue[];reload:()=>void}){
  const [decision,decide]=useState("confirmed");
  const [reason,choose]=useState("unknown");
  const [reviewer,identify]=useState("");
  const [note,annotate]=useState("");
  const [issueId,associate]=useState("");
  const [direction,direct]=useState("pending");
  const [busy,setBusy]=useState(false);
  const [problem,show]=useState("");
  const [excerpt,display]=useState<Excerpt>();
  const [a,setA]=useState<File>();
  const [b,setB]=useState<File>();
  const confirm=useConfirmation();
  const url=base+"/"+row.id;
  const r=row.report;
  const current=row.status==="confirmed";
  const historic=row.status==="superseded";
  const issue=issues.find(i=>String(i.id)===issueId);
  async function run(action:()=>Promise<void>){
    setBusy(true);show("");
    try{await action();}catch(e){show(apiErrorMessage(e,"操作失败，请刷新后复核。"));}
    finally{setBusy(false);}
  }
  async function save(){
    await api(url+"/reviews",{method:"POST",body:JSON.stringify({
      sha256:row.card.sha256,previous:row.reviews.at(-1)?.id??0,
      reviewer,note,decision,reason,direction,issue_id:issue?.id,issue_key:issue?.key,
    })});
    reload();
  }
  async function remove(){
    if(!await confirm({title:"删除区间证据？",description:"停用这条证据及其引用，清除独立留存的源码。历史复核记录继续留档，索引不受影响。",tone:"destructive",confirmLabel:"确认删除证据"}))return;
    await api("/evidence-artifacts/"+row.id,{method:"DELETE"});reload();
  }
  async function recheck(){
    if(!a||!b)return;
    const form=new FormData();
    form.append("left",a);form.append("right",b);
    if(row.missing)form.append("restore","true");
    display(await api<Excerpt>(url+"/recheck",{method:"POST",body:form}));
    if(row.missing)reload();
  }
  return <div className={desk.stack}>
    <div className={desk.row}><strong>证据 #{row.id} · S27</strong>
      <span role="status">{historic?"历史版本":current?"已采纳":row.reviews.at(-1)?.decision==="rejected"?"已排除或撤回":"待复核"}</span>
    </div>
    <small>{r.name} · 材料版本 {r.revision} · 原指纹排序第 {r.position+1} 名 · {r.check_mode==="on_demand"?"按需核验":"自动核验"} · {r.retained?"已选择独立留存":"未独立留存源码"}</small>
    <div className={styles.matchGrid}>{(["A","B"] as const).map(side=>{
      const file=side==="A"?r.left:r.right;
      return <div key={side}><b>{side} / {file.batch} · {file.name}</b>
        <code>{file.path} · L{file.start}–{file.end}</code>
        <details><summary>版本与摘要</summary>
          <code>文件 SHA-256　{file.digest}</code>
          {r.origins[side]?.sha256&&<code>快照 SHA-256　{r.origins[side].sha256}</code>}
          {r.origins[side]?.commit&&<code>提交　{r.origins[side].commit}</code>}
        </details>
      </div>;
    })}</div>
    <div><b>{row.card.cards[0].observation}</b>
      <small>{r.verification.ranges.map(p=>"A "+p.left.join("–")+" ↔ B "+p.right.join("–")).join(" · ")}</small>
      <small>{row.card.cards[0].limit} 已排除 {r.excluded} 个上游指纹。{r.issues.join("。")}</small>
    </div>
    {r.upstream.length>0 && <details><summary>本次参与过滤的共同上游 · {r.upstream.length} 批</summary>
      <small>这里列出当时提供的上游材料。指纹过滤不能确定具体来源或许可。</small>
      {r.upstream.map(origin=><div key={origin.batch}>
        <b>U / {origin.batch}</b>
        {origin.commit&&<code>提交　{origin.commit}</code>}
        {origin.sha256&&<code>快照 SHA-256　{origin.sha256}</code>}
      </div>)}
    </details>}
    {row.warning && <p className="ban" role="status">{row.warning}</p>}
    <div className={styles.actions}>
      <button type="button" disabled={busy || row.missing} className="button-secondary" onClick={()=>void run(async()=>display(await api<Excerpt>(url+"/originals")))}>回看并复验</button>
      <button type="button" disabled={busy} className="btn sm" onClick={()=>void run(()=>downloadApiFile(API_BASE+url+"/report","LexFlow-S27-"+row.id+".json"))}>导出区间记录</button>
      {current && !row.missing && <Link className="button-primary" href={"/counsel?case="+caseId+"&evidence="+row.id}>引用到律师初稿</Link>}
      {!!row.reviews.length&&<a className="btn sm" href={"/counsel?case="+caseId+"&evidence="+row.id+"&ledger=1"}
        target="_blank" rel="noopener noreferrer">反查区间证据出稿</a>}
    </div>
    {excerpt && <div className={styles.matchGrid}>{(["left","right"] as const).map(side=>
      <div key={side}><b>原件 {side==="left"?"A":"B"} · 复验一致</b>
        <pre className={styles.source}>{excerpt[side].split(/\r\n?|\n/).map((line,index)=>{
          const n=r[side].start+index;
          const hit=excerpt.verification.ranges.some(p=>p[side][0]<=n && n<=p[side][1]);
          return <span key={index} data-hit={hit}>{n}　{line}{"\n"}</span>;
        })}</pre>
      </div>)}</div>}
    <details open={row.missing}><summary>提供原件复验</summary>
      <small>请选择未改动的两个源文件。{row.missing?"复验一致后会把原件补回本机案件库。":"本次复验不新增留存。"}</small>
      <div className={styles.matchGrid}>
        <label className="field">原文件 A<input type="file" onChange={e=>setA(e.target.files?.[0])}/></label>
        <label className="field">原文件 B<input type="file" onChange={e=>setB(e.target.files?.[0])}/></label>
      </div>
      <button type="button" className="btn sm" disabled={busy||!a||!b} onClick={()=>void run(recheck)}>{row.missing?"核验并恢复原件":"仅复验本次文件"}</button>
    </details>
    {row.reviews.map(entry=><div key={entry.id} className={styles.reviewNote}>
      <strong>{entry.reviewer} · {decisions[entry.decision]} · {reasons[entry.reason]}</strong>
      <small>复核 #{entry.id} · {entry.time.slice(0,19).replace("T"," ")} {entry.issue&&" · "+entry.issue.title+" / "+directions[entry.issue.direction]}</small>
      <p>{entry.note}</p>
      {entry.decision==="confirmed"&&<a className="btn sm quiet" target="_blank" rel="noopener noreferrer"
        href={"/counsel?case="+caseId+"&evidence="+row.id+"&ledger=1&review="+entry.id}>反查复核 #{entry.id} 的出稿</a>}
    </div>)}
    {!historic&&<fieldset className={styles.box} disabled={busy}>
      <legend>{current?"修订或撤回复核":"人工复核区间"}</legend>
      <div className={styles.fields}>
        <label className="field">复核人<input value={reviewer} maxLength={120} onChange={e=>identify(e.target.value)}/></label>
        <label className="field"><span>复核决定</span><select value={decision} onChange={e=>decide(e.target.value)}>
          {Object.entries(decisions).map(([v,t])=><option key={v} value={v}>{t}</option>)}
        </select></label>
        <label className="field"><span>来源解释</span><select value={reason} onChange={e=>choose(e.target.value)}>
          {Object.entries(reasons).map(([v,t])=><option key={v} value={v}>{t}</option>)}
        </select></label>
      </div>
      {issues.length>0 && <div className={styles.matchGrid}>
        <label className="field"><span>关联争点</span><select value={issueId} onChange={e=>associate(e.target.value)}>
          <option value="">暂不关联</option>{issues.map(i=><option key={i.id} value={i.id}>{i.title}</option>)}
        </select></label>
        {issue&&<label className="field"><span>证明方向</span><select value={direction} onChange={e=>direct(e.target.value)}>
          {Object.entries(directions).map(([v,t])=><option key={v} value={v}>{t}</option>)}
        </select></label>}
      </div>}
      <label className="field">复核理由与限制<textarea rows={3} value={note} maxLength={2000} onChange={e=>annotate(e.target.value)}/></label>
      <small>采纳仅确认选中区间的技术观测。重新复核会使原引用版本失效。</small>
      <div><button type="button" className="button-primary" disabled={!reviewer.trim()||!note.trim()||(row.missing&&decision==="confirmed")} onClick={()=>void run(save)}>保存复核决定</button></div>
    </fieldset>}
    {problem && <p role="alert">{problem}</p>}
    <div><button className="btn quiet sm" disabled={busy} type="button" onClick={()=>void run(remove)}>删除区间证据</button></div>
  </div>;
}

export function CaseReviews({caseId,children}:{caseId:string;children:ReactNode}){
  const base="/software-comparisons/cases/"+caseId+"/matches";
  const [data,update]=useState<Catalog>();
  const [target,select]=useState(()=>new URLSearchParams(window.location.search).get("match")??"");
  const [refresh,reload]=useState(0);
  const [error,show]=useState("");
  const [jump,scroll]=useState(!!target);
  useEffect(()=>{
    const c=new AbortController();
    show("");
    api<Catalog>(base,{signal:c.signal}).then(result=>{
      if(c.signal.aborted)return;
      update(result);
      if(jump){
        scroll(false);
        requestAnimationFrame(()=>document.getElementById("case-match-reviews")?.scrollIntoView({block:"start"}));
      }
    }).catch(e=>{if(!c.signal.aborted)show(apiErrorMessage(e,"区间记录加载失败。"));});
    return ()=>c.abort();
  },[base,refresh]);
  const row=data?.items.find(i=>String(i.id)===target)??(!target?data?.items[0]:undefined);
  const refreshList=()=>reload(n=>n+1);
  const focus=(id:number)=>{select(String(id));scroll(true);refreshList();};
  return <ReviewContext.Provider value={{base,focus,reload:refreshList,items:data?.items??[]}}>
    <section aria-label="全仓区间复核" id="case-match-reviews" className={styles.box}>
      <div className={desk.row}><h3>本案区间复核{data?" · "+data.items.length:""}</h3>
        <button className="btn sm" type="button" onClick={()=>{select("");refreshList();}}>刷新区间记录</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!!data?.invalid.length && <p role="alert">校验失败，已隔离记录 #{data.invalid.join("、#")}</p>}
      {data?.items.length ? <>
        <label className="field"><span>区间记录</span><select value={row?.id??""} onChange={e=>select(e.target.value)}>
          {!row && <option value="">请选择区间记录</option>}
          {data.items.map(i=><option key={i.id} value={i.id}>#{i.id} {i.title} · {i.status==="confirmed"?"已采纳":i.status==="superseded"?"历史":"待复核"}</option>)}
        </select></label>
        {row && <RecordPanel key={row.id+"-"+row.reviews.length+"-"+row.status+"-"+row.missing} row={row} base={base} caseId={caseId} issues={data.issues} reload={refreshList}/>}
      </>:data&&<small>在下方预览并核验候选，再把值得复核的区间加入本案。</small>}
      {data && target && !row && <p role="status">该记录已删除或不属于当前案件。</p>}
    </section>
    {children}
  </ReviewContext.Provider>;
}

export function useReviewContext(){return useContext(ReviewContext);}
