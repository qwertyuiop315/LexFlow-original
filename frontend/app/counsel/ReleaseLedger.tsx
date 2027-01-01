"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpenCheck, Check, ChevronDown, FileSearch, RefreshCw } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import styles from "./release-ledger.module.css";

const labels={generated:"已生成",sent:"已发送",delivered:"已送达",void:"已作废"};
const directions:Record<string,string>={supports:"支持",refutes:"反向",pending:"待核实"};
type EventStatus=Exclude<keyof typeof labels,"generated">;
type Row={
  id:number; title:string; created_at:string; docx_sha256:string; affected:boolean; changes:string[];
  status:keyof typeof labels; last_event_id:number; damaged:boolean;
};
type Page={items:Row[];more:boolean};
type Detail=Row & {
  text:string;text_sha256:string;preview_digest:string;plan_version:string;
  evidence:{id:number;review_id:number;version:string;title:string;issue_ids:number[];direct:boolean}[];
  research:{
    issue_id:number;title:string;version:string;
    sources:{id:string;title:string;article:string;version:string;sha256:string;review_id:number;direction:string}[];
  }[];
  events:{
    id:number;status:EventStatus;operator:string;note:string;created_at:string;replacement_id:number|null;
  }[];
};
const blank={evidence:"",review:"",issue:"",source:"",source_review:"",affected:false,digest:""};
type Filters=typeof blank;
const time=(raw:string)=>new Date(raw).toLocaleString("zh-CN",{hour12:false});
const positive=(text:string)=>/^[1-9]\d*$/.test(text)&&Number.isSafeInteger(Number(text));

function initial(caseId:string){
  if(typeof window==="undefined")return null;
  const params=new URLSearchParams(window.location.search);
  if(params.get("case")!==caseId||params.get("ledger")!=="1")return null;
  return {
    evidence:params.get("evidence")||"",review:params.get("review")||"",issue:params.get("issue")||"",
    source:params.get("source")||"",source_review:params.get("source_review_id")||"",
    affected:params.get("affected")==="true",digest:"",
  };
}
function params(filters:Filters){
  const query=new URLSearchParams();
  for(const key of ["evidence","review","issue","source","source_review"] as const){
    const value=filters[key].trim();
    if(value)query.set(key+"_id",value);
  }
  if(filters.affected)query.set("affected","true");
  if(filters.digest.trim())query.set("docx_sha256",filters.digest.trim().toLowerCase());
  return query;
}
function validate(filters:Filters){
  if([filters.evidence,filters.review,filters.issue,filters.source_review].some(v=>v.trim()&&!positive(v.trim())))return "证据、争点和复核编号请填写正整数。";
  if(filters.digest.trim()&&!/^[a-f\d]{64}$/i.test(filters.digest.trim()))return "请填写 64 位文件 SHA-256，或选择原始 Word 文件。";
  return "";
}

