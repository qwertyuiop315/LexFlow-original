"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, ChevronRight, Download, FolderOpen, LoaderCircle, RefreshCw, ScanSearch, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { downloadMatterBrief, type ContentMatter, type ContentScenario } from "@/lib/content-matters";

export function ContentMatterHome() {
  const router = useRouter();
  const [scenarios, setScenarios] = useState<ContentScenario[]>([]);
  const [rows, setRows] = useState<{case_id:number;title:string;scenario_id:string}[]>([]);
  const [selected, setSelected] = useState("video-reuse");
  const [title, setTitle] = useState("");
  const [facts, setFacts] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api<ContentScenario[]>("/content-matters/scenarios", {signal:abort.signal}),
      api<typeof rows>("/content-matters", {signal:abort.signal})]).then(([catalog, tasks]) => {
      setScenarios(catalog);setRows(tasks);
      const requested=new URLSearchParams(window.location.search).get("scenario");
      if(catalog.some(s=>s.id===requested))setSelected(requested!);
    }).catch(e=>{if(!abort.signal.aborted)setError(e.message);}).finally(()=>{if(!abort.signal.aborted)setLoading(false);});
    return()=>abort.abort();
  }, []);
  const scenario=scenarios.find(s=>s.id===selected);
  async function create(event:React.FormEvent) {
    event.preventDefault();if(busy||!title.trim()||!scenario)return;
    setBusy(true);setError("");
    try {const value=await api<ContentMatter>("/content-matters",{method:"POST",body:JSON.stringify({scenario_id:selected,title:title.trim(),facts})});router.push(`/content-matters/${value.case_id}`);}
    catch(e){setError(e instanceof Error?e.message:"创建失败");setBusy(false);}
  }
  return <div className="content-matters">
    <header className="content-matter-heading"><div><h1>内容核验任务</h1></div><ShieldCheck size={40} strokeWidth={1.25}/></header>
    {loading?<div className="content-matter-empty" role="status"><LoaderCircle className="animate-spin" size={20}/>正在读取任务…</div>:<>
      <div className="content-scenario-grid" role="group" aria-label="选择核验场景">{scenarios.map((s,i)=><button key={s.id} aria-pressed={selected===s.id} onClick={()=>setSelected(s.id)} disabled={busy} className="content-scenario-card"><span>0{i+1}<ScanSearch size={19}/></span><h2>{s.title}</h2><small>{selected===s.id?"已选择":"选择场景"}<ArrowRight size={15}/></small></button>)}</div>
      {scenario&&<div className="content-intake-grid"><form onSubmit={event=>void create(event)} className="content-intake-form"><h2>新建任务</h2><label>任务名称<input value={title} onChange={e=>setTitle(e.target.value)} maxLength={255} required disabled={busy}/></label><label>已知情况<textarea value={facts} onChange={e=>setFacts(e.target.value)} maxLength={20000} rows={5} disabled={busy}/></label><button className="button-primary" disabled={busy||!title.trim()}>{busy?<LoaderCircle size={16} className="animate-spin"/>:<ArrowRight size={16}/>} {busy?"创建中…":"创建任务"}</button></form><aside className="content-material-list"><h2>所需材料</h2><ol>{scenario.materials.map((m,i)=><li key={m}><span>0{i+1}</span>{m}</li>)}</ol></aside></div>}
      <section className="content-task-history"><h2>继续核验</h2>{rows.length?<div>{rows.map(row=><Link key={row.case_id} href={`/content-matters/${row.case_id}`}><FolderOpen size={19}/><span><strong>{row.title}</strong><small>{scenarios.find(s=>s.id===row.scenario_id)?.title}</small></span><ChevronRight size={18}/></Link>)}</div>:<p>尚无核验任务</p>}</section>
    </>}{error&&<p className="content-matter-error" role="alert">{error}</p>}
  </div>;
}

