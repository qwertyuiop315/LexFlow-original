"use client";

import { createContext, useEffect, useRef, useState } from "react";
import { Download, GitBranch, GitMerge, RefreshCw } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import { ArchiveSelection, type Selection, MAX_SELECTIONS } from "./HistoryReview";
import ui from "./repository-index.module.css";
import desk from "./desk.module.css";
import css from "./evolution.module.css";

export type Seed = {side:string; batch:string; path:string; digest:string; start:number; end:number};
export const StartHistory = createContext<(where:Seed)=>void>(()=>{});
type FileRef = Omit<Seed,"start"|"end"> & {file_id:number};
type Preview = FileRef & {start:number;end:number;total:number;text:string};
type Git = {parents:string[];committed:string;response_sha256:string};
type Version = {
  id:string;side:string;label:string;source:string;batches:{batch:string;sha256:string|null}[];
  files:number;size:number;ignored:number;commit:string|null;url:string|null;git:Git|null;incomplete:boolean;
};
type Saved={sha:string;title:string;revision:number;created:string};
type Catalog={versions:Version[];revision:number;saved:Saved[]};
type Plan={id:string;kind:string;observed:string|null;reference:string;parents:string[];gap:boolean};
type Hit=FileRef & {name:string;start:number;end:number;coverage:number;matched_tokens:number;method:string;
  ranges:{left:[number,number];right:[number,number]}[]};