function FilterBar({preset,apply}:{preset:Filters;apply:(value:Filters)=>void}){
  const [values,set]=useState(preset);
  const [reading,hashing]=useState(false);
  const [error,warn]=useState("");
  const file=useRef<HTMLInputElement>(null);
  const nonce=useRef(0);
  useEffect(()=>()=>{nonce.current++;},[]);
  function update(fields:Partial<Filters>){set(prev=>({...prev,...fields}));warn("");}
  async function identify(blob?:File){
    if(!blob)return;
    const token=++nonce.current;
    warn("");hashing(true);
    try{
      if(!/\.docx$/i.test(blob.name)){warn("请选择 .docx 文件。");return;}
      if(!window.crypto?.subtle){warn("当前浏览器环境不支持本机摘要计算，可填写文件 SHA-256 查询。");return;}
      const data=await window.crypto.subtle.digest("SHA-256",await blob.arrayBuffer());
      if(token!==nonce.current)return;
      const digest=Array.from(new Uint8Array(data),v=>v.toString(16).padStart(2,"0")).join("");
      const next={...values,digest};
      set(next);apply(next);
    }catch{if(token===nonce.current)warn("未能读取本地 Word，请重新选择。");}
    finally{
      if(token===nonce.current){
        hashing(false);
        if(file.current)file.current.value="";
      }
    }
  }
  return <form className={styles.search} onSubmit={e=>{e.preventDefault();if(!reading)apply(values);}}>
    <fieldset className={styles.filters} disabled={reading}>
      {([["evidence","证据编号"],["review","证据复核号"],["issue","争点编号"],["source","法源编号"],["source_review","法源复核号"]] as const).map(([key,label])=>
        <label key={key} className="field">{label}<input value={values[key]} placeholder="不限"
          inputMode={key==="source"?"text":"numeric"} onChange={e=>update({[key]:e.target.value})}/></label>
      )}
      <label className={styles.check}><input type="checkbox" checked={values.affected} onChange={e=>update({affected:e.target.checked})}/>仅受影响</label>
      <div className={styles.actions}>
        <button type="submit" className="btn sm">筛选出稿</button>
        <button type="button" className="btn sm quiet" onClick={()=>{set(blank);warn("");apply(blank);}}>清空筛选</button>
      </div>
    </fieldset>
    <div className={styles.local}>
      <label className="field"><span>Word 文件 SHA-256</span>
        <input value={values.digest} disabled={reading} onChange={e=>update({digest:e.target.value})} placeholder="选择文件自动查找，也可粘贴摘要"/>
      </label>
      <input ref={file} hidden type="file" aria-label="本地出稿 Word" accept=".docx" onChange={e=>void identify(e.target.files?.[0])}/>
      <button type="button" disabled={reading} className="button-secondary" onClick={()=>file.current?.click()}>
        <FileSearch size={16}/>{reading?"正在计算摘要…":"选择本地 Word 核对"}
      </button>
    </div>
    <small>只在浏览器计算文件摘要，不上传原文或文件名。查询会组合上方条件，另存或编辑可能改变摘要。</small>
    {error&&<p role="alert">{error}</p>}
  </form>;
}

function State({row}:{row:Row}){
  return <div className={styles.actions}>
    <span className={styles.status} data-state={row.damaged?"void":row.status}>
      {row.damaged?"记录校验异常":labels[row.status]}
    </span>
    {row.affected&&!row.damaged&&<span className={styles.warning}>依据有变化 · 待核对</span>}
  </div>;
}

function References({row}:{row:Detail}){
  return <section className={styles.refs} aria-label="出稿时的引用">
    <h4>出稿时的引用</h4>
    {!row.evidence.length&&!row.research.length&&<small>没有关联技术证据或争点研究。</small>}
    {row.evidence.map(item=><div key={item.id+"-"+item.review_id}>
      <b>证据 #{item.id} · 复核 #{item.review_id}　{item.title}</b>
      <small>{item.direct?"直接选用":"随争点研究引用"}{item.issue_ids.length>0&&" · 争点 #"+item.issue_ids.join("、#")}</small>
      <code>证据版本　{item.version}</code>
    </div>)}
    {row.research.map(issue=><div key={issue.issue_id}>
      <b>争点 #{issue.issue_id}　{issue.title}</b>
      <code>研究版本　{issue.version}</code>
      {issue.sources.map(s=><details key={s.id+"-"+s.review_id}>
        <summary>{directions[s.direction]??s.direction} · {s.title} {s.article}</summary>
        <small>{s.id} · 法源复核 #{s.review_id} · {s.version}</small>
        <code>原文 SHA-256　{s.sha256}</code>
      </details>)}
    </div>)}
    <details>
      <summary>出稿摘要与版本</summary>
      {row.docx_sha256&&<code>Word SHA-256　{row.docx_sha256}</code>}
      <code>正文 SHA-256　{row.text_sha256}</code>
      <code>确认预览摘要　{row.preview_digest}</code>
      <code>分析版本　{row.plan_version}</code>
    </details>
  </section>;
}

