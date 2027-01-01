"use client";

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { Archive, ChevronDown, Download, RefreshCw } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import desk from "./desk.module.css";
import ui from "./repository-index.module.css";
import css from "./history-review.module.css";

const decisions = {confirmed:"采纳", rejected:"排除或撤回", needs_more:"待补证"};
const reasons = {expression:"具体表达对应", common:"模板或通用写法", upstream:"共同来源", independent:"可独立实现", unknown:"来源待核实"};
const directions = {supports:"支持", refutes:"反向", pending:"待核实"};
const kinds:Record<string,string> = {snapshot:"代码快照", release:"发布包", delivery:"交付记录", commit:"Git 提交"};
const methods:Record<string,string> = {exact:"文字一致", normalized:"归一化对应", partial:"局部对应"};
type Issue = {id:number; title:string; key:string};
type Review = {
  id:number; time:string; reviewer:string; note:string; decision:keyof typeof decisions;
  reason:keyof typeof reasons; issue?:Issue & {direction:keyof typeof directions};
};
type Location = {
  version:string; side:string; batch:string; label:string; path:string; digest:string;
  name:string; start:number; end:number;
};
type Hit = Location & {
  method:string; matched_tokens:number; coverage:number;
  ranges:{left:[number,number];right:[number,number]}[];
};
type Proof = {left:string; right:string; verification:Hit};
type Report = {
  index_id:string; revision:number; title:string; sha:string; retained:boolean; gap:boolean;
  upstream:boolean; matcher:string; anchor:Location; hits:Hit[]; sources:Location[];
  versions:{
    id:string; side:string; label:string; kind:string; observed:string|null; commit:string|null; gap:boolean; selected:number;
    available:number; parents:string[]; missing:string[]; warnings:string[]; reference:string;
  }[];
  analysis:{
    covered_tokens:number; total_tokens:number; shared_upstream:number; unresolved:number; unique_without_upstream:number|null;
    repeated_tokens:number;
  };
};
type History = {
  id:number; title:string; status:string; missing:boolean; warning?:string|null; can_check:boolean;
  card:{sha256:string;cards:{observation:string;limit:string}[]}; report:Report; reviews:Review[];
};
type Catalog = {items:History[]; issues:Issue[]; invalid:number[]};
const HistoryContext=createContext<{
  base:string; items:History[]; reload:()=>void; focus:(id:number)=>void;
}|null>(null);
export function useHistoryReview(){ return useContext(HistoryContext); }

const place=(s:Location)=>s.path+" · L"+s.start+"–"+s.end;
const version=(s:{side:string;label:string})=>(s.side==="U"?"共同上游":"作品 "+s.side)+" · "+s.label;
function status(row:History) {
  if(row.status==="superseded")return "历史版本";
  if(row.status==="confirmed")return "已采纳";
  const last=row.reviews.at(-1);
  return last?.decision==="rejected"?"已排除或撤回":last?.decision==="needs_more"?"待补证":"待复核";
}

