"use client";

import { useEffect, useRef, useState } from "react";
import { FolderCheck, RefreshCw } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import type { Brief } from "./page";
import css from "./issue-sets.module.css";

type Member = Brief["selections"][number];
type Direction = "supports" | "refutes";
type Snapshot = {id:number; version:string; stale:boolean; evidence_ids:number[]; include_research:boolean};
type Option = {
  issue_id:number; title:string; basis:string; pending:number; stale_sources:number;
  choices:(Member & {name:string; direction: Direction})[];
  research:string|null;
  sources:{id:number;title:string;article:string;direction:Direction}[];
  saved:Snapshot|null;
};
type Overview = {issues:Option[]; unavailable:number};
export type SetReference = Pick<Snapshot, "id" | "version">;
export type Selection = Pick<Brief, "selections" | "research">;
const label = (dir:Direction) => dir === "supports" ? "支持" : "相反";

type Props = {
  caseId:string;
  records:Member[];
  locked:boolean;
  busy:boolean;
  selectionKey:string;
  apply:(result:Selection)=>void;
};

export function IssueSets({caseId, records, locked, busy, selectionKey, apply}:Props) {
  const root="/counsel/cases/"+caseId+"/collections";
  const [open,show]=useState(false);
  const [data,setData]=useState<Overview>();
  const [selected,select]=useState<number[]>([]);
  const [message,tell]=useState("");
  const [error,warn]=useState("");
  const [working,wait]=useState(false);
  const controller=useRef<AbortController|null>(null);
  const latest=useRef({apply, selectionKey});
  latest.current={apply, selectionKey};
  useEffect(()=>()=>controller.current?.abort(),[]);
  const chosen=(data?.issues??[]).flatMap(i=>i.saved && !i.saved.stale && selected.includes(i.saved.id)?[i.saved]:[]);
  const count=chosen.reduce((n,s)=>n+s.evidence_ids.length,0);
  const laws=chosen.filter(s=>s.include_research).length;
  const over=count>12||laws>6||chosen.length>32;

  async function run(work:(signal:AbortSignal)=>Promise<void>){
    controller.current?.abort();
    const ctrl=new AbortController();
    controller.current=ctrl;
    warn("");tell("");wait(true);
    try{await work(ctrl.signal);}
    catch(e){
      if(!ctrl.signal.aborted){
        warn(apiErrorMessage(e,"无法核对当前集合，请刷新集合后重试。"));
        select([]);setData(undefined);
      }
    }finally{if(!ctrl.signal.aborted)wait(false);}
  }
  async function refresh(signal:AbortSignal){
    const value=await api<Overview>(root,{signal,cache:"no-store"});
    if(!signal.aborted){setData(value);select([]);}
  }
  async function save(item:Option,ids:number[],include:boolean){
    await run(async signal=>{
      const result=await api<SetReference>(root,{method:"POST",signal,body:JSON.stringify({
        issue_id:item.issue_id, basis:item.basis,previous:item.saved?.id??0,
        evidence_ids:ids, include_research:include
      })});
      if(signal.aborted)return;
      await refresh(signal);
      if(!signal.aborted)tell("已保存集合 #"+result.id+"。勾选下方集合后可用于本次起草。");
    });
  }
  async function resolve(){
    await run(async signal=>{
      const refs=chosen.map(({id,version})=>({id,version}));
      const picks=await api<Selection>(root+"/resolve",{method:"POST",signal,body:JSON.stringify({collections:refs})});
      if(signal.aborted)return;
      if(picks.selections.some(s=>!records.some(r=>s.id===r.id&&s.version===r.version&&s.review_id===r.review_id))){
        warn("证据列表已变化，请先点击已采纳证据旁的「重新核验」。");return;
      }
      if(latest.current.selectionKey!==selectionKey){
        warn("核验期间起草选择或稿件已变化，已保留当前选择。请核对后重试。");return;
      }
      latest.current.apply(picks);
    });
  }

  return <section className={css.wrap} aria-label="争点引用集合">
    <div className={css.bar}>
      <h2><FolderCheck size={18}/>争点引用集合</h2>
      <button type="button" className="btn quiet sm" disabled={busy||working} aria-expanded={open}
        onClick={()=>{show(!open);if(!open)void run(refresh);}}>{open?"收起集合":"打开引用集合"}</button>
    </div>
    {open&&<>
      <div className={css.bar}>
        <small>按争点保存证据与法源的复核版本。集合不会自动采纳任何材料。</small>
        <button type="button" className="btn quiet sm" disabled={busy||working}
          onClick={()=>void run(refresh)}><RefreshCw size={14}/>刷新集合</button>
      </div>
      {(working||message)&&<p role="status">{working?"正在核对复核版本…":message}</p>}
      {error&&<p role="alert">{error}</p>}
      {data&&<>
        {data.unavailable>0&&<p>另有 {data.unavailable} 个争点已失效，原集合停用。</p>}
        {!data.issues.length&&<p>请在「软件争点研究」中新增或确认争点，再刷新集合。</p>}
        {data.issues.length>0&&<fieldset disabled={working||busy||locked} className={css.grid}>
          {data.issues.map(i=><Editor key={i.basis+":"+(i.saved?.id??0)} issue={i} save={save}/>)}
          <h3>选择本稿引用的集合</h3>
          {!data.issues.some(i=>i.saved&&!i.saved.stale)&&<small>暂无可用集合。请展开争点并选择复核材料。</small>}
          {data.issues.map(({saved:s,title})=>s&&!s.stale&&<label key={s.id} className={css.option}>
            <input type="checkbox" checked={selected.includes(s.id)}
              onChange={event=>select(event.target.checked?[...selected,s.id]:selected.filter(id=>id!==s.id))}/>
            <span>使用集合 #{s.id} · {title}<small>{s.evidence_ids.length} 项代码证据{s.include_research?" · 含法源研究":""}</small></span>
          </label>)}
          {chosen.length>0&&<>
            <p>将替换当前起草选择，共 {count} 项证据、{laws} 个研究争点。委托信息保留。</p>
            {over&&<p role="alert">一次最多 12 项证据、6 个研究争点和 32 个集合。请减少选择或分批起草。</p>}
            <button type="button" className="button-secondary" disabled={over} onClick={()=>void resolve()}>核验并替换起草选择</button>
          </>}
        </fieldset>}
        {locked&&<small>已有建议或初稿时集合只读。请先保存当前文字，再调整起草材料。</small>}
      </>}
    </>}
  </section>;
}