export function ContentMatterDetail({id}:{id:number}) {
  const [matter,setMatter]=useState<ContentMatter|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  const [reviewId,setReviewId]=useState<number|null>(null),[reviewer,setReviewer]=useState(""),[decision,setDecision]=useState("needs_more"),[note,setNote]=useState("");
  const refresh=useCallback(async(signal?:AbortSignal)=>{try{const next=await api<ContentMatter>(`/content-matters/${id}`,{signal});if(!signal?.aborted){setMatter(next);setError("");}}catch(e){if(!signal?.aborted)setError(e instanceof Error?e.message:"任务读取失败");}},[id]);
  useEffect(()=>{
    const abort=new AbortController();void refresh(abort.signal);
    const timer=process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET==="vercel"?undefined:setInterval(()=>{if(document.visibilityState==="visible")void refresh(abort.signal);},8000);
    const onFocus=()=>{if(document.visibilityState==="visible")void refresh(abort.signal);};
    window.addEventListener("focus",onFocus);
    return()=>{abort.abort();if(timer!==undefined)clearInterval(timer);window.removeEventListener("focus",onFocus);};
  },[refresh]);
  async function download(){setBusy(true);try{await downloadMatterBrief(id);}catch(e){setError(e instanceof Error?e.message:"导出失败");}finally{setBusy(false);}}
  async function review(event:React.FormEvent){event.preventDefault();if(!reviewId||busy||!reviewer.trim()||!note.trim())return;setBusy(true);setError("");try{await api(`/evidence-artifacts/${reviewId}/reviews`,{method:"POST",body:JSON.stringify({reviewer:reviewer.trim(),decision,note:note.trim()})});setReviewId(null);setNote("");await refresh();}catch(e){setError(e instanceof Error?e.message:"复核保存失败");}finally{setBusy(false);}}
  if(!matter)return <div className="content-matter-empty" role={error?"alert":"status"}>{error||"正在读取核验任务…"}{error&&<button className="button-secondary" onClick={()=>void refresh()}>重试</button>}</div>;
  const done=matter.milestones.filter(m=>m.done).length;
  return <div className="content-matters">
    <Link className="content-back" href="/content-matters">内容核验任务 / {matter.scenario.title}</Link>
    <header className="content-matter-heading"><div><span className="content-eyebrow">LF-{id} / {matter.scenario.title}</span><h1>{matter.title}</h1></div><button className="button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/>刷新进度</button></header>
    {error&&<p className="content-matter-error" role="alert">{error}</p>}
    <nav className="content-milestones" aria-label="任务办理进度">{matter.milestones.map((m,i)=><Link href={m.href} key={m.id} data-done={m.done}><span>{m.done?<Check size={20}/>:String(i+1).padStart(2,"0")}</span><strong>{m.title}</strong><small>{m.done?"已完成":"待办理"}</small></Link>)}</nav>
    <section className="content-next-action"><div><span>{done} / 4 个环节已完成</span><h2>{matter.next_step?`下一步：${matter.next_step.title}`:matter.state==="ready"?"核验完成":"检查记录完整性"}</h2></div><Link href={matter.next_step?.href||`/cases/${id}`} className="button-primary">{matter.next_step?"继续办理":"打开案件复核"}<ArrowRight size={16}/></Link></section>
    {!!matter.unavailable_artifact_ids.length&&<p className="content-matter-error" role="alert">{matter.unavailable_artifact_ids.length} 条记录待重新校验（未计入进度）</p>}
    <section className="content-matter-metrics" aria-label="任务实际成果">{[["保留材料",matter.metrics.originals],["技术记录",matter.metrics.analyses],["案件已确认",matter.metrics.confirmed],["归档文书",matter.metrics.documents]].map(([label,value])=><div key={label}><span>{label}</span><strong>{value}</strong></div>)}</section>
    <div className="content-intake-grid"><section className="content-results" id="review"><h2>核验记录</h2>{matter.records.length?matter.records.map(r=><article key={r.id}><span>{r.status==="confirmed"?"案件已确认":"待案件复核"}</span><h3>{r.title}</h3><p>{r.conclusion}</p><small>{r.engine}</small><div><button className="button-secondary" disabled={busy} onClick={()=>{setReviewId(r.id);setDecision("needs_more");setNote("");}}>复核此记录</button></div></article>):<p>暂无核验记录</p>}{reviewId&&<form className="content-intake-form content-review-panel" onSubmit={event=>void review(event)}><h3>人工复核</h3><label>复核人<input value={reviewer} onChange={e=>setReviewer(e.target.value)} maxLength={120} required disabled={busy}/></label><label>复核决定<select value={decision} onChange={e=>setDecision(e.target.value)} disabled={busy}><option value="needs_more">需要补充材料</option><option value="confirmed">采纳</option><option value="rejected">不采纳</option></select></label><label>复核意见<textarea value={note} onChange={e=>setNote(e.target.value)} maxLength={4000} rows={3} required disabled={busy}/></label><button className="button-primary" disabled={busy||!reviewer.trim()||!note.trim()}>{busy?"正在保存":"保存案件复核"}</button><button type="button" className="button-secondary" onClick={()=>setReviewId(null)} disabled={busy}>取消</button></form>}<Link href={matter.tool_href} className="button-secondary">{matter.scenario.action}<ArrowRight size={15}/></Link></section><aside className="content-material-list"><h2>文书与导出</h2>{matter.documents.map(d=><p key={d.id}>{d.title}</p>)}<div className="content-delivery-actions"><Link href={matter.legal_href} className="button-primary">形成法律文书<ArrowRight size={15}/></Link><button className="button-secondary" disabled={busy} onClick={()=>void download()}><Download size={15}/>{busy?"正在导出":"导出任务简报"}</button><Link href={`/cases/${id}`} className="button-secondary">查看完整案件<FolderOpen size={15}/></Link><Link href={`/ocr?matter=${id}`} className="button-secondary">补充扫描材料<ArrowRight size={15}/></Link></div></aside></div>
  </div>;
}