function EventForm({row,url,saved}:{row:Detail;url:string;saved:(row:Detail,event:EventStatus)=>void}){
  const [status,choose]=useState<EventStatus>("sent");
  const [operator,identify]=useState("");
  const [note,write]=useState("");
  const [replacement,replace]=useState("");
  const [busy,wait]=useState(false);
  const [error,warn]=useState("");
  const active=useRef<AbortController|null>(null);
  const confirm=useConfirmation();
  useEffect(()=>()=>active.current?.abort(),[]);
  const voiding=status==="void";
  const substitute=voiding?replacement.trim():"";
  const invalid=substitute!==""&&(!positive(substitute)||Number(substitute)===row.id);
  async function submit(){
    if(active.current||invalid||!note.trim()||!operator.trim())return;
    const request=new AbortController();
    active.current=request;wait(true);warn("");
    try{
      if(voiding&&!await confirm({
        title:"作废出稿 #"+row.id+"？",description:"作废后不能继续登记。系统保留出稿和历史记录，不会撤回已发出的文件。",
        confirmLabel:"确认作废出稿",tone:"destructive",
      }))return;
      if(request.signal.aborted)return;
      const result=await api<Detail>(url+"/events",{method:"POST",signal:request.signal,body:JSON.stringify({
        previous_id:row.last_event_id,status,operator:operator.trim(),note:note.trim(),replacement_id:substitute?Number(substitute):null,
      })});
      if(!request.signal.aborted)saved(result,status);
    }catch(e){if(!request.signal.aborted)warn(apiErrorMessage(e,"登记失败，请刷新台账后核对。"));}
    finally{active.current=null;if(!request.signal.aborted)wait(false);}
  }
  return <fieldset className={styles.form} disabled={busy}>
    <legend>人工登记</legend>
    <small>请按实际情况补登，记录时间为登记时间。操作只写入案内台账，不会发送文件或联系收件人。</small>
    {row.status==="delivered"&&status==="sent"&&<small>补登较早的发送记录后，本稿仍显示已送达。</small>}
    {row.affected&&<p className={styles.warning}>本稿依据已有变化。补登以往发送或送达情况时，请核对实际使用的文件。</p>}
    <div className={styles.inputs}>
      <label className="field"><span>登记事项</span><select value={status} onChange={e=>choose(e.target.value as EventStatus)}>
        <option value="sent">已发送</option><option value="delivered">已送达</option><option value="void">作废</option>
      </select></label>
      <label className="field">登记人<input value={operator} onChange={e=>identify(e.target.value)} maxLength={80}/></label>
      {voiding&&<label className="field">同案替代稿编号（可选）<input inputMode="numeric" value={replacement} onChange={e=>replace(e.target.value)}/></label>}
    </div>
    {invalid&&<small role="alert">替代稿应填写本案另一份出稿的编号。</small>}
    <label className="field">登记说明<textarea rows={2} value={note} maxLength={500} onChange={e=>write(e.target.value)}
      placeholder={voiding?"作废原因及后续处理":"如实际时间、交付方式、回执编号或补登依据"}/></label>
    <div><button type="button" className={voiding?"button-secondary":"button-primary"}
      disabled={!operator.trim()||!note.trim()||invalid} onClick={()=>void submit()}>{voiding?"登记作废":"保存登记"}</button></div>
    {error&&<p role="alert">{error}</p>}
  </fieldset>;
}

