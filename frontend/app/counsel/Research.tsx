"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, BookOpen, Check, RefreshCw, Search } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import css from "./research.module.css";

export type ResearchSelection = {issue_id:number;version:string};
type Direction = "supports"|"refutes"|"pending"|"withdrawn";
type Source = {
  id:string; kind:"law"|"case"; title:string; article:string; authority:string; date:string;
  version:string; date_kind:string; url:string; sha256:string; text:string; excerpt:string;
  start:number; end:number; locator:string; number:string; checked_at:string; version_key?:string;
};
type Decision = {
  review_id:number; source_id:string; source?:Source; direction:Direction|"invalid"; time:string;
  note:string; reviewer:string; query:string; cutoff?:string; stale:boolean;
};
type Adopted = Source & Pick<Decision,"review_id"|"direction"|"reviewer"|"note">;
type Position = {name:string;direction:Direction|"none";basis:string;note:string;evidence_id:number;stale:boolean};
type Issue = ResearchSelection & {
  title:string; description:string; basis:string; facts:string[]; supports:string[]; refutes:string[];
  pending:string[]; gaps:string[]; positions:Position[]; sources:Adopted[]; stale:string[]; history:Decision[];
  history_refs?:{case_id:number;artifact_id:number;review_id:number;direction:"supports"|"refutes";scope:string}[];
  selectable:boolean;
};
type Overview = {available_facts:{id:string;text:string}[];issues:Issue[];laws:number;cases:number;mode:string};
export type ResearchBlock = Pick<Issue,"title"|"facts"|"supports"|"refutes"|"pending"|"gaps"|"sources"|"issue_id"|"history_refs"> & {
  key:string; text:string; warnings:string[]; blocked:boolean;
};
export type ResearchFinding = {key:string;line:number;message:string;state:"exact"|"verify"|"conflict"};
const labels={supports:"支持",refutes:"反向",pending:"待核实",withdrawn:"已撤回",invalid:"记录异常",none:"未关联"};
const send = <T,>(url:string,body:unknown,method="POST")=>api<T>(url,{method,body:JSON.stringify(body),cache:"no-store"});
type Operation = (work:()=>Promise<void>)=>Promise<void>;

function MaterialList({item}:{item:Pick<Issue,"facts"|"supports"|"refutes"|"pending"|"gaps"|"history_refs">}){
  return <div className={css.materials}>
    {([["facts","已确认事实"],["supports","支持材料"],["refutes","反向材料"],["pending","待核实"],["gaps","待补项"]] as const).map(([key,title])=>
      <section key={key} data-kind={key}>
        <h4>{title} · {item[key].length}</h4>
        {item[key].map((s,i)=><p key={i}>{s}</p>)}
        {item.history_refs?.filter(ref=>ref.direction===key).map(ref=><details key={ref.artifact_id}>
          <summary>演变证据 #{ref.artifact_id} · 复核范围</summary>
          <p>{ref.scope}</p>
          <a href={"/software-comparison?case="+ref.case_id+"&history="+ref.artifact_id} target="_blank" rel="noopener noreferrer">回查演变记录 <ArrowUpRight size={14}/></a>
        </details>)}
      </section>
    )}
  </div>;
}

function SourceInfo({source:s,span}:{source:Source;span?:[number,number]}){
  const chars=Array.from(s.text),[a,b]=span??[s.start,s.end];
  return <div className={css.citation}>
    <strong>{s.title} · {s.article}</strong>
    <small>{s.authority} · {s.version} · {s.date_kind||"发布"}于 {s.date}</small>
    <blockquote>{chars.slice(a,b).join("")}</blockquote>
    <div className={css.actions}>
      <a href={s.url} rel="noopener noreferrer" referrerPolicy="no-referrer" target="_blank">打开官方原文 <ArrowUpRight size={14}/></a>
      <small>{s.kind==="law"?"法条":"案例参考"} · 本地原文第 {a+1}–{b} 字</small>
    </div>
    <details><summary>核对上下文与版本</summary>
      <p>{chars.slice(0,a).join("")}<mark>{chars.slice(a,b).join("")}</mark>{chars.slice(b).join("")}</p>
      <small>{s.locator} · 核对日期 {s.checked_at}</small>
      <code>SHA-256　{s.sha256}</code>
    </details>
  </div>;
}

