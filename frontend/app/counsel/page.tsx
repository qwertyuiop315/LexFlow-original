"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ClipboardCheck, FileDown, FilePenLine, RefreshCw } from "lucide-react";
import { api, ApiError, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import "@/components/evidence.css";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Rail } from "@/components/shell/Rail";
import { Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import { AnnotatedLine, FactPanel, Findings, ParagraphEditor, citation, type Fact } from "./FactReview";
import { CheckList, DraftHistory, ExternalDraft, type History, type Review, type Version } from "./DraftTools";
import { ResearchDesk, ResearchPlan, type ResearchBlock, type ResearchSelection } from "./Research";
import { HoldHistory, HoldPanel, ReleaseReceipt, type HoldDetail, type Rebound, type Receipt } from "./HoldTools";
import { IssueSets } from "./IssueSets";
import { ReleaseLedger } from "./ReleaseLedger";
import styles from "./counsel.module.css";

type Evidence = {id:number; title:string; kind:string; version:string; review_id:number; cards:{id:string;observation:string;support:string;limit:string}[]; history_evidence?:Fact["history_evidence"]};
type Context = {records:Evidence[]; unavailable:number; history:History};
export type Advice = {research_blocks?:ResearchBlock[]; version:string; records:Evidence[]; approach:string; title:string; stages:string[]; sources:Record<string,string>; facts?:Fact[];
  gaps:{issue:string;priority:string;material:string;action:string;source:string;risk:string}[]};
export type Brief = typeof initial & {research?:ResearchSelection[]; case_id:number; selections:Pick<Evidence,"id"|"version"|"review_id">[]; trace_software:boolean|null};
const PRIORITY: Record<string, { label: string; tone: Tone }> = {
  P0: { label: "优先核验", tone: "miss" }, P1: { label: "补充材料", tone: "near" }, P2: { label: "定稿核对", tone: "none" },
};
const STEPS = ["案件与委托", "核验建议", "初稿审阅"];
const initial = {client:"",opponent:"",facts:"",goal:"",side:"claimant",template:"memo"};
const post = <T,>(route:string,data:unknown) => api<T>(`/counsel/${route}`,{method:"POST",body:JSON.stringify(data)});

export default function CounselPage() {
  const confirm=useConfirmation();
  const router=useRouter();
  const [cases,setCases]=useState<CaseOverview[]>([]);
  const [caseId,setCaseId]=useState("");
  const [context,setContext]=useState<Context>();
  const [selected,setSelected]=useState<number[]>([]);
  const [research,setResearch]=useState<ResearchSelection[]>([]);
  const [form,setForm]=useState(initial);
  const [plan,setPlan]=useState<Advice>();
  const [text,setText]=useState<string>();
  const [review,setReview]=useState<Review>();
  const [saved,setSaved]=useState<{id:number;text:string;brief:Brief}>();
  const [stale,setStale]=useState(false);
  const editor=useRef<HTMLTextAreaElement>(null);
  const [priority,setPriority]=useState("全部");
  const [view,setView]=useState("edit");
  const [trace,setTrace]=useState(true);
  const [source,setSource]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const recheck=useRef<Evidence[]|null>(null);
  const [reload,setReload]=useState(0);
  const [held,setHeld]=useState<HoldDetail>();
  const [proposal,setProposal]=useState<Rebound>();
  const [snapshot,setSnapshot]=useState<HoldDetail>();
  const [holdRevision,refreshHolds]=useState(0);
  const [ledgerRevision,refreshLedger]=useState(0);
  const [receipt,setReceipt]=useState<Receipt>();
  const [researchEpoch,refreshResearch]=useState(0);
  const awaiting=!!held&&!plan;
  const changed=text!==undefined && text!==saved?.text;
  const pendingSaved=!!snapshot && text===snapshot.text && plan?.version===snapshot.version;
  const dirty=changed && !pendingSaved;
  const holdPath="/counsel/cases/"+caseId+"/holds";
  const currentCase=useRef(caseId);
  const loadingCase=useRef<AbortController|null>(null);
  useEffect(()=>{
    currentCase.current=caseId;
    return ()=>{currentCase.current="";};
  },[caseId]);
  useEffect(()=>{
    if(!dirty)return;
    const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue=true;};
    const leave=(event:MouseEvent)=>{
      if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
      const link=event.target instanceof Element?event.target.closest("a"):null;
      if(!link||!link.href||link.target==="_blank"||link.hasAttribute("download"))return;
      const dest=new URL(link.href);
      if(dest.origin!==window.location.origin||
        (dest.pathname===window.location.pathname&&dest.search===window.location.search))return;
      event.preventDefault();event.stopPropagation();
      void confirm({title:"离开初稿？",description:"离开会丢失未保存的正文。可先暂存为待重核稿。",confirmLabel:"放弃修改并离开",tone:"destructive"})
        .then(ok=>{if(ok)router.push(dest.pathname+dest.search+dest.hash);});
    };
    window.addEventListener("beforeunload",warn);
    document.addEventListener("click",leave,true);
    return ()=>{window.removeEventListener("beforeunload",warn);document.removeEventListener("click",leave,true);};
  },[dirty,confirm,router]);
  useEffect(()=>{
    const controller=new AbortController();
    loadCaseOverviews(controller.signal).then(rows=>{
      if(controller.signal.aborted) return;
      setCases(rows);
      const id=new URLSearchParams(window.location.search).get("case");
      if (id && rows.some(row=>String(row.case.id)===id)) setCaseId(id);
    }).catch(()=>{if(!controller.signal.aborted)setError("无法读取案件列表，请刷新页面。");});
    return ()=>controller.abort();
  },[]);
  useEffect(()=>{
    if(!caseId)return;
    const controller=new AbortController();
    loadingCase.current=controller;
    api<Context>(`/counsel/cases/${caseId}`,{signal:controller.signal,cache:"no-store"}).then(data=>{
      if(controller.signal.aborted)return;
      const query=new URLSearchParams(window.location.search);
      const id=Number(query.get("evidence"));
      if(recheck.current){
        const previous=recheck.current;
        const valid=previous.filter(old=>data.records.some(row=>row.id===old.id && row.review_id===old.review_id && row.version===old.version));
        setSelected(valid.map(row=>row.id));
        if(valid.length!==previous.length)setError("部分证据已撤回或版本发生变化，请核对后重新勾选。");
        recheck.current=null;
      }else if(query.get("ledger")!=="1" && query.get("case")===caseId && id){
        if(data.records.some(item=>item.id===id))setSelected([id]);
        else setError("入口所指证据未通过版本核验，请核对最新复核记录。");
      }
      setContext(data);
    }).catch(reason=>{if(!controller.signal.aborted)setError(apiErrorMessage(reason,"证据读取失败"));});
    return ()=>controller.abort();
  },[caseId,reload]);

  function resetOutput(){
    setPriority("全部");setView("edit");setSource("");setPlan(undefined);
    setReview(undefined);setText(undefined);setSaved(undefined);setReceipt(undefined);
    setStale(false);setError("");setSnapshot(undefined);setProposal(undefined);
  }
  // Keep the read-only hold while the lawyer adjusts the proposed basis.
  function revise(apply:()=>void,exit=false) {
    if(busy)return;
    const clear=()=>{
      resetOutput();
      if(exit||!awaiting)setHeld(undefined);
      apply();
    };
    if(!dirty)return clear();
    void confirm({title:"清除当前初稿？",description:"调整材料会清除未保存的正文。要保留当前修改，请先暂存为待重核稿。",confirmLabel:"清除并调整",tone:"destructive"}).then(ok=>{if(ok&&currentCase.current===caseId)clear();});
  }
  function change(values:Partial<typeof initial>){revise(()=>setForm({...form,...values}));}
  function chooseCase(id:string){
    revise(()=>{
      loadingCase.current?.abort();recheck.current=null;setCaseId(id);setForm(initial);setResearch([]);
      setSelected([]);setContext(undefined);setTrace(true);
    },true);
  }
  function verifyAgain(){
    if(text!==undefined&&stale){
      if(pendingSaved)void openHold(snapshot!.id);
      else void saveHold(true);
      return;
    }
    revise(()=>{
      if(context)recheck.current=active;
      setContext(undefined);setSelected([]);setReload(value=>value+1);
      refreshResearch(n=>n+1);
    });
  }

  function prepareHold(record:HoldDetail,data:Context){
    const {client,opponent,side,goal,facts,template,trace_software}=record.brief;
    const ids=record.available.selections.filter(item=>data.records.some(row=>
      row.id===item.id && row.review_id===item.review_id && row.version===item.version)).map(item=>item.id);
    resetOutput();
    setHeld(record);setForm({client,opponent,side,goal,facts,template});
    setTrace(trace_software??template==="memo");
    setContext(data);setSelected(ids);setResearch(record.available.research??[]);
    refreshResearch(n=>n+1);
    requestAnimationFrame(()=>show("counsel-output"));
  }
  async function openHold(id:number,fromDraft=false){
    if(busy)return;
    if(dirty&&!await confirm({title:"打开待重核稿？",description:"当前未保存的正文将被替换。如需保留，请先暂存当前稿。",confirmLabel:"放弃修改并打开",tone:"destructive"}))return;
    if(currentCase.current!==caseId)return;
    setBusy(true);setError("");setReview(undefined);
    try{
      const record=await api<HoldDetail>(fromDraft?"/counsel/cases/"+caseId+"/drafts/"+id+"/hold":holdPath+"/"+id,
        {method:fromDraft?"POST":"GET",cache:"no-store"});
      if(currentCase.current!==caseId)return;
      if(fromDraft)refreshHolds(n=>n+1);
      if(String(record.brief.case_id)!==caseId)throw new Error("案件不符");
      const data=await api<Context>("/counsel/cases/"+caseId,{cache:"no-store"});
      if(currentCase.current===caseId)prepareHold(record,data);
    }catch(reason){
      setError(apiErrorMessage(reason,"待重核稿读取失败，当前正文仍保留。"));
    }finally{setBusy(false);}
  }
  async function saveHold(reopen=false){
    if(busy||!plan||text===undefined||!text.trim())return;
    const brief=saved?.brief??buildBrief();
    setBusy(true);setError("");setReview(undefined);setReceipt(undefined);
    let record:HoldDetail|undefined;
    try{
      record=await api<HoldDetail>(holdPath,{method:"POST",body:JSON.stringify({
        brief,version:plan.version,text,source_id:saved?.id,parent_id:snapshot?.id??held?.id
      })});
      if(currentCase.current!==caseId)return;
      refreshHolds(n=>n+1);
      if(String(record.brief.case_id)!==caseId||record.text!==text)
        throw new Error("暂存返回的案件或正文不一致，请核对原文。");
      setSnapshot(record);
      setStale(stale||!!record.changes.length||!!record.impacts.length);
      if(reopen){
        const data=await api<Context>("/counsel/cases/"+caseId,{cache:"no-store"});
        if(currentCase.current===caseId)prepareHold(record,data);
      }
    }catch(reason){
      setError(apiErrorMessage(reason,record?"材料刷新失败，当前正文仍保留。":"暂存失败，当前正文仍保留。"));
    }finally{setBusy(false);}
  }
  function buildBrief():Brief{
    const selections=active.map(({id,version,review_id})=>({id,version,review_id}));
    return {...form,case_id:Number(caseId),selections,research,trace_software:canTrace&&trace};
  }
  async function reconsider(){
    if(!held||busy||!context||!awaiting)return;
    setBusy(true);setError("");setProposal(undefined);setReview(undefined);
    try{
      const result=await api<Rebound>(holdPath+"/"+held.id+"/rebind",{
        method:"POST",body:JSON.stringify({brief:buildBrief()}),
      });
      if(currentCase.current!==caseId)return;
      if(result.hold_id!==held.id||result.text!==held.text)
        throw new Error("返回的原稿与暂存版本不符。");
      setProposal(result);
      requestAnimationFrame(()=>show("counsel-output"));
    }catch(reason){
      setError(apiErrorMessage(reason,"材料核对失败，请刷新后再试。"));
    }finally{setBusy(false);}
  }
  function acceptProposal(){
    if(!held||!proposal||busy||proposal.hold_id!==held.id)return;
    setText(held.text);setPlan(proposal.plan);setSaved(undefined);setStale(false);
    setReview(undefined);setView("edit");setError("");setReceipt(undefined);
    requestAnimationFrame(()=>show("counsel-draft"));
  }
  async function replaceSelection(quote:string){
    const field=editor.current;
    if(text===undefined||!field||view!=="edit"||field.selectionEnd===field.selectionStart){
      setError("请先在「编辑正文」中选中要替换的完整引用。");return;
    }
    const [start,end]=[field.selectionStart,field.selectionEnd];
    const next=text.slice(0,start)+quote+text.slice(end);
    if(next.length>50000){setError("替换后将超过 50000 字，请先精简正文。");return;}
    const ok=await confirm({title:"替换选中的正文？",description:"仅替换选中的 "+(end-start)+" 个字符，暂存原文保持不变。替换后请重新检查正文。",confirmLabel:"确认替换选区"});
    if(!ok||currentCase.current!==caseId||editor.current!==field||field.value!==text)return;
    setError("");update(next);locate(start,quote.length);
  }
  async function restore(id:number){
    if(!context||busy)return;
    if(dirty&&!await confirm({title:"恢复历史初稿？",description:"当前未保存的正文将被替换。已保存的版本不受影响。",confirmLabel:"替换并恢复",tone:"destructive"}))return;
    setBusy(true);setError("");setReview(undefined);
    try{
      const loaded=await api<{brief:Brief;plan:Advice;text:string}>("/counsel/cases/"+caseId+"/drafts/"+id,{cache:"no-store"});
      if(currentCase.current!==caseId||String(loaded.brief.case_id)!==caseId)return;
      resetOutput();setHeld(undefined);
      const {client,opponent,side,goal,facts,template,selections,trace_software}=loaded.brief;
      setForm({client,opponent,side,goal,facts,template});
      setTrace(trace_software??template==="memo");
      const ids=selections.map(item=>item.id);
      setSelected(ids);setResearch(loaded.brief.research??[]);
      setContext({...context,records:[...loaded.plan.records,...context.records.filter(row=>!ids.includes(row.id))]});
      setPlan(loaded.plan);setText(loaded.text);setSaved({id,text:loaded.text,brief:loaded.brief});
      setStale(false);setView("edit");setPriority("全部");setSource("");
      requestAnimationFrame(()=>show("counsel-output"));
    }catch(reason){
      setError(apiErrorMessage(reason,"无法恢复该版本。")+" 可在初稿历史中查看原文。");
      show("counsel-output");
    }finally{setBusy(false);}
  }
  async function run(action:"advice"|"draft"|"review"|"export"|"save"|"release",digest?:string) {
    if(!context||busy||awaiting)return;
    const brief=saved?.brief??buildBrief();
    setBusy(true);setError("");setReceipt(undefined);
    if(action!=="release"&&action!=="save")setReview(undefined);
    if(action==="advice"){setPlan(undefined);setPriority("全部");}
    try {
      if(action==="advice")setPlan(await post<Advice>(action,brief));
      else if(plan){
        const approved={brief,version:plan.version,approved:true};
        if(action==="draft")setText((await post<{text:string}>(action,approved)).text);
        else if(action==="save" && text!==undefined){
          const item=await post<Version>("drafts",{...approved,text,source_id:saved?.id});
          setSaved({id:item.id,text,brief});setSnapshot(undefined);
          setContext({...context,history:{...context.history,items:[item,...context.history.items]}});
        }else if(action==="release"){
          const result=await post<{docx:string;release:Receipt}>("release",{...approved,text,confirmed:true,preview_digest:digest});
          if(currentCase.current!==caseId)return;
          setReceipt(result.release);refreshLedger(n=>n+1);
          download(result.docx,plan.title+"-对外稿.docx");
        }else {
          const result=await post<Review>("review",{...approved,text,export:action==="export"});
          setReview({...result,docx:undefined});
          if(result.docx)download(result.docx,plan.title+"-内部初稿.docx");
        }
      }
      setStale(false);
      if(action==="advice" || action==="draft") show("counsel-output");
    } catch(reason){
      setReview(undefined);
      setStale(reason instanceof ApiError && [404,409].includes(reason.status));
      setError(apiErrorMessage(reason,"处理失败，请核对材料与输入内容。"));
      show("counsel-output");
    }
    finally {setBusy(false);}
  }
  function download(docx:string,name:string){
    downloadBlob(new Blob([Uint8Array.from(atob(docx),ch=>ch.charCodeAt(0))],{type:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),name);
  }
  const active=context?.records.filter(row=>selected.includes(row.id))??[];
  const canTrace=active.some(row=>row.kind==="software");
  const facts=plan?.facts??[];
  function update(next:string){setText(next);setReview(undefined);setReceipt(undefined);}
  function selectSource(key:string){
    setSource(key);
    requestAnimationFrame(()=>document.getElementById("counsel-fact")?.focus());
  }
  function insertFact(fact:Fact){
    if(text===undefined)return;
    const quote=citation(fact)+"  "+fact.observation+(fact.history_evidence?"\n"+fact.history_evidence.scope:"");
    const existing=text.indexOf(quote);
    if(existing>=0){locate(existing,quote.length);return;}
    const at=text.indexOf(form.template==="letter"?"\n二、沟通事项":form.template==="memo"?"\n四、初步研判":"\n此致");
    const start=at<0?text.length:at;
    const next=text.slice(0,start)+"\n"+quote+"\n"+text.slice(start);
    if(next.length>50000){setError("插入后将超过 50000 字，请先精简正文。");return;}
    update(next);locate(start+1,quote.length);
  }
  function locateLine(line:number){
    const rows=(text??"").split("\n");
    const prefix=rows.slice(0,line-1).join("\n");
    locate(prefix.length+(line>1?1:0),rows[line-1]?.length??0);
  }
  const cards=active.reduce((n,row)=>n+row.cards.length,0);
  const markers=Array.from((text??"").matchAll(/【待[^】\n]*】/g));
  function show(id:string){
    // 宽屏两栏并排，已经看得见就不滚动
    const box=document.getElementById(id);
    if(box && (box.getBoundingClientRect().top<0 || box.getBoundingClientRect().top>window.innerHeight*.6))box.scrollIntoView({block:"start",behavior:"smooth"});
  }
  function locate(index:number,length:number){
    setView("edit");
    requestAnimationFrame(()=>{
      const field=editor.current;
      if(!field)return;
      field.focus();field.setSelectionRange(index,index+length);
      field.scrollIntoView({block:"center"});
      const copy=field.cloneNode() as HTMLTextAreaElement;
      copy.style.cssText=`position:absolute;visibility:hidden;width:${field.clientWidth}px;height:0;min-height:0`;
      copy.value=field.value.slice(0,index);field.after(copy);
      field.scrollTop=copy.scrollHeight-field.clientHeight/2;copy.remove();
    });
  }
  const step=text!==undefined?2:plan?1:0;
  const states:Record<string,string>={PASS:"正文检查完成",NEEDS_USER_CONFIRMATION:"待律师确认",NEEDS_MATERIAL:"待补材料",NEEDS_BUSINESS_REVISION:"需修改后导出"};
  const outcome:Record<string,Tone>={PASS:"ok",NEEDS_USER_CONFIRMATION:"near",NEEDS_MATERIAL:"near",NEEDS_BUSINESS_REVISION:"miss"};
  const gaps=plan?.gaps.filter(gap=>priority==="全部"||gap.priority===priority)??[];
  const missing=[!caseId&&"选择案件",!form.client.trim()&&"委托方",!form.opponent.trim()&&"相对方",!form.facts.trim()&&"事实陈述",!form.goal.trim()&&"委托目标"].filter(Boolean);
  return <div className={styles.page}>
    <header className="page-heading"><Title>律师建议与初稿</Title><Link href="/counsel/studio">我的工作空间 →</Link></header>
    {caseId&&<ResearchDesk key={caseId+":"+researchEpoch} caseId={caseId} chosen={research} busy={busy} locked={!!plan}
      change={next=>{setResearch(next);setProposal(undefined);}} revise={()=>revise(()=>setResearch([]))}/>}
    <div className={styles.board}>
      <fieldset id="counsel-brief" disabled={busy} className={`ev-stage ${styles.brief}`} aria-label="案件与委托">
        <label className="field"><span>案件</span><select aria-label="选择案件" value={caseId} onChange={event=>chooseCase(event.target.value)}>
          <option value="">请选择案件</option>{cases.map(row=><option key={row.case.id} value={row.case.id}>#{row.case.id} · {row.case.title}</option>)}
        </select></label>

        {context?.history && <DraftHistory key={caseId} current={text} caseId={caseId} history={context.history} busy={busy} restore={id=>void restore(id)} hold={id=>void openHold(id,true)}/>}
        {caseId&&context&&<HoldHistory key={caseId+":"+holdRevision} caseId={caseId} revision={holdRevision} busy={busy}
          open={id=>void openHold(id)}/>}
        {caseId&&context&&<IssueSets key={caseId} caseId={caseId} records={context.records} busy={busy} locked={!!plan}
          selectionKey={JSON.stringify([selected,research,trace,held?.id,plan?.version,busy])}
          apply={picks=>{if(!plan&&currentCase.current===caseId)revise(()=>{
            setSelected(picks.selections.map(s=>s.id));setResearch(picks.research??[]);
            refreshResearch(n=>n+1);setTrace(true);
          });}}/>}
        {caseId && <section className={styles.evidence} aria-label="已采纳证据">
          <header><h2>已采纳证据</h2><small>选了 {selected.length} 项</small><button type="button" className="btn quiet sm"
            disabled={text!==undefined&&stale&&!text.trim()} onClick={verifyAgain}><RefreshCw />
            {text!==undefined&&stale?(pendingSaved?"从暂存重新核验":"暂存并重新核验"):"重新核验"}</button></header>
          {!context && !error && <LoadingState label="正在核验证据" />}
          {context?.records.map(row=><div key={row.id} className={styles.record} data-on={selected.includes(row.id)}>
            <label><input type="checkbox" checked={selected.includes(row.id)} disabled={selected.length>=12&&!selected.includes(row.id)}
              onChange={event=>{const on=event.target.checked;revise(()=>setSelected(on?[...selected,row.id]:selected.filter(value=>value!==row.id)));}}/><span>{row.title}<small>证据 #{row.id}，复核 #{row.review_id}</small></span></label>
            {row.history_evidence && <small>{row.history_evidence.issue_title ? "关联争点 · "+row.history_evidence.issue_title+"　" : ""}{row.history_evidence.scope}</small>}
            <details className="ev-more"><summary>{row.cards.length} 张证据卡</summary>{row.cards.map(card=><dl className="ev-dl" key={card.id}>
              <div><dt>{card.id} 观测</dt><dd>{card.observation}</dd></div><div><dt>支持范围</dt><dd>{card.support}</dd></div><div><dt>判断边界</dt><dd>{card.limit}</dd></div>
            </dl>)}</details>
          </div>)}
          {!!context?.unavailable && <p>{context.unavailable} 项缺少可核验的解释，已排除。</p>}
          {context && !selected.length && <p>{context.records.length?"还没选证据，":"本案没有已采纳的证据，"}建议只依据下面填写的内容。</p>}
        </section>}

        <div className={styles.two}>
          <div className="field"><span>代理立场</span><Seg label="代理立场" value={form.side} onChange={side=>{if(side!==form.side)change({side,template:held?form.template:"memo"});}} options={[{value:"claimant",label:"主张方",disabled:busy||!!held&&form.template==="defense"},{value:"respondent",label:"回应方",disabled:busy||!!held&&form.template==="claim"}]}/></div>
          <label className="field"><span>初稿类型</span><select disabled={!!held} value={form.template} onChange={event=>change({template:event.target.value})}><option value="memo">分析备忘录</option><option value="letter">律师函</option>
            {form.side==="claimant"?<option value="claim">民事起诉状</option>:<option value="defense">民事答辩状</option>}</select></label>
          <label className="field"><span>委托方</span><input value={form.client} maxLength={200} onChange={event=>change({client:event.target.value})}/></label>
          <label className="field"><span>相对方</span><input value={form.opponent} maxLength={200} onChange={event=>change({opponent:event.target.value})}/></label>
        </div>
        <label className="field"><span>事实陈述</span><textarea rows={4} maxLength={12000} placeholder="区分已核实事实、当事人陈述和争议事项" value={form.facts} onChange={event=>change({facts:event.target.value})}/></label>
        <label className="field"><span>委托目标或具体请求</span><textarea rows={2} maxLength={1500} placeholder="希望文书表达的具体请求" value={form.goal} onChange={event=>change({goal:event.target.value})}/></label>
        {!!research.length&&<small>本稿选用 {research.length} 个争点。生成建议时会重新核对每份采纳记录、证据与原文。</small>}
        {canTrace && <label className={styles.trace}><input type="checkbox" checked={trace} onChange={event=>{
          const on=event.target.checked;revise(()=>setTrace(on));
        }}/><span>引用技术观测<small>将已选观测写入初稿并逐行核对原值。版本演变的数字与范围说明需一并保留。</small></span></label>}
        <button type="button" className="button-primary" disabled={!context||text!==undefined||!Object.values(form).every(value=>value.trim())} onClick={()=>awaiting?void reconsider():void run("advice")}><ClipboardCheck/>{awaiting?"核对新材料":plan?"重新生成建议":"生成律师建议"}</button>
        <small>{awaiting?"重核期间保留原文书类型。核对新材料只生成对照，确认后再编辑原文。":"本地分析。委托和正文仅在保存初稿、暂存或生成对外稿留档时写入本案。"}</small>
      </fieldset>

      <section id="counsel-output" className={styles.output} aria-label="建议与初稿" aria-busy={busy}>
        {error && <ErrorState message={error}/>}
        {busy && <LoadingState label="正在核验证据和分析版本"/>}
        {held&&<HoldPanel key={held.id+":"+String(!!plan)} record={held} proposal={proposal} text={text} busy={busy}
          exit={()=>revise(()=>{setForm(initial);setSelected([]);setResearch([]);setTrace(true);},true)}
          accept={acceptProposal} locate={locateLine} replace={block=>void replaceSelection(block)}/>}
        {!plan ? awaiting?null:<div className={`ev-side ${styles.guide}`}>
          <h2>{missing.length?`还差 ${missing.length} 项`:"可以生成建议"}</h2>
          {missing.length>0 && <p>{missing.join("、")}</p>}
          <ol>{[["核对委托范围","明确代理立场和具体请求，把争议事实、当事人陈述和已核实材料分开写。"],["审查证明范围","逐项核对技术观测、支持范围和其他可能解释，按优先级安排补证。"],["确认后起草","编辑初稿并核对待确认项。Word 附页会保留证据版本与核验记录。"]].map(([title,body],i)=><li key={title}><b>{i+1}</b><div><strong>{title}</strong><p>{body}</p></div></li>)}</ol>
          <p className="push">研究法条与案例时，请先选择案件，打开上方「软件争点研究」。仅带入明确选用的复核记录。</p>
        </div> : <>
          {text===undefined ? <aside className="ev-side" data-tone="near" aria-label="核验计划">
            <p className="ev-count"><b>{plan.gaps.length}</b><span>项要核对</span></p>
            <p>{plan.approach}</p>
            <div className="ev-side-acts"><button type="button" className="btn" disabled={busy} onClick={()=>void run("draft")}><FilePenLine/>确认方向并起草{plan.title}</button></div>
          </aside> : <section id="counsel-draft" className={`ev-stage ${styles.draft}`} aria-label="初稿审阅">
            <header className="ev-head"><div><h2>{plan.title}（初稿）</h2></div><Seg small label="初稿视图" value={view} onChange={setView} options={[{value:"edit",label:"编辑正文"},{value:"parts",label:"逐段编辑"},{value:"read",label:"阅读预览"}]}/></header>
            {!!facts.length && <small className={styles.hint}>在阅读预览中点选带下划线的数字，可回查原值。改写后请重新检查。</small>}
            {view==="read"?<article className={styles.paper}><h3>{plan.title}（初稿）</h3>{text.split("\n").map((line,i)=>/^[一二三四五六]、/.test(line)?<h4 key={i}>{line}</h4>:<AnnotatedLine key={i} line={line} facts={facts} select={selectSource}/>)}</article>:
              view==="parts"?<ParagraphEditor text={text} busy={busy} update={update}/>:
              <textarea ref={editor} className={styles.editor} disabled={busy} aria-label="初稿正文" value={text} maxLength={50000} onChange={event=>update(event.target.value)}/>}
            {!!markers.length && <details className={`ev-more ${styles.markers}`}><summary>{markers.length} 处待核内容</summary><div>{markers.map((m,i)=><button type="button" key={i} onClick={()=>locate(m.index!,m[0].length)}><b>{i+1}</b><span>{text.slice(0,m.index).split("\n").pop()?.slice(-18)}<mark>{m[0]}</mark></span></button>)}</div></details>}
            <footer className="ev-foot"><span className="grow">{text.replace(/\s/g,"").length} 字</span>
              <span role="status">{snapshot?"待重核稿 #"+snapshot.id+(pendingSaved?" · 已暂存":" · 修改未暂存"):saved?"版本 #"+saved.id+(dirty?" · 修改未保存":" · 已保存"):"尚未保存"}</span>
              <button type="button" className="button-secondary" disabled={busy||pendingSaved||!text.trim()} onClick={()=>void saveHold()}>{snapshot?"另存待重核稿":"暂存待重核稿"}</button>
              <button type="button" className="button-secondary" disabled={busy||stale||!changed||!text.trim()} onClick={()=>void run("save")}>{saved?"另存新版本":"保存到本案"}</button>
              <button type="button" className="button-secondary" disabled={busy||stale||!text.trim()} onClick={()=>void run("review")}>出稿前检查</button>
            </footer>
            {(stale||snapshot)&&<aside className={styles.findings} aria-label="重新核对材料">
              <p>{stale?"当前依据需重核，正文仍保留。":"已保存待重核稿，旧预览和出稿确认已清除。"}重核只预选版本仍一致的材料。</p>
              {snapshot?.changes.map((message,i)=><small key={i}>{message}</small>)}
              <button type="button" className="button-secondary" disabled={busy||!text.trim()}
                onClick={()=>pendingSaved?void openHold(snapshot!.id):void saveHold(true)}>
                {pendingSaved?"打开暂存并重新选材":"暂存并重新选材"}</button>
            </aside>}
            <CheckList review={review} stale={stale}/>
            {review && <div className={`ban ${{ok:"ok",miss:"bad"}[outcome[review.status] as "ok"|"miss"]??""} ${styles.review}`} role="status"><strong>{states[review.status]??review.status}，由{review.owner}处理</strong>{review.actions.length>0&&<ul>{review.actions.map(action=><li key={action}>{action}</li>)}</ul>}</div>}
            {review?.findings && <Findings findings={review.findings} facts={facts} locate={locateLine} select={selectSource}/>}
            <section className={styles.internal} aria-label="内部审阅稿">
              <div><h3>内部审阅稿</h3><small>含核验附页、证据定位和未决事项，仅供内部审阅。</small></div>
              <button type="button" className="button-secondary" disabled={busy||stale||!text.trim()} onClick={()=>void run("export")}><FileDown/>检查并导出 Word</button>
            </section>
            <ExternalDraft key={review?.external?.digest??"unverified"} review={review} busy={busy} title={plan.title}
              locate={locateLine} release={digest=>void run("release",digest)}/>
            {receipt&&<ReleaseReceipt receipt={receipt}/>}
            <FactPanel facts={facts} active={source} select={setSource} busy={busy} insert={insertFact} checked={!!review}/>
          </section>}

          <ResearchPlan blocks={plan.research_blocks??[]} findings={review?.research_findings} text={text}
            disabled={busy} locate={locateLine} insert={block=>{
              if(text===undefined)return;
              const pos=editor.current?.selectionStart??text.length;
              const i=text.lastIndexOf("\n",pos-1)+1;
              const next=text.slice(0,i)+block+"\n"+text.slice(i);
              if(next.length>50000){setError("插入后将超过 50000 字，请先精简正文。");return;}
              update(next);locate(i,block.length);
            }}/>
          <section className={`ev-stage ${styles.plan}`} aria-label="核验建议">
            <header><h2>核验建议</h2><Seg small label="按优先级筛选" value={priority} onChange={setPriority} options={["全部","P0","P1","P2"].map(key=>({value:key,label:<>{PRIORITY[key]?.label??"全部"}<small>{plan.gaps.filter(gap=>key==="全部"||gap.priority===key).length}</small></>}))}/></header>
            {gaps.map((gap,index)=><article key={gap.source+gap.issue+index}>
              <Pip tone={PRIORITY[gap.priority]?.tone??"none"} label={PRIORITY[gap.priority]?.label??gap.priority}/>
              <div><h3>{gap.issue}</h3><p>{gap.risk}</p><p className={styles.next}><ArrowRight aria-hidden="true"/>{gap.action}</p>
                <details className="ev-more"><summary>待核材料{gap.source.includes(" · ")?"和证据原文":""}</summary><p>{gap.material}</p><p>来源：{gap.source}</p>
                  {active.map(row=>row.cards.filter(card=>gap.source===`证据 #${row.id} · ${card.id}`).map(card=><dl className="ev-dl" key={card.id}><div><dt>观测</dt><dd>{card.observation}</dd></div><div><dt>支持</dt><dd>{card.support}</dd></div><div><dt>边界</dt><dd>{card.limit}</dd></div></dl>))}
                </details></div>
            </article>)}
            {!gaps.length && <p>这一类没有要核对的事项。</p>}
            <details className="ev-more"><summary>起草步骤与规则来源</summary><ol className={styles.stages}>{plan.stages.map(stage=><li key={stage}>{stage}</li>)}</ol>
              <dl className="ev-dl"><div><dt>分析版本</dt><dd><code>{plan.version.slice(0,8)}</code></dd></div>{Object.entries(plan.sources).map(([repo,sha])=><div key={repo}><dt>{repo}</dt><dd><code>{sha.slice(0,10)}</code></dd></div>)}</dl></details>
            <small>{plan.research_blocks?.length?"本稿仅引用已选争点的采纳摘录。":"本稿未选用争点法源。"}内部稿附有核验记录，对外稿须另行确认。</small>
          </section>
        </>}
      </section>
    </div>
    {caseId&&<ReleaseLedger key={caseId} caseId={caseId} revision={ledgerRevision}/>}
    <Rail label="起草步骤" items={STEPS.map((label,i)=>({key:label,label,current:step===i,disabled:i>step,tone:i<step?"ok":i===step?"draft":"none",onSelect:()=>document.getElementById(i?"counsel-output":"counsel-brief")?.scrollIntoView({block:"start",behavior:"smooth"})}))}/>
  </div>;
}