function Editor({issue:i,save}:{issue:Option;save:(i:Option,ids:number[],law:boolean)=>Promise<void>}){
  const [ids,set]=useState<number[]>(i.saved?.evidence_ids??[]);
  const [include,check]=useState(i.saved?.include_research??false);
  return <details className={css.item}>
    <summary>争点 #{i.issue_id} · {i.title}　{i.saved?.stale?"需重核":i.saved?"集合 #"+i.saved.id:"未保存"}</summary>
    <div className={css.grid}>
      {i.saved?.stale&&<p>争点、材料或复核版本已变化。旧集合已停用，请逐项重选后另存。</p>}
      <small>仅列出在软件比对中已关联此争点并复核方向的区间或演变证据，以及本争点已采纳的法源。</small>
      {(i.pending>0||i.stale_sources>0)&&<p>尚待核对 {i.pending} 项，过期法源 {i.stale_sources} 条。待核内容不参与选择。</p>}
      {i.choices.map(c=><label key={c.id} className={css.option}>
        <input type="checkbox" checked={ids.includes(c.id)} onChange={e=>set(e.target.checked?[...ids,c.id]:ids.filter(id=>id!==c.id))}/>
        <span>{label(c.direction)}证据 #{c.id} · {c.name}<small>复核 #{c.review_id}</small></span>
      </label>)}
      {i.research&&<label className={css.option}>
        <input type="checkbox" checked={include} onChange={e=>check(e.target.checked)}/>
        <span>整组法源研究 · {i.sources.length} 条
          {i.sources.map(s=><small key={s.id}>{label(s.direction)} · {s.title} {s.article} · 复核 #{s.id}</small>)}
        </span>
      </label>}
      {!i.choices.length&&!i.research?<p>暂无可用材料。完成复核后请刷新集合。</p>:
        <button type="button" className="btn sm" disabled={(!include&&!ids.length)||ids.length>500}
          onClick={()=>void save(i,ids,include)}>{i.saved?"另存为新版本":"保存引用集合"}</button>}
      {ids.length>12&&<p>单个集合最多保存 500 项。起草时最多使用 12 项，请按需缩小范围。</p>}
    </div>
  </details>;
}