// Tie requests to one case and one revision of the review record.
function useAction(){
  const [busy,wait]=useState(false);
  const [error,warn]=useState("");
  const request=useRef<AbortController|null>(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  async function run(work:(signal:AbortSignal)=>Promise<void>){
    if(request.current)return;
    const c=new AbortController();
    request.current=c;wait(true);warn("");
    try{await work(c.signal);}
    catch(e){if(!c.signal.aborted)warn(apiErrorMessage(e,"操作失败。请刷新演变记录后重试。"));}
    finally{request.current=null;if(!c.signal.aborted)wait(false);}
  }
  return {run,busy,error};
}

export const MAX_SELECTIONS=12;
export type Selection={version:string;position:number;label:string;where:string};
export function ArchiveSelection({indexId,sha,anchor,selected,unselect,clear,busy:disabled}:{
  indexId:string;sha:string;anchor:string;selected:Selection[];busy:boolean;
  unselect:(version:string,position:number)=>void;clear:()=>void;
}){
  const context=useHistoryReview();
  const [retain,setRetain]=useState(false);
  const {run,busy,error}=useAction();
  if(!context)return null;
  const {base,focus}=context;
  async function save(signal:AbortSignal){
    const result=await api<History>(base,{method:"POST",signal,body:JSON.stringify({
      index_id:indexId,sha,retained:retain,selected:selected.map(({version,position})=>({version,position})),
    })});
    if(signal.aborted)return;
    clear();setRetain(false);focus(result.id);
  }
  return <fieldset className={ui.box+" "+css.freeze} disabled={busy||disabled}>
    <legend>本案演变证据 · S28</legend>
    <div><strong>锚点 · 自动带入</strong><code>{anchor}</code></div>
    <div className={desk.row}>
      <b role="status">已选 {selected.length} / {MAX_SELECTIONS} 处</b>
      {!!selected.length&&<button type="button" className="btn quiet sm" onClick={clear}>清空所选位置</button>}
    </div>
    {selected.length===MAX_SELECTIONS&&<small>已达单份证据上限，移除一处后可换选。</small>}
    {selected.map(({version,position,label,where},i)=>
      <div key={version+"-"+position} className={ui.candidate}>
        <div><b>{i+1}　{label}</b><code>{where}</code></div>
        <button type="button" className="btn sm" onClick={()=>unselect(version,position)}>取消第 {i+1} 处</button>
      </div>)}
    <div>
      <label className={css.check}><input type="checkbox" checked={retain} onChange={e=>setRetain(e.target.checked)}/>
        独立留存锚点及所选位置的完整源文件</label>
      <small>{retain?"删除索引后，完整源文件仍保存在本机案件库。请确认已获授权并妥善保管含源码的备份。":
        "默认只归档位置、路径、摘要和技术记录。删除索引后无法直接回看原文或新增引用，请自行保管原件。"}</small>
    </div>
    <div className={ui.actions}>
      <button type="button" className="button-primary" disabled={!selected.length} onClick={()=>void run(save)}>
        <Archive/>{busy?"正在核验并归档…":"加入本案演变复核"}
      </button>
      <small>加入后须逐处回看原文并人工采纳，才可引用。</small>
    </div>
    {error&&<p role="alert">{error}</p>}
  </fieldset>;
}

function Summary({row}:{row:History}){
  const r=row.report, a=r.analysis;
  return <>
    <div className={desk.row}>
      <h4>证据 #{row.id} · S28 · {r.title}</h4>
      <span className={css.badge} data-active={row.status==="confirmed"&&row.can_check} role="status">{status(row)}</span>
    </div>
    <div>
      <small>材料版本 {r.revision} · {r.hits.length} 处选定位置 · {r.retained?"已选择独立留存":"未独立留存源码"}</small>
      <b>锚点　{version(r.anchor)}</b><code>{place(r.anchor)}　{r.anchor.name}</code>
    </div>
    <div className={ui.stats}>
      <div>并集覆盖 / 锚点词元<strong>{a.covered_tokens} / {a.total_tokens}</strong></div>
      <div>未定位词元<strong>{a.unresolved}</strong></div>
      <div>与上游重叠<strong>{r.versions.some(v=>v.side==="U")?a.shared_upstream:"未提供"}</strong></div>
      <div>扣除后待核<strong>{a.unique_without_upstream??"暂无法计算"}</strong></div>
    </div>
    <div>
      {row.card.cards.map((card,i)=><div key={i}>{row.status==="confirmed"&&<b>{card.observation}</b>}<small>{card.limit}</small></div>)}
      <small>有 {a.repeated_tokens} 个锚点词元出现在多个所选位置，覆盖只计一次。{a.unique_without_upstream===null?"上游缺失或覆盖受限，无法可靠扣除。":""}剩余部分不能直接认定为原创。</small>
      {r.gap&&<small className={css.warn}>版本历史存在空白，不能确定最早出现的时间。</small>}
    </div>
    <details className={css.more}>
      <summary>版本范围与报告摘要 · {r.versions.length} 个版本</summary>
      {r.versions.map(v=><div className={css.version} key={v.id}>
        <b>{version(v)}</b>
        <small>{kinds[v.kind]??v.kind} · {v.observed||"日期未录"} · {v.id===r.anchor.version?"锚点":"选中 "+v.selected+" / "+v.available+" 处"}{v.gap&&" · 覆盖有缺口"}</small>
        {v.reference&&<small>{v.reference}</small>}
        {!!v.parents.length&&<small>前序版本　{r.versions.filter(p=>v.parents.includes(p.id)).map(version).join("、")}</small>}
        {v.commit&&<code>提交　{v.commit}</code>}
        {v.missing.map(sha=><code key={sha}>未纳入父提交　{sha}</code>)}
        {v.warnings.map(w=><small key={w} className={css.warn}>{w}</small>)}
      </div>)}
      <small>匹配规则　{r.matcher}</small>
      <code>追踪报告 SHA-256　{r.sha}</code>
      <code>技术卡片 SHA-256　{row.card.sha256}</code>
    </details>
    {row.warning&&<p role="status" className={css.warn}>{row.warning}</p>}
  </>;
}

function Source({file,text,title,ranges,at}:{
  file:Location;text:string;title:string;ranges:[number,number][];at:number;
}){
  const view=useRef<HTMLPreElement>(null);
  useEffect(()=>{
    const box=view.current;
    const line=box?.children[at-file.start] as HTMLElement|undefined;
    if(box&&line)box.scrollTop=Math.max(0,line.offsetTop-box.clientHeight/4);
  },[file,at]);
  return <div>
    <b>{title} · {version(file)}</b>
    <code>{place(file)}</code>
    <pre ref={view} aria-label={title} tabIndex={0}>{text.split(/\r\n?|\n/).map((line,i)=>{
      const number=file.start+i;
      return <span key={number} data-hit={ranges.some(([a,b])=>number>=a&&number<=b)}>
        <i>{number}</i>{line||" "}
      </span>;
    })}</pre>
    <small>文件 SHA-256　{file.digest}</small>
  </div>;
}

function ProofView({proof,anchor,hit}:{proof:Proof;anchor:Location;hit:Hit}){
  const [pick,choose]=useState(0);
  const ranges=proof.verification.ranges;
  return <>
    <div className={ui.actions}>{ranges.map((p,i)=><button key={i} className="btn sm" type="button"
      aria-pressed={pick===i} onClick={()=>choose(i)}>锚点 L{p.left.join("–")} ↔ 目标 L{p.right.join("–")}</button>)}</div>
    <div className={desk.windows+" "+css.windows}>
      <Source file={anchor} title="锚点原文" text={proof.left} ranges={ranges.map(p=>p.left)} at={ranges[pick].left[0]}/>
      <Source file={hit} title="目标原文" text={proof.right} ranges={ranges.map(p=>p.right)} at={ranges[pick].right[0]}/>
    </div>
  </>;
}

function Positions({row,url,checked,toggle}:{
  row:History;url:string;checked:number[];toggle:(index:number)=>void;
}){
  const {hits,anchor}=row.report;
  const [position,select]=useState(0);
  const [proof,show]=useState<Proof>();
  const {run,busy,error}=useAction();
  const hit=hits[position];
  const canView=row.can_check&&!row.missing;
  function inspect(index:number){
    show(undefined);
    select(index);
    void run(async signal=>{
      const data=await api<Proof>(url+"/originals/"+index,{signal});
      if(!signal.aborted)show(data);
    });
  }
  return <section className={css.positions} aria-label="逐处核对原文">
    <div className={desk.row}>
      <b>逐处核对原文</b>
      {row.status!=="superseded"&&canView&&<small role="status">本次已核对 {checked.length} / {hits.length} 处</small>}
    </div>
    <div className={css.picks}>{hits.map((h,i)=>
      <button key={i} type="button" aria-pressed={position===i} disabled={busy} onClick={()=>{
        if(position!==i){show(undefined);select(i);}
      }}>
        <b>{i+1}　{version(h)}</b>
        <code>{place(h)}</code>
        <small>{h.name||"所选片段"} · {methods[h.method]} · {h.matched_tokens} 词元{checked.includes(i)?" · 已核对":""}</small>
      </button>
    )}</div>
    <div>
      <b>第 {position+1} 处 · {hit.ranges.length} 段 · 覆盖锚点 {+(hit.coverage*100).toFixed(1)}%</b>
      <code>{place(hit)}</code>
      <small>{hit.ranges.map(r=>"锚点 L"+r.left.join("–")+" ↔ 目标 L"+r.right.join("–")).join(" · ")}</small>
    </div>
    {canView?<div className={ui.actions}>
      <button type="button" className="button-secondary" disabled={busy}
        onClick={()=>proof?show(undefined):inspect(position)}>{busy?"正在复验…":proof?"收起复验原文":"查看原文并复验"}</button>
      {proof&&position+1<hits.length&&<button type="button" className="btn sm" onClick={()=>inspect(position+1)}>查看下一处原文</button>}
    </div>:<small>本记录当前不能直接回看原文。可在下方核对归档文件摘要。</small>}
    {error&&<p role="alert">{error}</p>}
    {proof&&canView&&<>
      <ProofView proof={proof} anchor={anchor} hit={hit}/>
      {row.status!=="superseded"&&<label className={css.check}>
        <input type="checkbox" checked={checked.includes(position)} onChange={()=>toggle(position)}/>
        已核对第 {position+1} 处原文、对应区间与上下文
      </label>}
      <small>着色表示对应词元所在行，请一并检查周边代码和版本差异。</small>
    </>}
  </section>;
}

function Recheck({row,url,reload}:{row:History;url:string;reload:()=>void}){
  const files=Array.from(new Map(row.report.sources.map(s=>[s.digest,s])).values());
  const [chosen,setChosen]=useState<Record<string,File|undefined>>({});
  const [verified,record]=useState(false);
  const {run,busy,error}=useAction();
  const restore=row.report.retained&&row.missing;
  async function recheck(signal:AbortSignal){
    record(false);
    const form=new FormData();
    for(const file of files)form.append("files",chosen[file.digest]!);
    form.append("restore",String(restore));
    const result=await api<{verified:boolean;restored:boolean}>(url+"/recheck",{method:"POST",body:form,signal});
    if(signal.aborted)return;
    if(result.restored)reload();
    else record(result.verified);
  }
  return <details open={restore||undefined} className={css.more}>
    <summary>原件摘要及补交复验 · 去重后 {files.length} 份</summary>
    <small>同一 SHA-256 只需提交一份，须一次配齐。{restore?"复验通过后将把完整文件补回本机案件库。":"仅本次复验，不新增留存，也不会改变引用状态。"}</small>
    {files.map((file,i)=><div key={file.digest} className={css.version}>
      <label className="field">
        <span>原件 {i+1} · {version(file)} · {file.path}</span>
        <code>SHA-256　{file.digest}</code>
        <input type="file" disabled={busy} onChange={e=>{
          const value=e.target.files?.[0];
          record(false);setChosen(prev=>({...prev,[file.digest]:value}));
        }}/>
      </label>
    </div>)}
    <button type="button" className="btn sm" disabled={busy||!files.length||files.some(f=>!chosen[f.digest])}
      onClick={()=>void run(recheck)}>{restore?"核验并恢复留存原件":"仅复验本次原件"}</button>
    {verified&&<p role="status">已核验全部提交文件，演变区间与归档一致。</p>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}

function Editor({row,url,issues,reload,checked}:{
  row:History;url:string;issues:Issue[];reload:()=>void;checked:number[];
}){
  const {run,busy,error}=useAction();
  const latest=row.reviews.at(-1);
  const linked=issues.find(i=>latest?.issue?.id===i.id&&latest.issue.key===i.key);
  const [decision,decide]=useState("confirmed");
  const [reviewer,setReviewer]=useState("");
  const [reason,explain]=useState("unknown");
  const [note,annotate]=useState("");
  const [issueId,associate]=useState(linked?String(linked.id):"");
  const [direction,direct]=useState<string>(linked?latest?.issue?.direction||"pending":"pending");
  const issue=issues.find(i=>String(i.id)===issueId);
  const confirm=useConfirmation();
  const accepting=decision==="confirmed";
  const blocked=accepting&&(!row.can_check||row.missing||checked.length!==row.report.hits.length);
  const ambiguous=accepting&&!!issue&&direction==="pending";
  async function save(signal:AbortSignal){
    if(row.status==="confirmed"&&decision!=="confirmed"){
      if(!await confirm({
        title:"撤回当前采纳？",description:"原引用版本将失效，既有复核记录会保留。",tone:"destructive",confirmLabel:"确认撤回采纳",
      })||signal.aborted)return;
    }
    await api(url+"/reviews",{method:"POST",signal,body:JSON.stringify({
      sha256:row.card.sha256,previous:latest?.id??0,reviewer:reviewer.trim(),note:note.trim(),reason,decision,
      issue_id:accepting?issue?.id:undefined,issue_key:accepting?issue?.key:undefined,direction:accepting&&issue?direction:"pending",
      checked:accepting?checked.slice().sort((a,b)=>a-b):[],
    })});
    if(!signal.aborted)reload();
  }
  return <fieldset className={ui.box} disabled={busy}>
    <legend>{row.status==="confirmed"?"修订或撤回演变复核":"人工复核演变证据"}</legend>
    <div className={ui.fields}>
      <label className="field">演变复核人<input maxLength={120} value={reviewer} onChange={e=>setReviewer(e.target.value)}/></label>
      <label className="field"><span>演变复核决定</span><select value={decision} onChange={e=>decide(e.target.value)}>
        {Object.entries(decisions).map(([key,title])=><option key={key} value={key}>{title}</option>)}
      </select></label>
      <label className="field"><span>来源解释</span><select value={reason} onChange={e=>explain(e.target.value)}>
        {Object.entries(reasons).map(([key,title])=><option key={key} value={key}>{title}</option>)}
      </select></label>
    </div>
    {latest?.issue&&!linked&&<small className={css.warn}>之前关联的争点需重新确认，本次未自动沿用。</small>}
    {accepting&&(issues.length>0?<div className={desk.windows}>
      <label className="field"><span>关联本案争点</span>
        <select value={issueId} onChange={e=>{associate(e.target.value);direct("pending");}}>
          <option value="">暂不关联</option>
          {issues.map(i=><option key={i.id} value={i.id}>{i.title}</option>)}
        </select>
      </label>
      {issue&&<label className="field"><span>证明方向</span><select value={direction} onChange={e=>direct(e.target.value)}>
        {Object.entries(directions).map(([key,title])=><option key={key} value={key}>{title}</option>)}
      </select></label>}
    </div>:<small>本案还没有人工确认的争点。可先复核，再关联争点。</small>)}
    <label className="field">演变复核理由与限制<textarea rows={3} maxLength={2000} value={note} onChange={e=>annotate(e.target.value)}/></label>
    <small>采纳只确认所选位置的技术观测。新决定会使之前的引用版本失效。</small>
    {blocked&&<small className={css.warn}>{!row.can_check||row.missing?"原件当前不可复验，暂时无法采纳。仍可撤回或标记待补证。":"采纳前请逐处查看原文，并勾选已核对。"}</small>}
    {ambiguous&&<small className={css.warn}>采纳并关联争点时，请明确选择支持或反向。</small>}
    <div><button type="button" className="button-primary" disabled={!reviewer.trim()||!note.trim()||blocked||ambiguous}
      onClick={()=>void run(save)}>保存演变复核决定</button></div>
    {error&&<p role="alert">{error}</p>}
  </fieldset>;
}

function RecordPanel({row,base,caseId,issues,reload,onDelete}:{
  row:History;base:string;caseId:string;issues:Issue[];reload:()=>void;onDelete:()=>void;
}){
  const [checked,check]=useState<number[]>([]);
  const {run,busy,error}=useAction();
  const confirm=useConfirmation();
  const url=base+"/"+row.id;
  const current=row.status==="confirmed"&&row.can_check&&!row.missing&&!row.warning;
  async function download(kind:"public"|"report",signal:AbortSignal){
    const result=await api<unknown>(url+"/"+kind,{signal});
    if(signal.aborted)return;
    const blob=new Blob([JSON.stringify(result,null,2)],{type:"application/json"});
    const link=document.createElement("a");
    link.href=URL.createObjectURL(blob);
    link.download="LexFlow-S28-"+row.id+"-"+kind+".json";
    document.body.appendChild(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  async function remove(signal:AbortSignal){
    if(!await confirm({
      title:"删除演变证据？",description:"停用证据及引用，清除这份证据独立留存的源码。保留既往复核记录，原索引不受影响。",
      tone:"destructive",confirmLabel:"确认删除演变证据",
    })||signal.aborted)return;
    await api("/evidence-artifacts/"+row.id,{method:"DELETE",signal});
    if(!signal.aborted)onDelete();
  }
  return <div className={desk.stack}>
    <Summary row={row}/>
    <div>
      <div className={ui.actions}>
        {current&&<Link className="button-primary" href={"/counsel?case="+caseId+"&evidence="+row.id}>引用演变到律师初稿</Link>}
        <button type="button" className="button-secondary" disabled={busy||!current}
          onClick={()=>void run(signal=>download("public",signal))}><Download/>下载脱敏复核单</button>
        <button type="button" className="btn sm" disabled={busy}
          onClick={()=>void run(signal=>download("report",signal))}><Download/>下载内部明细</button>
        {!!row.reviews.length&&<a className="btn sm" href={"/counsel?case="+caseId+"&evidence="+row.id+"&ledger=1"}
          target="_blank" rel="noopener noreferrer">反查演变证据出稿</a>}
      </div>
      <small>内部明细含文件路径、版本标识和复核意见。{current?"分享前请检查脱敏复核单的披露范围。":"采纳且可复验的当前版本才能下载脱敏复核单并新增引用。"}</small>
      {error&&<p role="alert">{error}</p>}
    </div>
    <Positions row={row} url={url} checked={checked} toggle={i=>check(prev=>prev.includes(i)?prev.filter(k=>k!==i):[...prev,i])}/>
    <Recheck row={row} url={url} reload={reload}/>
    {row.reviews.length>0&&<div className={css.log}>
      <b>历次复核 · {row.reviews.length}</b>
      {row.reviews.slice().reverse().map(entry=><div key={entry.id} className={ui.reviewNote}>
        <strong>{entry.reviewer} · {decisions[entry.decision]} · {reasons[entry.reason]}</strong>
        <small>复核 #{entry.id}　{entry.time.slice(0,19).replace("T"," ")}
          {entry.issue&&" · "+entry.issue.title+" / "+directions[entry.issue.direction]}</small>
        <p>{entry.note}</p>
        {entry.decision==="confirmed"&&<a className="btn sm quiet" target="_blank" rel="noopener noreferrer"
          href={"/counsel?case="+caseId+"&evidence="+row.id+"&ledger=1&review="+entry.id}>反查复核 #{entry.id} 的出稿</a>}
      </div>)}
    </div>}
    {row.status==="superseded"?<small className={css.warn}>这是历史版本，保留原有定位及复核意见供回看。</small>:
      <Editor row={row} url={url} issues={issues} reload={reload} checked={checked}/>}
    <div><button type="button" className="btn quiet sm" disabled={busy} onClick={()=>void run(remove)}>删除演变证据</button></div>
  </div>;
}

export function HistoryReviews({caseId,children}:{caseId:string;children:ReactNode}){
  const base="/software-comparisons/cases/"+caseId+"/histories";
  const [target,select]=useState(()=>{
    if(typeof window==="undefined")return "";
    const params=new URLSearchParams(window.location.search);
    return params.get("case")===caseId?params.get("history")??"":"";
  });
  const [expanded,toggle]=useState(!!target);
  const [catalog,update]=useState<Catalog>();
  const [error,warn]=useState("");
  const [iteration,refresh]=useState(0);
  const [loading,load]=useState(true);
  const panel=useRef<HTMLElement>(null);
  const jump=useRef(!!target);
  useEffect(()=>{
    const c=new AbortController();
    let frame=0;
    warn("");load(true);
    api<Catalog>(base,{signal:c.signal}).then(data=>{
      if(!c.signal.aborted)update(data);
    }).catch(e=>{
      if(!c.signal.aborted)warn(apiErrorMessage(e,"无法读取本案演变证据，请重试。"));
    }).finally(()=>{
      if(c.signal.aborted)return;
      load(false);
      if(jump.current)frame=requestAnimationFrame(()=>{
        jump.current=false;
        panel.current?.focus({preventScroll:true});
        panel.current?.scrollIntoView({block:"start"});
      });
    });
    return ()=>{c.abort();cancelAnimationFrame(frame);};
  },[base,iteration]);
  const reload=()=>refresh(i=>i+1);
  const focus=(id:number)=>{select(String(id));jump.current=true;toggle(true);reload();};
  const items=catalog?.items??[];
  const row=target?items.find(i=>String(i.id)===target):items[0];
  return <HistoryContext.Provider value={{base,items,reload,focus}}>
    <section ref={panel} tabIndex={-1} aria-label="本案演变复核" className={ui.box+" "+css.panel}>
      <div className={desk.row}>
        <div><h3>本案演变复核{catalog&&!error?" · "+items.length:""}</h3>
          <small>从已保存的追踪记录选取位置加入本案。删除索引后仍可在这里回看归档。</small></div>
        <div className={ui.actions}>
          {items.length>0&&<button type="button" className="button-secondary" aria-expanded={expanded} onClick={()=>toggle(!expanded)}>
            <ChevronDown/>{expanded?"收起演变复核":"打开演变复核"}
          </button>}
          <button type="button" className="btn sm" disabled={loading} onClick={reload}><RefreshCw/>刷新演变记录</button>
        </div>
      </div>
      {loading?<small role="status">正在核对演变归档…</small>:error?<p role="alert">{error}</p>:catalog&&<>
        {catalog.invalid.length>0&&<p role="alert">校验未通过，已隔离演变证据 #{catalog.invalid.join("、#")}</p>}
        {expanded&&<>
          {items.length>0&&<label className="field"><span>演变证据记录</span>
            <select value={row?.id??""} onChange={e=>select(e.target.value)}>
              {!row&&<option value="">请选择演变证据</option>}
              {items.map(item=><option key={item.id} value={item.id}>#{item.id} · {item.report.title} · {status(item)}</option>)}
            </select>
          </label>}
          {row?<RecordPanel key={row.id} row={row} issues={catalog.issues} base={base} caseId={caseId} reload={reload}
            onDelete={()=>{select("");reload();}}/>:target&&<p role="status">找不到所引演变证据，可能已删除、校验失败或不属于当前案件。</p>}
        </>}
      </>}
    </section>
    {children}
  </HistoryContext.Provider>;
}
