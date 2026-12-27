"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowRight, ClipboardCheck, FileDown, FilePenLine, RefreshCw } from "lucide-react";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import "@/components/evidence.css";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Rail } from "@/components/shell/Rail";
import { Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import styles from "./counsel.module.css";

type Evidence = {id:number; title:string; version:string; review_id:number; cards:{id:string;observation:string;support:string;limit:string}[]};
type Context = {records:Evidence[]; unavailable:number};
type Advice = {version:string; approach:string; title:string; stages:string[]; sources:Record<string,string>;
  gaps:{issue:string;priority:string;material:string;action:string;source:string;risk:string}[]};
type Review = {status:string;actions:string[];owner:string;docx?:string};
const PRIORITY: Record<string, { label: string; tone: Tone }> = {
  P0: { label: "优先核验", tone: "miss" }, P1: { label: "补充材料", tone: "near" }, P2: { label: "定稿核对", tone: "none" },
};
const STEPS = ["案件与委托", "核验建议", "初稿审阅"];
const initial = {client:"",opponent:"",facts:"",goal:"",side:"claimant",template:"memo"};
const post = <T,>(route:string,data:unknown) => api<T>(`/counsel/${route}`,{method:"POST",body:JSON.stringify(data)});

export default function CounselPage() {
  const confirm=useConfirmation();
  const [cases,setCases]=useState<CaseOverview[]>([]);
  const [caseId,setCaseId]=useState("");
  const [context,setContext]=useState<Context>();
  const [selected,setSelected]=useState<number[]>([]);
  const [form,setForm]=useState(initial);
  const [plan,setPlan]=useState<Advice>();
  const [text,setText]=useState<string>();
  const [review,setReview]=useState<Review>();
  const editor=useRef<HTMLTextAreaElement>(null);
  const [priority,setPriority]=useState("全部");
  const [preview,setPreview]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const recheck=useRef<Evidence[]|null>(null);
  const [reload,setReload]=useState(0);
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
      }else if(query.get("case")===caseId && id){
        if(data.records.some(item=>item.id===id))setSelected([id]);
        else setError("入口所指证据未通过版本核验，请核对最新复核记录。");
      }
      setContext(data);
    }).catch(reason=>{if(!controller.signal.aborted)setError(apiErrorMessage(reason,"证据读取失败"));});
    return ()=>controller.abort();
  },[caseId,reload]);

  /** 改材料会让已有的建议和初稿失效；写过初稿时先问一句。 */
  function revise(apply:()=>void) {
    const clear=()=>{setPriority("全部");setPreview(false);setPlan(undefined);setReview(undefined);setText(undefined);setError("");apply();};
    if(text===undefined)return clear();
    void confirm({title:"清除当前初稿？",description:"调整分析材料后，现在的建议和初稿都会清掉，需要重新生成。要保留请先导出。",confirmLabel:"清除并调整",tone:"destructive"}).then(ok=>{if(ok)clear();});
  }
  function change(values:Partial<typeof initial>){revise(()=>setForm({...form,...values}));}
  function chooseCase(id:string){revise(()=>{recheck.current=null;setCaseId(id);setForm(initial);setSelected([]);setContext(undefined);});}
  function verifyAgain(){revise(()=>{if(context)recheck.current=active;setContext(undefined);setSelected([]);setReload(value=>value+1);});}
  async function run(action:"advice"|"draft"|"review"|"export") {
    if(!context)return;
    const selections=context.records.filter(item=>selected.includes(item.id)).map(({id,version,review_id})=>({id,version,review_id}));
    const brief={...form,case_id:Number(caseId),selections};
    setBusy(true);setError("");setReview(undefined);
    if(action==="advice"){setPlan(undefined);setPriority("全部");}
    try {
      if(action==="advice")setPlan(await post<Advice>(action,brief));
      else if(plan){
        const approved={brief,version:plan.version,approved:true};
        if(action==="draft")setText((await post<{text:string}>(action,approved)).text);
        else {
          const result=await post<Review>("review",{...approved,text,export:action==="export"});
          setReview({...result,docx:undefined});
          if(result.docx)downloadBlob(new Blob([Uint8Array.from(atob(result.docx),ch=>ch.charCodeAt(0))],{type:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),`${plan.title}-内部初稿.docx`);
        }
      }
      if(action==="advice" || action==="draft") show("counsel-output");
    } catch(reason){
      setError(apiErrorMessage(reason,"处理失败，请核对材料与输入内容。"));
      show("counsel-output");
    }
    finally {setBusy(false);}
  }
  const active=context?.records.filter(row=>selected.includes(row.id))??[];
  const cards=active.reduce((n,row)=>n+row.cards.length,0);
  const markers=Array.from((text??"").matchAll(/【待[^】\n]*】/g));
  function show(id:string){
    // 宽屏两栏并排，已经看得见就不滚动
    const box=document.getElementById(id);
    if(box && (box.getBoundingClientRect().top<0 || box.getBoundingClientRect().top>window.innerHeight*.6))box.scrollIntoView({block:"start",behavior:"smooth"});
  }
  function locate(index:number,length:number){
    setPreview(false);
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
  const states:Record<string,string>={PASS:"结构检查通过",NEEDS_USER_CONFIRMATION:"待律师确认",NEEDS_MATERIAL:"待补材料",NEEDS_BUSINESS_REVISION:"需修改后导出"};
  const outcome:Record<string,Tone>={PASS:"ok",NEEDS_USER_CONFIRMATION:"near",NEEDS_MATERIAL:"near",NEEDS_BUSINESS_REVISION:"miss"};
  const gaps=plan?.gaps.filter(gap=>priority==="全部"||gap.priority===priority)??[];
  const missing=[!caseId&&"选择案件",!form.client.trim()&&"委托方",!form.opponent.trim()&&"相对方",!form.facts.trim()&&"事实陈述",!form.goal.trim()&&"委托目标"].filter(Boolean);
  return <div className={styles.page}>
    <header className="page-heading"><Title>律师建议与初稿</Title></header>
    <div className={styles.board}>
      <fieldset id="counsel-brief" disabled={busy} className={`ev-stage ${styles.brief}`} aria-label="案件与委托">
        <label className="field"><span>案件</span><select aria-label="选择案件" value={caseId} onChange={event=>chooseCase(event.target.value)}>
          <option value="">请选择案件</option>{cases.map(row=><option key={row.case.id} value={row.case.id}>#{row.case.id} · {row.case.title}</option>)}
        </select></label>

        {caseId && <section className={styles.evidence} aria-label="已采纳证据">
          <header><h2>已采纳证据</h2><small>选了 {selected.length} 项</small><button type="button" className="btn quiet sm" onClick={verifyAgain}><RefreshCw />重新核验</button></header>
          {!context && !error && <LoadingState label="正在核验证据" />}
          {context?.records.map(row=><div key={row.id} className={styles.record} data-on={selected.includes(row.id)}>
            <label><input type="checkbox" checked={selected.includes(row.id)} disabled={selected.length>=12&&!selected.includes(row.id)}
              onChange={event=>{const on=event.target.checked;revise(()=>setSelected(on?[...selected,row.id]:selected.filter(value=>value!==row.id)));}}/><span>{row.title}<small>证据 #{row.id}，复核 #{row.review_id}</small></span></label>
            <details className="ev-more"><summary>{row.cards.length} 张证据卡</summary>{row.cards.map(card=><dl className="ev-dl" key={card.id}>
              <div><dt>{card.id} 观测</dt><dd>{card.observation}</dd></div><div><dt>支持范围</dt><dd>{card.support}</dd></div><div><dt>判断边界</dt><dd>{card.limit}</dd></div>
            </dl>)}</details>
          </div>)}
          {!!context?.unavailable && <p>{context.unavailable} 项缺少可核验的解释，已排除。</p>}
          {context && !selected.length && <p>{context.records.length?"还没选证据，":"本案没有已采纳的证据，"}建议只依据下面填写的内容。</p>}
        </section>}

        <div className={styles.two}>
          <div className="field"><span>代理立场</span><Seg label="代理立场" value={form.side} onChange={side=>{if(side!==form.side)change({side,template:"memo"});}} options={[{value:"claimant",label:"主张方",disabled:busy},{value:"respondent",label:"回应方",disabled:busy}]}/></div>
          <label className="field"><span>初稿类型</span><select value={form.template} onChange={event=>change({template:event.target.value})}><option value="memo">分析备忘录</option><option value="letter">律师函</option>
            {form.side==="claimant"?<option value="claim">民事起诉状</option>:<option value="defense">民事答辩状</option>}</select></label>
          <label className="field"><span>委托方</span><input value={form.client} maxLength={200} onChange={event=>change({client:event.target.value})}/></label>
          <label className="field"><span>相对方</span><input value={form.opponent} maxLength={200} onChange={event=>change({opponent:event.target.value})}/></label>
        </div>
        <label className="field"><span>事实陈述</span><textarea rows={4} maxLength={12000} placeholder="区分已核实事实、当事人陈述和争议事项" value={form.facts} onChange={event=>change({facts:event.target.value})}/></label>
        <label className="field"><span>委托目标或具体请求</span><textarea rows={2} maxLength={1500} placeholder="希望文书表达的具体请求" value={form.goal} onChange={event=>change({goal:event.target.value})}/></label>
        <button type="button" className="button-primary" disabled={!context||text!==undefined||!Object.values(form).every(value=>value.trim())} onClick={()=>void run("advice")}><ClipboardCheck/>{plan?"重新生成建议":"生成律师建议"}</button>
        <small>用本地规则分析，不向外部模型发送材料。初稿不会自动保存，离开前请导出。</small>
      </fieldset>

      <section id="counsel-output" className={styles.output} aria-label="建议与初稿" aria-busy={busy}>
        {error && <ErrorState message={error}/>}
        {busy && <LoadingState label="正在核验证据和分析版本"/>}
        {!plan ? <div className={`ev-side ${styles.guide}`}>
          <h2>{missing.length?`还差 ${missing.length} 项`:"可以生成建议"}</h2>
          {missing.length>0 && <p>{missing.join("、")}</p>}
          <ol>{[["核对委托范围","明确代理立场和具体请求，把争议事实、当事人陈述和已核实材料分开写。"],["审查证明范围","逐项核对技术观测、支持范围和其他可能解释，按优先级安排补证。"],["确认后起草","编辑初稿并核对待确认项。Word 附页会保留证据版本与核验记录。"]].map(([title,body],i)=><li key={title}><b>{i+1}</b><div><strong>{title}</strong><p>{body}</p></div></li>)}</ol>
          <p className="push">分析范围限于本次材料，没有检索法规与类案。</p>
        </div> : <>
          {text===undefined ? <aside className="ev-side" data-tone="near" aria-label="核验计划">
            <p className="ev-count"><b>{plan.gaps.length}</b><span>项要核对</span></p>
            <p>{plan.approach}</p>
            <div className="ev-side-acts"><button type="button" className="btn" disabled={busy} onClick={()=>void run("draft")}><FilePenLine/>确认方向并起草{plan.title}</button></div>
          </aside> : <section className={`ev-stage ${styles.draft}`} aria-label="初稿审阅">
            <header className="ev-head"><div><h2>{plan.title}（初稿）</h2></div><Seg small label="初稿视图" value={preview?"read":"edit"} onChange={value=>setPreview(value==="read")} options={[{value:"edit",label:"编辑正文"},{value:"read",label:"阅读预览"}]}/></header>
            {preview?<article className={styles.paper}><h3>{plan.title}（初稿）</h3>{text.split("\n").map((line,i)=>/^[一二三四五六]、/.test(line)?<h4 key={i}>{line}</h4>:<p key={i}>{line}</p>)}</article>:
              <textarea ref={editor} className={styles.editor} disabled={busy} aria-label="初稿正文" value={text} maxLength={50000} onChange={event=>{setText(event.target.value);setReview(undefined);}}/>}
            {!!markers.length && <details className={`ev-more ${styles.markers}`}><summary>{markers.length} 处待核内容</summary><div>{markers.map((m,i)=><button type="button" key={i} onClick={()=>locate(m.index!,m[0].length)}><b>{i+1}</b><span>{text.slice(0,m.index).split("\n").pop()?.slice(-18)}<mark>{m[0]}</mark></span></button>)}</div></details>}
            <footer className="ev-foot"><span className="grow">{text.replace(/\s/g,"").length} 字</span>
              <button type="button" className="button-secondary" disabled={busy||!text.trim()} onClick={()=>void run("review")}>出稿前检查</button>
              <button type="button" className="button-primary" disabled={busy||!text.trim()} onClick={()=>void run("export")}><FileDown/>检查并导出 Word</button></footer>
            {review && <div className={`ban ${{ok:"ok",miss:"bad"}[outcome[review.status] as "ok"|"miss"]??""} ${styles.review}`} role="status"><strong>{states[review.status]??review.status}，由{review.owner}处理</strong>{review.actions.length>0&&<ul>{review.actions.map(action=><li key={action}>{action}</li>)}</ul>}</div>}
          </section>}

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
            <small>没有检索法规与类案。文书仅供律师内部审阅，证据卡与补强建议另附一页。</small>
          </section>
        </>}
      </section>
    </div>
    <Rail label="起草步骤" items={STEPS.map((label,i)=>({key:label,label,current:step===i,disabled:i>step,tone:i<step?"ok":i===step?"draft":"none",onSelect:()=>document.getElementById(i?"counsel-output":"counsel-brief")?.scrollIntoView({block:"start",behavior:"smooth"})}))}/>
  </div>;
}