function EvidenceLink({item,run,base,refresh}:{item:Issue;run:Operation;base:string;refresh:()=>Promise<void>}){
  const [id,select]=useState(0);
  const row=item.positions.find(p=>p.evidence_id===id)??item.positions[0];
  if(!row)return null;
  return <details className={css.section}><summary>核对本案证据关系 · {item.positions.length}</summary>
    <label className="field"><span>证据表条目</span>
      <select value={row.evidence_id} onChange={e=>select(Number(e.target.value))}>
        {item.positions.map(p=><option key={p.evidence_id} value={p.evidence_id}>{p.name} · {labels[p.direction]}</option>)}
      </select></label>
    <LinkForm key={row.evidence_id+row.basis+row.direction} issue={item} row={row} run={run} base={base} refresh={refresh}/>
  </details>;
}

function LinkForm({issue,row,run,base,refresh}:{issue:Issue;row:Position;run:Operation;base:string;refresh:()=>Promise<void>}){
  const [direction,direct]=useState<string>(row.direction);
  const [note,write]=useState(row.note);
  return <>
    {row.stale&&<p role="status">证据或争点已修改，请重新核实。</p>}
    <label className="field">与争点的关系<select value={direction} onChange={e=>direct(e.target.value)}>
      {(["none","supports","refutes","pending"] as const).map(k=><option key={k} value={k}>{labels[k]}</option>)}
    </select></label>
    <label className="field">关联说明<input value={note} onChange={e=>write(e.target.value)} maxLength={1000}/></label>
    <small>更新关系后，已采纳的研究需重新复核。</small>
    <button type="button" className="btn sm" onClick={()=>void run(async()=>{
      await send(base+"/evidence-gaps/"+issue.issue_id+"/"+row.evidence_id,{basis:row.basis,direction,note},"PUT");
      await refresh();
    })}>保存证据关系</button>
  </>;
}

type Results = {refinements:string[];items:Source[];query:string;cutoff:string};
type Target = {source:Source; query:string;cutoff:string; previous:number;withdraw:boolean};
function DecisionForm({target,item,base,run,after,close}:{
  target:Target;item:Issue;base:string;run:Operation;after:()=>Promise<void>;close:()=>void;
}){
  const {source:s,withdraw}=target;
  const [direction,direct]=useState<Direction>(withdraw?"withdrawn":"pending");
  const [reviewer,identify]=useState("");
  const [note,annotate]=useState("");
  const [confirmed,confirm]=useState(false);
  const [span,choose]=useState<[number,number]>([s.start,s.end]);
  const ref=useRef<HTMLTextAreaElement>(null);
  const [error,showError]=useState("");
  function pick(){
    const el=ref.current;
    if(!el)return;
    const value=el.value.slice(el.selectionStart,el.selectionEnd);
    if(Array.from(value.trim()).length<4 || Array.from(value).length>1500){
      showError("请在原文中选中 4 至 1500 个字符。");return;
    }
    showError("");
    const start=Array.from(el.value.slice(0,el.selectionStart)).length;
    choose([start,start+Array.from(value).length]);confirm(false);
  }
  return <section className={css.decision} aria-label="复核摘录">
    <header className={css.actions}><h3>{withdraw?"撤回研究记录":"原文复核"}</h3><button type="button" className="btn sm quiet" onClick={close}>取消复核</button></header>
    <SourceInfo source={s} span={span}/>
    {!withdraw&&<>
      <details><summary>从上下文重新选取摘录</summary>
        <textarea className={css.original} readOnly ref={ref} value={s.text} aria-label="可选取的官方原文" rows={7}/>
        <div className={css.actions}><button type="button" className="btn sm" onClick={pick}>采用选中文字</button>
          <button type="button" className="btn sm quiet" onClick={()=>{choose([s.start,s.end]);confirm(false);showError("");}}>恢复建议摘录</button></div>
        {error&&<p role="alert">{error}</p>}
      </details>
      <label className="field">对当前争点的作用<select value={direction} onChange={e=>{direct(e.target.value as Direction);confirm(false);}}>
        <option value="pending">待核实，暂不引用</option><option value="supports">采纳为支持依据</option><option value="refutes">采纳为反向依据</option>
      </select></label>
    </>}
    <label className="field">法源复核人<input value={reviewer} maxLength={100} onChange={e=>identify(e.target.value)}/></label>
    <label className="field">律师意见与适用限制<textarea value={note} rows={3} maxLength={1000} onChange={e=>annotate(e.target.value)} placeholder={withdraw?"说明撤回原因":"说明与争点的关系。仅用于内部审阅。"}/></label>
    <label className={css.tick}><input type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>
      {withdraw?"我确认撤回此记录，依据旧版生成的初稿将需要重审":"我已核对官方出处、原文区间、适用时间与证明方向"}</label>
    <button type="button" className="button-primary" disabled={!confirmed||!reviewer.trim()||!note.trim()} onClick={()=>void run(async()=>{
      await send(base+"/"+item.issue_id+"/reviews",{
        basis:item.basis,source_id:s.id,previous:target.previous,direction,reviewer,note,confirmed,
        ...(withdraw?{}:{query:target.query,cutoff:target.cutoff||null,version_key:s.version_key,start:span[0],end:span[1]}),
      });
      await after();close();
    })}>{withdraw?"确认撤回记录":"保存法源复核"}</button>
  </section>;
}