function Details({id,base,updated}:{id:number;base:string;updated:(row:Row,event:EventStatus)=>void}){
  const [row,set]=useState<Detail>();
  const [error,warn]=useState("");
  const [attempt,retry]=useState(0);
  const url=base+"/"+id;
  useEffect(()=>{
    const request=new AbortController();
    warn("");set(undefined);
    api<Detail>(url,{signal:request.signal}).then(data=>{
      if(!request.signal.aborted)set(data);
    }).catch(e=>{if(!request.signal.aborted)warn(apiErrorMessage(e,"出稿详情读取失败。"));});
    return ()=>request.abort();
  },[url,attempt]);
  if(error)return <div role="alert">{error} <button type="button" className="btn sm" onClick={()=>retry(i=>i+1)}>重试详情</button></div>;
  if(!row)return <small role="status">核对出稿记录中…</small>;
  if(row.damaged)return <p role="alert">此出稿记录校验异常，无法使用。</p>;
  return <div className={styles.detail}>
    <div className={styles.columns}>
      <section className={styles.refs}>
        <h4>实际出稿正文 · 只读</h4>
        <article className={styles.text} aria-label="实际出稿正文" tabIndex={0}><h4>{row.title}</h4>{row.text}</article>
      </section>
      <References row={row}/>
    </div>
    <section className={styles.refs} aria-label="人工登记历史">
      <h4>登记历史 · {row.events.length} 条</h4>
      {!row.events.length&&<small>尚无发送或送达登记。</small>}
      {row.events.map(event=><div key={event.id}>
        <strong>{labels[event.status]} · {event.operator}</strong>
        <small>{time(event.created_at)} 登记{event.replacement_id&&" · 替代稿 #"+event.replacement_id}</small>
        <p className={styles.note}>{event.note}</p>
      </div>)}
    </section>
    {row.status==="void"?<small role="status">已作废，登记已结束。作废记录不代表已从收件人处撤回文件。</small>:
      <EventForm key={row.last_event_id} row={row} url={url} saved={(next,event)=>{set(next);updated(next,event);}}/>}
  </div>;
}

function Browser({base,preset}:{base:string;preset:Filters}){
  const [filter,select]=useState(preset);
  const [query,ask]=useState({filters:preset,before:0});
  const [result,show]=useState<Page>();
  const [opened,expand]=useState<number>();
  const [loading,wait]=useState(true);
  const [error,warn]=useState("");
  const [notice,tell]=useState("");
  useEffect(()=>{
    const request=new AbortController();
    const {filters,before}=query;
    const invalid=validate(filters);
    if(invalid){warn(invalid);wait(false);return;}
    const args=params(filters);
    if(before)args.set("before",String(before));
    wait(true);warn("");
    api<Page>(base+"?"+args.toString(),{signal:request.signal}).then(page=>{
      if(request.signal.aborted)return;
      show(old=>before&&old?{items:[...old.items,...page.items],more:page.more}:page);
    }).catch(e=>{if(!request.signal.aborted)warn(apiErrorMessage(e,"台账暂时无法读取。"));})
      .finally(()=>{if(!request.signal.aborted)wait(false);});
    return ()=>request.abort();
  },[base,query]);
  function apply(filters:Filters){
    select(filters);show(undefined);expand(undefined);tell("");ask({filters,before:0});
  }
  function update(row:Row,event:EventStatus){
    show(old=>old&&({...old,items:old.items.map(item=>item.id===row.id?{
      ...item,last_event_id:row.last_event_id,status:row.status,changes:row.changes,affected:row.affected,
    }:item)}));
    tell("已登记出稿 #"+row.id+" · "+labels[event]+(event===row.status?"":"（当前状态仍为"+labels[row.status]+"）"));
  }
  const description=[
    filter.evidence&&"证据 #"+filter.evidence,filter.review&&"复核 #"+filter.review,filter.issue&&"争点 #"+filter.issue,
    filter.source&&"法源 "+filter.source,filter.source_review&&"法源复核 #"+filter.source_review,
    filter.affected&&"仅受影响",filter.digest&&"文件摘要 "+filter.digest.slice(0,12)+"…",
  ].filter(Boolean).join(" · ");
  return <div className={styles.content}>
    <FilterBar preset={preset} apply={apply}/>
    <div className={styles.heading}>
      <b>{description||"本案全部出稿"}{result&&"　已列出 "+result.items.length+" 份"}</b>
      <button type="button" className="btn sm quiet" disabled={loading} onClick={()=>apply(filter)}><RefreshCw size={14}/>刷新台账</button>
    </div>
    {notice&&<p role="status"><Check size={14}/> {notice}</p>}
    {result?.items.map(row=><article className={styles.record} key={row.id} aria-label={"出稿 #"+row.id}>
      <header className={styles.heading}>
        <div className={styles.title}>
          <h3>出稿 #{row.id} · {row.title}</h3>
          <small>{time(row.created_at)} 生成</small>
        </div>
        <State row={row}/>
        {!row.damaged&&<button type="button" className="btn sm" aria-expanded={opened===row.id}
          onClick={()=>{expand(opened===row.id?undefined:row.id);tell("");}}>
          {opened===row.id?"收起出稿":"查看出稿与登记"}
        </button>}
      </header>
      {row.damaged?<p role="alert">记录校验异常，只展示摘要，无法查看正文和登记。</p>:
        row.changes.length>0&&<ul className={styles.changes}>{row.changes.map((line,i)=><li key={i}>{line}</li>)}</ul>}
      {row.docx_sha256&&<code>Word SHA-256　{row.docx_sha256}</code>}
      {opened===row.id&&!row.damaged&&<Details id={row.id} base={base} updated={update}/>}
    </article>)}
    {loading&&<small role="status">正在读取出稿记录…</small>}
    {error&&<p role="alert">{error}</p>}
    {!loading&&!error&&result&&!result.items.length&&<p role="status">{description?"没有符合条件的出稿。":"本案还没有对外出稿。"}</p>}
    {result?.more&&<div><button type="button" className="btn sm" disabled={loading}
      onClick={()=>ask({filters:filter,before:result.items.at(-1)!.id})}>加载更早出稿</button></div>}
  </div>;
}