type Observation=Version & Plan & {
  coverage:number;missing:string[];warnings:string[];hits:Hit[];limited:boolean;
  distributed:boolean;repeated:boolean;limitations:Record<string,number>;processed:number;
  samples:{path:string;reasons:string[]}[];
};
type Body={title:string;revision:number;file_id:number;digest:string;start:number;end:number;nodes:Plan[]};
type Report={
  engine:string;matcher:string;parser:string;index_id:string;revision:number;
  versions:Observation[];plan:Body;anchor:Seed & {file_id:number;name:string;version:string};
  edges:{parent:string;child:string;events:string[];basis:string}[]; first:string[];first_complete:string[];
  stats:{files:number;positions:number;unique_scans:number;ignored:number};notice:string;
};
type Result={sha:string;report:Report;stale?:boolean};
const sides:Record<string,string>={A:"作品 A",B:"作品 B",U:"共同上游"};
const methods:Record<string,string>={exact:"文字一致",normalized:"归一化对应",partial:"局部对应"};
const kinds:Record<string,string>={snapshot:"代码快照",release:"发布包",delivery:"交付记录",commit:"Git 提交"};
const label=(v:Version)=>sides[v.side]+" · "+v.label;
const pct=(v:number)=>(100*v).toFixed(1).replace(/\.0$/,"")+"%";
const location=(f:Seed)=>f.path+" · L"+f.start+"–"+f.end;
const message=(e:unknown)=>apiErrorMessage(e,"无法读取版本信息，请刷新本案索引后重试。");
function initial(v:Version):Plan {
  return {id:v.id,kind:v.commit?"commit":"snapshot",observed:null,reference:"",parents:[],gap:false};
}
function post<T>(path:string,body:unknown,signal?:AbortSignal) {
  return api<T>(path,{method:"POST",body:JSON.stringify(body),signal});
}
function read(url:string,revision:number,file:FileRef,start:number,end:number,signal:AbortSignal) {
  return post<Preview>(url+"/preview",{revision,file_id:file.file_id,digest:file.digest,start,end},signal);
}
function download(data:Result) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const link=document.createElement("a");
  link.href=url;link.download="LexFlow-history-"+data.sha.slice(0,12)+".json";
  document.body.appendChild(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function Source({item,ranges,name}:{item:Preview;ranges:[number,number][];name:string}) {
  return <div className={css.code}>
    <strong>{name}</strong>
    <code>{location(item)}</code>
    <pre tabIndex={0} aria-label={name}>{item.text.split("\n").map((s,i)=>{
      const line=item.start+i;
      return <span key={line} data-hit={ranges.some(([a,b])=>line>=a&&line<=b)}><i>{line}</i>{s}</span>;
    })}</pre>
    <small>SHA-256　{item.digest}</small>
  </div>;
}

function Compare({url,report,hit}:{url:string;report:Report;hit:Hit}) {
  const [pair,show]=useState<Preview[]>();
  const [error,warn]=useState("");
  const [pick,choose]=useState(0);
  useEffect(()=>{
    const request=new AbortController(),a=report.anchor,span=hit.ranges[pick].right;
    const start=Math.max(hit.start,span[0]-4);
    show(undefined);warn("");
    Promise.all([
      read(url,report.revision,a,a.start,a.end,request.signal),
      read(url,report.revision,hit,start,Math.min(hit.end,start+299),request.signal),
    ]).then(data=>{if(!request.signal.aborted)show(data);})
      .catch(e=>{if(!request.signal.aborted)warn(message(e));});
    return ()=>request.abort();
  },[url,report,hit,pick]);
  return <div className={desk.stack}>
    <div className={ui.actions}>
      {hit.ranges.map((r,i)=><button key={i} className="btn sm" type="button" aria-pressed={pick===i}
        onClick={()=>choose(i)}>所选 L{r.left.join("–")} ↔ L{r.right.join("–")}</button>)}
    </div>
    {error?<p role="alert">{error}</p>:pair?<div className={desk.windows}>
      <Source item={pair[0]} ranges={hit.ranges.map(r=>r.left)} name="所选原文"/>
      <Source item={pair[1]} ranges={hit.ranges.map(r=>r.right)} name="版本原文"/>
    </div>:<small role="status">正在检查原件摘要…</small>}
    <small>高亮表示对应词元所在行。目标原文从所选对应位置附近展示，单次预览最多 300 行。</small>
  </div>;
}

function Timeline({data,url,canSave,save,busy}:{data:Result;url:string;canSave:boolean;save:()=>void;busy:boolean}) {
  const [chosen,choose]=useState("");
  const [selected,setSelected]=useState<Selection[]>([]);
  const {report:r}=data;
  const selectable=r.versions.some(v=>v.id!==r.anchor.version&&v.hits.length>0);
  const archive=!data.stale&&!canSave&&selectable;
  const unselect=(version:string,position:number)=>setSelected(items=>items.filter(p=>p.version!==version||p.position!==position));
  const names=new Map(r.versions.map(v=>[v.id,label(v)]));
  return <section className={css.result} aria-label="片段演变结果">
    <div className={desk.row}><h4>{r.plan.title || "片段演变结果"}</h4>
      <div className={ui.actions}>
        {canSave&&<button type="button" className="button-secondary" onClick={save} disabled={busy}>保存追踪记录</button>}
        <button type="button" className="btn sm" onClick={()=>download(data)}><Download/>导出演变 JSON</button>
      </div>
    </div>
    {data.stale&&<p role="alert">材料、提交信息或规则已更新。仅供回看，不能对照当前原件。</p>}
    <code>{names.get(r.anchor.version)} · {location(r.anchor)} · {r.anchor.name||"所选片段"}</code>
    <div className={css.summary}>
      <strong>最早定位到部分或全部片段</strong>
      <b>{r.first.map(id=>names.get(id)+"（"+pct(r.versions.find(v=>v.id===id)!.coverage)+"）").join("、")}</b>
      <strong>最早覆盖全部所选有效词元</strong>
      <b>{r.first_complete.map(id=>names.get(id)).join("、")||"当前范围未见全覆盖"}</b>
      <small>以已知前序关系为准。全部词元可能分布在不同位置，仍需核对完整性和上下文。</small>
      <small>{r.first.length>1?"存在多个分支或未关联的版本，无法确定唯一先后。":""}{r.notice}</small>
    </div>
    <div className={ui.stats}>
      <div>选中版本<strong>{r.versions.length}</strong></div>
      <div>有对应的版本<strong>{r.versions.filter(v=>v.hits.length>0).length}</strong></div>
      <div>待核位置<strong>{r.stats.positions}</strong></div>
      <div>有缺口的版本<strong>{r.versions.filter(v=>v.limited).length}</strong></div>
    </div>
    <small>纳入 {r.stats.files} 份源码，按内容和扩展名复用后扫描 {r.stats.unique_scans} 份。覆盖率按所选有效词元的并集计算。多处出现仅表示复现。</small>
    {!data.stale&&<small>{!selectable?"其他版本暂无命中，无法加入演变复核。":canSave?"保存追踪记录后，可勾选其他版本的具体位置加入本案复核。":
      "锚点已自动带入。请勾选其他版本中需要复核的位置，在列表下方加入本案。每份证据最多 12 处。"}</small>}
    <ol className={css.track}>
      {r.versions.map(v=><li key={v.id} data-found={!!v.hits.length}>
        <div className={desk.row}>
          <strong>{label(v)}</strong>
          <span className={css.tag}>{kinds[v.kind]} · {v.observed||"日期未录"}</span>
        </div>
        {v.reference&&<p>{v.reference}</p>}
        {v.commit&&<code>{v.commit}</code>}
        {r.edges.filter(e=>e.child===v.id).map(e=>
          <div className={css.edge} key={e.parent}><GitMerge size={16}/>
            <span>{e.basis==="git"?"父提交":"记录的前序"} {names.get(e.parent)}　{e.events.join(" · ")}</span>
          </div>)}
        {v.parents.length===0&&<small>{v.git&&!v.missing.length?"Git 记录无父提交":"所选材料内未关联前序"}</small>}
        <div className={ui.actions}>
          <b>{v.hits.length?"覆盖 "+pct(v.coverage):v.limited?"未定位，覆盖受限":"未定位对应片段"}</b>
          {v.repeated&&<span className={css.tag}>多处复现</span>}
          {v.distributed&&<span className={css.tag}>分散于多处</span>}
          {v.side==="U"&&v.hits.length>0&&<small>共同上游有对应，请另行核对来源与许可。</small>}
        </div>
        {v.gap&&<small className={css.warn}>历史存在空白，不能据此断定首次出现。</small>}
        {v.warnings.map(w=><small className={css.warn} key={w}>{w}</small>)}
        {v.missing.map(sha=><small key={sha} className={css.warn}>未纳入父提交　{sha}</small>)}
        {v.hits.map((hit,i)=>{
          const id=v.id+"-"+i;
          const checked=selected.some(p=>p.version===v.id&&p.position===i);
          return <div key={id} className={css.hit}>
            <div className={ui.candidate} data-selected={checked}>
              <div><b>{hit.name||"匿名函数"} · {methods[hit.method]} · {pct(hit.coverage)}</b>
                <code>{location(hit)}</code><small>对应 {hit.matched_tokens} 个有效词元 · {hit.ranges.length} 段</small>
              </div>
              {archive&&v.id!==r.anchor.version&&<label className={css.check}>
                <input type="checkbox" checked={checked} disabled={busy||(!checked&&selected.length>=MAX_SELECTIONS)}
                  aria-label={"选入复核 "+label(v)+" · "+location(hit)}
                  onChange={e=>e.target.checked?setSelected(items=>[...items,{version:v.id,position:i,label:label(v),where:location(hit)}]):unselect(v.id,i)}/>
                选入复核
              </label>}
              {!data.stale&&<button type="button" className="btn sm" aria-expanded={chosen===id}
                onClick={()=>choose(chosen===id?"":id)}>{chosen===id?"收起对照":"对照原文"}</button>}
            </div>
            {chosen===id&&!data.stale&&<Compare url={url} report={r} hit={hit}/>}
          </div>;
        })}
        <details className="ev-more"><summary>材料与覆盖 · {v.files} 份源码 · 忽略 {v.ignored} 份</summary>
          {v.batches.map(b=><small key={b.batch}>{b.batch} · SHA-256　{b.sha256||"无原始摘要"}</small>)}
          {v.git&&<small>提交者时间 {v.git.committed} · 元数据 SHA-256　{v.git.response_sha256}</small>}
          {Object.entries(v.limitations).map(([key,n])=><small key={key}>{key}　{n} 份</small>)}
          {v.samples.map((s,i)=><small key={i}>{s.path} · {s.reasons.join("、")}</small>)}
        </details>
      </li>)}
    </ol>
    {archive&&<ArchiveSelection indexId={r.index_id} sha={data.sha} anchor={names.get(r.anchor.version)+" · "+location(r.anchor)}
      selected={selected} unselect={unselect} busy={busy} clear={()=>setSelected([])}/>}
    <details className="ev-more"><summary>规则版本及报告摘要</summary>
      <small>{r.engine} · {r.matcher} · {r.parser}</small><code>SHA-256　{data.sha}</code>
      <small>报告含文件相对路径、版本说明和提交摘要，未附源码正文。请核对披露范围后再分享。</small>
    </details>
  </section>;
}


function Workspace({url,revision,seed}:{url:string;revision:number;seed?:Seed}) {
  const [catalog,setCatalog]=useState<Catalog>();
  const [origin,setOrigin]=useState("");
  const [plans,setPlans]=useState<Plan[]>([]);
  const [available,setAvailable]=useState<{total:number;items:FileRef[]}>();
  const [query,setQuery]=useState(seed?.path||"");
  const [page,paginate]=useState(0);
  const [file,setFile]=useState<FileRef>();
  const [start,from]=useState(seed?.start||1);
  const [windowStart,scrollToLine]=useState(Math.max(1,(seed?.start||1)-4));
  const [end,to]=useState(seed?.end||0);
  const [preview,show]=useState<Preview>();
  const [pendingLine,mark]=useState<number>();
  const [title,name]=useState("片段演变追踪");
  const [result,display]=useState<Result>();
  const [stored,remember]=useState(false);
  const [error,warn]=useState("");
  const [busy,wait]=useState("");
  const [iteration,reload]=useState(0);
  const op=useRef<AbortController|null>(null);
  const target=useRef<HTMLDivElement>(null);
  const desired=useRef(seed);
  const versions=catalog?.versions||[];
  const chosen=versions.filter(v=>plans.some(p=>p.id===v.id));
  function clear(){display(undefined);remember(false);warn("");}
  function resetFile(){scrollToLine(1);setFile(undefined);show(undefined);mark(undefined);clear();}
  useEffect(()=>{
    const request=new AbortController();
    api<Catalog>(url,{signal:request.signal}).then(c=>{
      if(request.signal.aborted)return;
      if(c.revision!==revision)throw new Error("材料已更新，请刷新本案索引。");
      const picked=seed?c.versions.find(v=>v.side===seed.side&&v.batches.some(b=>b.batch===seed.batch)):c.versions[0];
      setCatalog(c);
      if(!picked){if(seed)warn("选中片段已失效，请刷新。");return;}
      setOrigin(picked.id);
      setPlans((c.versions.length<=24?c.versions:[picked]).map(initial));
    }).catch(e=>{if(!request.signal.aborted)warn(message(e));});
    return ()=>{request.abort();op.current?.abort();};
  },[url,revision,seed,iteration]);

  useEffect(()=>{
    if(!origin)return;
    const request=new AbortController();
    const timer=setTimeout(async()=>{
      try {
        const data=await api<{total:number;items:FileRef[]}>(url+"/files?version="+origin+
          "&revision="+revision+"&offset="+page+"&q="+encodeURIComponent(query),{signal:request.signal});
        if(request.signal.aborted)return;
        setAvailable(data);
        const d=desired.current;
        const selected=d?data.items.find(f=>f.batch===d.batch&&f.path===d.path&&f.digest===d.digest):data.items[0];
        if(!selected){if(d)warn("原片段无法匹配，请重新选择文件。");return;}
        setFile(selected);
        if(d){from(d.start);to(d.end);scrollToLine(Math.max(1,d.start-4));desired.current=undefined;}
      }catch(e){if(!request.signal.aborted)warn(message(e));}
    },180);
    return ()=>{clearTimeout(timer);request.abort();};
  },[url,revision,origin,query,page]);

  useEffect(()=>{
    if(!file)return;
    const request=new AbortController();
    const timer=setTimeout(()=>{
      const line=windowStart;
      read(url,revision,file,line,line+299,request.signal).then(data=>{
        if(request.signal.aborted)return;
        show(data);
        if(line===1)to(n=>n===0?Math.min(12,data.total):n);
      }).catch(e=>{if(!request.signal.aborted){show(undefined);warn(message(e));}});
    },180);
    return ()=>{clearTimeout(timer);request.abort();};
  },[url,revision,file,windowStart]);

  function alter(p:Plan,patch:Partial<Plan>){
    clear();setPlans(old=>old.map(m=>m.id===p.id?{...m,...patch}:m));
  }
  function include(v:Version,yes:boolean){
    clear();
    setPlans(old=>yes?[...old,initial(v)]:old.filter(p=>p.id!==v.id).map(p=>({...p,parents:p.parents.filter(k=>k!==v.id)})));
  }
  function changeOrigin(id:string){
    const v=versions.find(v=>v.id===id);
    if(v&&!plans.some(p=>p.id===id))include(v,true);
    desired.current=undefined;
    resetFile();setOrigin(id);setQuery("");setAvailable(undefined);paginate(0);from(1);to(0);
  }
  async function run(label:string,work:(signal:AbortSignal)=>Promise<void>){
    const request=new AbortController();op.current=request;wait(label);warn("");
    try{await work(request.signal);}
    catch(e){if(!request.signal.aborted)warn(message(e));}
    finally{if(!request.signal.aborted)wait("");}
  }
  async function enrich(v:Version){
    clear();
    await run("核对公开提交",async signal=>{
      const git=await post<Git>(url+"/github/"+v.id,{revision},signal);
      setCatalog(c=>c&&({...c,versions:c.versions.map(item=>item.id===v.id?{...item,git}:item)}));
    });
  }
  function view(data:Result,saved:boolean){
    display(data);remember(saved);
    requestAnimationFrame(()=>target.current?.scrollIntoView({block:"start"}));
  }
  function trace(){
    if(!file)return;
    clear();
    const body:Body={revision,file_id:file.file_id,digest:file.digest,start,end,title:title.trim(),nodes:plans};
    void run("逐版核对片段",async signal=>view(await post<Result>(url+"/trace",body,signal),false));
  }
  function save(){
    if(!result)return;
    void run("复算并保存",async signal=>{
      await post(url+"/save/"+result.sha,result.report.plan,signal);
      remember(true);
      setCatalog(await api<Catalog>(url,{signal}));
    });
  }
  function chooseLine(line:number){
    clear();
    if(pendingLine===undefined){mark(line);from(line);to(line);}
    else {from(Math.min(pendingLine,line));to(Math.max(pendingLine,line));mark(undefined);}
  }
  const rangeOK=!!preview&&Number.isInteger(start)&&Number.isInteger(end)&&start>=1&&end>=start&&end<=preview.total&&end-start<300;
  return <div className={desk.stack}>
    {catalog&&<fieldset className={css.editor} disabled={!!busy}>
      {catalog.saved.length>0&&<details className="ev-more"><summary>已保存追踪 · {catalog.saved.length} 份</summary>
        {catalog.saved.map(s=><div key={s.sha} className={ui.candidate}>
          <div><b>{s.title}</b><small>{new Date(s.created).toLocaleString()} · {s.sha.slice(0,12)}
            {s.revision!==revision?" · 材料已变化":""}</small></div>
          <button type="button" className="btn sm" onClick={()=>void run("读取记录",async signal=>
            view(await api<Result>(url+"/saved/"+s.sha,{signal}),true))}>回看记录</button>
        </div>)}
      </details>}
      {versions.length<2&&<p role="status">请通过「加入材料」添加至少两个版本，使用不同的批次名。同侧也可以追踪。</p>}
      {!!versions.length&&<>
        <h4>1　选取原文</h4>
        <div className={ui.fields}>
          <label className="field">起始材料<select value={origin} onChange={e=>changeOrigin(e.target.value)}>
            {versions.map(v=><option key={v.id} value={v.id}>{label(v)}</option>)}
          </select></label>
          <label className="field">筛选文件<input value={query} placeholder="相对路径或文件名" maxLength={240}
            onChange={e=>{desired.current=undefined;resetFile();setAvailable(undefined);setQuery(e.target.value);paginate(0);from(1);to(0);}}/></label>
          <label className="field">源文件<select value={file?.file_id||""} disabled={!available?.items.length}
            onChange={e=>{resetFile();setFile(available?.items.find(f=>f.file_id===Number(e.target.value)));from(1);to(0);}}>
            {!file&&<option value="">{available?"无匹配文件":"读取中"}</option>}
            {available?.items.map(f=><option value={f.file_id} key={f.file_id}>{f.path}</option>)}
          </select></label>
        </div>
        {available&&available.total>100&&<div className={ui.actions}>
          <button type="button" className="btn sm" disabled={!page} onClick={()=>{resetFile();paginate(page-100);from(1);to(0);}}>前 100 份</button>
          <small>共 {available.total} 份 · 从第 {page+1} 份起</small>
          <button type="button" className="btn sm" disabled={page+100>=available.total} onClick={()=>{resetFile();paginate(page+100);from(1);to(0);}}>后 100 份</button>
        </div>}
        {file&&<>
          <div className={css.lines}>
            <label className="field">起始行<input type="number" min={1} value={start||""} onChange={e=>{clear();mark(undefined);from(Number(e.target.value));scrollToLine(Math.max(1,Number(e.target.value)));}}/></label>
            <label className="field">结束行<input type="number" min={1} value={end||""} onChange={e=>{clear();mark(undefined);to(Number(e.target.value));}}/></label>
            <small>{preview&&"共 "+preview.total+" 行 · "}{pendingLine?"请再选另一端":"点击两行选择范围，最多 300 行"}</small>
          </div>
          {preview&&preview.total>300&&<div className={ui.actions}>
            <button type="button" className="btn sm" disabled={windowStart===1} onClick={()=>scrollToLine(Math.max(1,windowStart-300))}>往前 300 行</button>
            <small>正在显示 L{preview.start}–{preview.end}</small>
            <button type="button" className="btn sm" disabled={preview.end===preview.total} onClick={()=>scrollToLine(preview.end+1)}>往后 300 行</button>
          </div>}
          {preview&&<div key={preview.start} className={css.selectCode} aria-label="选取源码行">{preview.text.split("\n").map((s,i)=>{
            const n=preview.start+i;
            return <button type="button" key={n} aria-pressed={n>=start&&n<=end} aria-label={"选取第 "+n+" 行"}
              onClick={()=>chooseLine(n)}><i>{n}</i>{s||" "}</button>;
          })}</div>}
          {preview&&!rangeOK&&<small role="alert">请选择文件范围内连续的 1 至 300 行。</small>}
        </>}
        <h4>2　关联版本</h4>
        <small>已选 {plans.length} / 24。目录分片自动合并。前序关系按材料记录填写，留空时各自独立。日期仅辅助排序。</small>
        <div className={css.versions}>
          {versions.map(v=>{
            const plan=plans.find(p=>p.id===v.id);
            return <div key={v.id} className={css.version}>
              <label className={css.check}><input type="checkbox" checked={!!plan} disabled={v.id===origin||(!plan&&plans.length>=24)}
                onChange={e=>include(v,e.target.checked)}/><b>{label(v)}</b><small>{v.files} 份{v.incomplete?" · 分片缺失或批次不明，请重新导入":""}</small></label>
              {plan&&<>
                {v.commit?<><code>{v.url} · {v.commit}</code>
                  {v.git?<small>已读 {v.git.parents.length} 个父提交 · {v.git.committed}</small>:
                    <button type="button" className="btn sm" onClick={()=>void enrich(v)}>联网读取该公开提交的全部父编号</button>}</>:
                  <div className={ui.fields}>
                    <label className="field">材料类型<select value={plan.kind} onChange={e=>alter(plan,{kind:e.target.value})}>
                      {Object.entries(kinds).filter(([key])=>key!=="commit").map(([k,v])=><option key={k} value={k}>{v}</option>)}
                    </select></label>
                    <label className="field">记录日期<input type="date" value={plan.observed||""} onChange={e=>alter(plan,{observed:e.target.value||null})}/></label>
                    <label className="field">记录说明<input placeholder="如交付单号或标签" maxLength={200} value={plan.reference}
                      onChange={e=>alter(plan,{reference:e.target.value})}/></label>
                  </div>}
                <div className={ui.actions}>
                  {!v.commit&&chosen.length>1&&<details className="ev-more"><summary>前序版本 · 选中 {plan.parents.length} 个</summary>
                    {chosen.filter(item=>item.id!==v.id).map(item=>
                      <label className={css.check} key={item.id}><input type="checkbox" checked={plan.parents.includes(item.id)}
                        onChange={e=>alter(plan,{parents:e.target.checked?[...plan.parents,item.id]:plan.parents.filter(id=>id!==item.id)})}/>
                        {label(item)}</label>)}
                  </details>}
                  <label className={css.check}><input type="checkbox" checked={plan.gap} onChange={e=>alter(plan,{gap:e.target.checked})}/>历史有空白</label>
                </div>
              </>}
            </div>;
          })}
        </div>
        <label className="field">追踪名称<input maxLength={100} value={title} onChange={e=>{clear();name(e.target.value);}}/></label>
        <div className={ui.actions}>
          <button type="button" className="button-primary" disabled={!title.trim()||!file||!rangeOK||plans.length<2||plans.length>24} onClick={trace}><GitBranch/>追踪片段</button>
          <small>一次最多 4,096 份源码、32 MiB。同语言核对，不运行代码。</small>
        </div>
      </>}
    </fieldset>}
    {!catalog&&!error&&<small role="status">正在读取版本…</small>}
    {busy&&<p role="status">正在{busy}…</p>}
    {error&&<div role="alert">{error} {!catalog&&<button type="button" className="btn sm" onClick={()=>{warn("");reload(i=>i+1);}}>重试</button>}</div>}
    <div ref={target} className={css.output}>
      {result&&<><small>{stored?"已保存到本机索引。":"尚未保存。"} 删除索引会移除追踪记录。加入本案的演变证据单独保留，需人工复核后才能引用。</small>
        <Timeline key={result.sha} url={url} data={result} canSave={!stored} save={save} busy={!!busy}/></>}
    </div>
  </div>;
}

export function Evolution({base,revision,seed}:{base:string;revision:number;seed?:Seed}) {
  const [open,toggle]=useState(false);
  const [nonce,reset]=useState(0);
  const panel=useRef<HTMLElement>(null);
  useEffect(()=>{if(seed){toggle(true);reset(i=>i+1);panel.current?.scrollIntoView({block:"start"});}},[seed]);
  return <section ref={panel} className={ui.box+" "+css.panel} aria-label="版本演变">
    <div className={desk.row}>
      <div><h3>版本演变</h3><small>选取一段代码，跨版本查找改名、移动、拆合和多处复现。</small></div>
      <div className={ui.actions}>
        {open&&<button type="button" className="btn sm" onClick={()=>reset(i=>i+1)}><RefreshCw/>重置选择</button>}
        <button type="button" className="button-secondary" aria-expanded={open} onClick={()=>toggle(!open)}>
          <GitBranch/>{open?"收起版本演变":"打开版本演变"}</button>
      </div>
    </div>
    {open&&<Workspace url={base+"/evolution"} revision={revision} key={nonce} seed={seed}/>}
  </section>;
}