function Investigation({base,item,run,refresh,selected,toggle,limit,caseId}:{
  base:string;item:Issue;run:Operation;refresh:()=>Promise<void>;selected:boolean;toggle:()=>void;limit:boolean;caseId:string;
}){
  const ledger="/counsel?case="+caseId+"&issue="+item.issue_id+"&ledger=1";
  const reviewed=(h:Decision)=>(h.direction==="supports"||h.direction==="refutes")&&
    <a href={ledger+"&source="+encodeURIComponent(h.source_id)+"&source_review_id="+h.review_id} target="_blank" rel="noopener noreferrer">
      反查法源复核 #{h.review_id} 的出稿 <ArrowUpRight size={14}/>
    </a>;
  const [query,write]=useState(item.title);
  const [cutoff,setCutoff]=useState("");
  const [results,display]=useState<Results>();
  const [target,select]=useState<Target>();
  const form=useRef<HTMLDivElement>(null);
  const latest=item.history.filter((d,i,list)=>list.findIndex(o=>o.source_id===d.source_id)===i);
  function focus(t:Target){
    select(t);requestAnimationFrame(()=>form.current?.scrollIntoView({block:"start",behavior:"smooth"}));
  }
  function search(q=query,at=cutoff){
    write(q);setCutoff(at);display(undefined);select(undefined);
    void run(async()=>{
      const result=await send<Pick<Results,"items"|"refinements">>(base+"/"+item.issue_id+"/search",{query:q,cutoff:at||null,basis:item.basis});
      display({items:result.items,refinements:result.refinements,query:q,cutoff:at});
    });
  }
  return <div className={css.columns}>
    <div className={css.side}>
      <h3>{item.title}</h3>
      <div><a href={ledger} target="_blank" rel="noopener noreferrer">反查本争点的出稿记录 <ArrowUpRight size={14}/></a></div>
      {item.description&&<p>{item.description}</p>}
      <MaterialList item={item}/>
      <EvidenceLink base={base.split("/software-research")[0]} item={item} run={run} refresh={refresh}/>
      <div className={css.section}>
        <h3>已采纳 {item.sources.length} 条</h3>
        {!!item.stale.length&&<p role="alert">有 {item.stale.length} 条记录需要重核。请重新检索采纳或撤回过期项。</p>}
        {latest.map(h=><section key={h.review_id} className={css.saved}>
          <strong>{h.stale&&h.direction!=="withdrawn"?"待重核 · ":""}{labels[h.direction]} · {h.source?.title??h.source_id} {h.source?.article}</strong>
          {h.source&&<details><summary>查看摘录与意见</summary><SourceInfo source={h.source}/><p>{h.reviewer} · {h.note}</p></details>}
          <div className={css.actions}>
            {h.query&&<button className="btn sm quiet" type="button" onClick={()=>search(h.query,h.cutoff??"")}>按原问题重查</button>}
            {h.source&&h.direction!=="withdrawn"&&<button type="button" className="btn sm quiet" onClick={()=>focus({source:h.source!,query:h.query,cutoff:h.cutoff??"",previous:h.review_id,withdraw:true})}>撤回此项</button>}
            <a href={ledger+"&source="+encodeURIComponent(h.source_id)} target="_blank" rel="noopener noreferrer">
              反查此法源的出稿记录 <ArrowUpRight size={14}/>
            </a>
            {reviewed(h)}
          </div>
        </section>)}
        {!latest.length&&<small>检索结果仅供挑选。采纳时请同时核实限制条件和对方可能援引的依据。</small>}
        {!!item.history.length&&<details><summary>复核历史 · {item.history.length}</summary>
          {item.history.map(h=><details key={h.review_id}><summary>#{h.review_id} · {labels[h.direction]} · {h.reviewer}</summary>
            <small>{new Date(h.time).toLocaleString("zh-CN")} · {h.query}</small>
            {reviewed(h)}
            {h.source&&<SourceInfo source={h.source}/>}<p>{h.note}</p>
          </details>)}
        </details>}
        <label className={css.tick}><input type="checkbox" checked={selected} disabled={!selected&&(!item.selectable||limit)} onChange={toggle}/>
          用于本次起草</label>
        {selected&&<small>将带入本争点全部已采纳的支持及反向出处。请在下方填写委托并生成建议。</small>}
      </div>
    </div>
    <div className={css.search}>
      <div className={css.filters}>
        <label className="field"><span>研究问题</span><input value={query} onChange={e=>write(e.target.value)} maxLength={500}
          onKeyDown={e=>{if(e.key==="Enter"&&!e.nativeEvent.isComposing&&query.trim()){e.preventDefault();search();}}}/></label>
        <label className="field"><span>施行或发布截至</span><input type="date" value={cutoff} onChange={e=>setCutoff(e.target.value)}/></label>
        <button type="button" className="button-primary" disabled={!query.trim()} onClick={()=>search()}><Search size={15}/>检索法源</button>
      </div>
      <small>仅检索本地收录内容。日期只筛选该版本施行日或案例发布日期，历史有效性仍需核实。</small>
      <div ref={form} className={css.anchor}>
        {target&&<DecisionForm key={target.source.id+":"+target.previous+":"+target.withdraw} item={item} target={target} run={run} base={base} close={()=>select(undefined)} after={refresh}/>}
      </div>
      {results?<div className={css.results}>
        <h3>「{results.query}」 · {results.items.length} 条候选</h3>
        {results.cutoff&&<small>截至 {results.cutoff}</small>}
        {!results.items.length&&<p role="status">本地目录未找到有充分依据的摘录。请核对日期、换用更具体的争点或另查官方来源。</p>}
        {!!results.refinements?.length&&<div className={css.actions}><small>改查较窄的问题</small>
          {results.refinements.map(q=><button type="button" className="btn sm" key={q} onClick={()=>search(q,results.cutoff)}>{q}</button>)}
        </div>}
        {results.items.map(s=>{
          const last=latest.find(h=>h.source_id===s.id);
          return <article key={s.id}>
            <SourceInfo source={s}/>
            <div className={css.actions}>
              <button className="button-secondary" type="button" onClick={()=>focus({source:s,query:results.query,cutoff:results.cutoff,previous:last?.review_id??0,withdraw:false})}>复核此摘录</button>
              {last&&<small>上次决定 · {labels[last.direction]} #{last.review_id}</small>}
            </div>
          </article>;
        })}
      </div>:<div className={css.help}><h3>从一个具体问题开始</h3><p>可以分别检索约定归属、独立开发或表达方式有限等问题。对照适用条件和例外，再决定每段原文对本争点的作用。</p></div>}
    </div>
  </div>;
}

export function ResearchDesk({caseId,chosen,change,locked,busy,revise}:{
  caseId:string;chosen:ResearchSelection[];change:(r:ResearchSelection[])=>void;locked:boolean;busy:boolean;revise:()=>void;
}){
  const url="/cases/"+caseId+"/software-research";
  const [open,setOpen]=useState(false);
  const [data,setData]=useState<Overview>();
  const [id,setId]=useState(0);
  const [title,type]=useState("");
  const [factIds,link]=useState<string[]>([]);
  const [error,warn]=useState("");
  const [waiting,wait]=useState(false);
  const [notice,tell]=useState("");
  const controller=useRef<AbortController|null>(null);
  const item=id ? data?.issues.find(i=>i.issue_id===id) : data?.issues[0];
  useEffect(()=>{
    const params=new URLSearchParams(window.location.search);
    if(params.get("case")===caseId&&params.has("issue")&&params.get("ledger")!=="1"){
      setId(Number(params.get("issue")));setOpen(true);
    }
    return ()=>controller.current?.abort();
  },[caseId]);
  const run:Operation=async work=>{
    wait(true);warn("");tell("");
    try{await work();}catch(e){warn(apiErrorMessage(e,"读取失败，请刷新争点后再试。"));}
    finally{wait(false);}
  };
  async function load(){
    controller.current?.abort();
    const request=new AbortController();
    controller.current=request;
    const result=await api<Overview>(url,{signal:request.signal,cache:"no-store"});
    if(request.signal.aborted)return;
    setData(result);
  }
  useEffect(()=>{
    if(open)void run(load);
  },[open,url]);
  const outdated=!!data&&chosen.some(s=>!data.issues.some(i=>i.issue_id===s.issue_id&&i.selectable&&i.version===s.version));
  const used=chosen.find(s=>s.issue_id===item?.issue_id&&s.version===item?.version);
  async function refresh(){
    await load();tell("已保存。请核对当前争点和起草选择。");
  }
  function toggle(){
    if(!item)return;
    const remaining=chosen.filter(s=>s.issue_id!==item.issue_id);
    change(used?remaining:[...remaining,{issue_id:item.issue_id,version:item.version}]);
  }
  return <section id="issue-desk" className={"ev-stage "+css.desk} aria-label="软件争点研究">
    <header className={css.heading}>
      <div><h2><BookOpen size={19}/>软件争点研究</h2>
        <small>法条与案例 · 已选 {chosen.length} / 6 个争点{data?" · 本地收录 "+data.laws+" 条规范、"+data.cases+" 个案例":""}</small></div>
      <div className={css.actions}>
        {open&&<button type="button" className="btn sm quiet" disabled={waiting||busy} onClick={()=>void run(load)}><RefreshCw size={14}/>刷新争点</button>}
        <button type="button" className="button-secondary" aria-expanded={open} disabled={waiting||busy} onClick={()=>setOpen(!open)}>{open?"收起研究":"打开争点研究"}</button>
      </div>
    </header>
    {outdated&&<p className="ban" role="alert">已选争点有新版本。请重新勾选需要引用的研究。
      {!locked&&<button type="button" className="btn sm" onClick={()=>change([])}>清除研究选择</button>}</p>}
    {open&&<>
      {error&&<p role="alert" className="ban">{error}</p>}
      {notice&&<p role="status">{notice}</p>}
      {waiting&&<small role="status">正在核对本案研究…</small>}
      {locked?<div className={css.actions}><small>更换法源需要重新生成建议。历史初稿会保留。</small>
        <button className="btn sm" disabled={busy} type="button" onClick={revise}>调整研究与委托</button></div>:
      data&&<fieldset disabled={waiting||busy} className={css.controls}>
        <div className={css.actions}>
          {id>0&&!item&&<p role="alert">原争点已删除或版本已变更，请另选本案争点。</p>}
          {data.issues.length>0&&<label className={"field "+css.select}>本案已确认争点
            <select value={item?.issue_id??""} onChange={e=>{setId(Number(e.target.value));warn("");tell("");}}>
              {!item&&<option value="">请选择争点</option>}
              {data.issues.map(i=><option key={i.issue_id} value={i.issue_id}>
                {chosen.some(s=>s.issue_id===i.issue_id)?"✓ ":""}{i.title} · {i.sources.length} 条已采纳
              </option>)}
            </select></label>}
          <details key={item?"add":"first"} open={!item||undefined} className={css.add}>
            <summary>新增并确认争点</summary>
            <label className="field">软件争点标题<input value={title} maxLength={220} onChange={e=>type(e.target.value)} placeholder="例如 委托开发合同未约定软件著作权归属"/></label>
            {!!data.available_facts?.length&&<details><summary>关联已确认事实 · 已选 {factIds.length} 项</summary>
              {data.available_facts.map(f=><label key={f.id} className={css.tick}>
                <input type="checkbox" checked={factIds.includes(f.id)}
                  onChange={e=>link(e.target.checked?[...factIds,f.id]:factIds.filter(i=>i!==f.id))}/>
                <span>事实 #{f.id}　{f.text}</span>
              </label>)}
            </details>}
            <small>将保存为本案人工确认的争点。AI 案件须先确认事实。</small>
            <button type="button" className="btn sm" disabled={!title.trim()} onClick={()=>void run(async()=>{
              const result=await send<{id:number}>("/cases/"+caseId+"/issues",{title:title.trim(),related_fact_ids:factIds,reason:"在律师工作台确认软件研究问题",issue_type:"软件纠纷"});
              type("");link([]);setId(result.id);await refresh();
            })}>确认添加到本案</button>
          </details>
        </div>
        {!item?<small>先在案件中确认争点，或在这里新增争点。检索结果仅供本次挑选，复核记录按争点保存。</small>:
        <Investigation key={item.issue_id+":"+item.basis} caseId={caseId} item={item} base={url} run={run} refresh={refresh}
          selected={!!used} limit={chosen.length>=6&&!chosen.some(s=>s.issue_id===item.issue_id)} toggle={toggle}/>}
      </fieldset>}

    </>}
  </section>;
}

export function ResearchPlan({blocks,findings,text,locate,insert,disabled}:{
  blocks:ResearchBlock[];findings?:ResearchFinding[];text?:string;locate:(n:number)=>void;
  insert:(s:string)=>void;disabled:boolean;
}){
  if(!blocks.length&&!findings?.length)return null;
  return <section className={"ev-stage "+css.plan} aria-label="争点与引用">
    <h2>争点与引用</h2>
    {findings?.filter(f=>f.state!=="exact").map((f,i)=><button className={css.finding} type="button" key={i}
      disabled={disabled} onClick={()=>locate(f.line)}>第 {f.line} 行 · {f.message}</button>)}
    {blocks.map(b=>{
      const lines=text?.split("\n")??[];
      const head=b.text.split("\n")[0];
      const start=lines.findIndex(l=>l===head);
      const same=text?.includes(b.text);
      return <div className={css.section} key={b.key}>
        <h3>#{b.issue_id}　{b.title}</h3>
        {b.warnings.map(s=><p key={s} className="ban">{s}</p>)}
        <MaterialList item={b}/>
        {b.sources.map(s=><details key={s.id}><summary>{labels[s.direction]} · {s.title} {s.article}</summary>
          <SourceInfo source={s}/><small>复核 #{s.review_id} · {s.reviewer}</small><p>律师意见　{s.note}</p>
        </details>)}
        <details><summary>查看已采纳的拟写段落</summary><p>{b.text}</p></details>
        {text!==undefined&&<div className={css.actions}>
          {start>=0&&<button className="btn sm" type="button" disabled={disabled} onClick={()=>locate(start+1)}>定位到正文</button>}
          {!same&&<button type="button" className="btn sm" disabled={disabled} onClick={()=>insert(b.text)}>
            插入已采纳原段落</button>}
          {same&&<small><Check size={14}/> 引文与原段落一致</small>}
          {!same&&<small>插入后请清理重复或改写过的引用，再检查全文。</small>}
        </div>}
      </div>;
    })}
  </section>;
}