function Ledger({caseId,revision}:{caseId:string;revision:number}){
  const [preset]=useState(()=>initial(caseId));
  const [open,toggle]=useState(!!preset);
  const initialRevision=useRef(revision);
  const root=useRef<HTMLElement>(null);
  useEffect(()=>{
    const jump=()=>{
      toggle(true);
      requestAnimationFrame(()=>root.current?.scrollIntoView({block:"start"}));
    };
    function hash(){if(window.location.hash==="#counsel-ledger")jump();}
    function click(e:MouseEvent){
      if(e.target instanceof Element&&e.target.closest('a[href="#counsel-ledger"]'))jump();
    }
    if(preset)jump();else hash();
    window.addEventListener("hashchange",hash);
    document.addEventListener("click",click);
    return ()=>{window.removeEventListener("hashchange",hash);document.removeEventListener("click",click);};
  },[preset]);
  return <section className={"ev-stage "+styles.ledger} id="counsel-ledger" ref={root} aria-label="对外出稿台账">
    <header className={styles.heading}>
      <div className={styles.title}><h2><BookOpenCheck size={19}/>对外出稿台账</h2>
        <small>记录实际生成的对外稿。生成文件不代表已经发送或送达。</small>
      </div>
      <button className="button-secondary" type="button" aria-expanded={open} onClick={()=>toggle(!open)}>
        <ChevronDown size={15}/>{open?"收起出稿台账":"打开出稿台账"}
      </button>
    </header>
    {open&&<Browser base={"/counsel/cases/"+caseId+"/releases"} preset={revision===initialRevision.current&&preset?preset:blank} key={revision}/>}
  </section>;
}

export function ReleaseLedger({caseId,revision}:{caseId:string;revision:number}){
  return caseId?<Ledger caseId={caseId} revision={revision} key={caseId}/>:null;
}
