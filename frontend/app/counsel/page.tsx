"use client";

import { useEffect, useRef, useState } from "react";
import { ClipboardCheck, FileDown, FilePenLine, Scale, ShieldCheck, ListChecks, FolderOpen, ArrowRight, BookOpenCheck } from "lucide-react";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import styles from "./counsel.module.css";

type Evidence = {id:number; title:string; version:string; review_id:number; cards:{id:string;observation:string;support:string;limit:string}[]};
type Context = {records:Evidence[]; unavailable:number};
type Advice = {version:string; approach:string; title:string; stages:string[]; sources:Record<string,string>;
  gaps:{issue:string;priority:string;material:string;action:string;source:string;risk:string}[]};
type Review = {status:string;actions:string[];owner:string;docx?:string};
const initial = {client:"",opponent:"",facts:"",goal:"",side:"claimant",template:"memo"};
const post = <T,>(route:string,data:unknown) => api<T>(`/counsel/${route}`,{method:"POST",body:JSON.stringify(data)});

export default function CounselPage() {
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

  function reset() {
    if(text && !window.confirm("调整分析材料会清除当前初稿。确认继续？"))return false;
    setPriority("全部");setPreview(false);setPlan(undefined);setReview(undefined);setText(undefined);setError("");return true;
  }
  function change(values:Partial<typeof initial>){if(reset())setForm({...form,...values});}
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
      if(action==="advice" || action==="draft") document.getElementById("counsel-output")?.scrollIntoView({block:"start"});
    } catch(reason){
      setError(apiErrorMessage(reason,"处理失败，请核对材料与输入内容。"));
      document.getElementById("counsel-output")?.scrollIntoView({block:"start"});
    }
    finally {setBusy(false);}
  }
  const active=context?.records.filter(row=>selected.includes(row.id))??[];
  const cards=active.reduce((n,row)=>n+row.cards.length,0);
  const markers=Array.from((text??"").matchAll(/【待[^】\n]*】/g));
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
  return <div className={`content-matters ${styles.desk}`}>
    <header className={styles.head}>
      <div><span className={styles.eyebrow}><Scale size={16}/> 律师工作台　/　内部审阅</span><h1>律师建议与初稿</h1></div>
      <div className={styles.steps}>{["案件与委托","核验建议","初稿审阅"].map((label,i)=><span key={label} aria-current={step===i?"step":undefined}><b>0{i+1}</b>{label}</span>)}</div>
    </header>
    <div className={styles.columns}>
      <fieldset disabled={busy} className={`matter-panel ${styles.form}`}>
        <h2><FolderOpen size={20}/>案件与委托</h2>
        <label>选择案件<select value={caseId} onChange={event=>{if(reset()){recheck.current=null;setCaseId(event.target.value);setForm(initial);setSelected([]);setContext(undefined);}}}>
          <option value="">请选择案件</option>{cases.map(row=><option key={row.case.id} value={row.case.id}>#{row.case.id} · {row.case.title}</option>)}
        </select></label>
        {caseId && <div className={styles.evidence}>
          <div className={styles.bar}><strong>已采纳证据 · {selected.length} 项入选</strong><button className="button-secondary" onClick={()=>{if(reset()){if(context)recheck.current=active;setContext(undefined);setSelected([]);setReload(value=>value+1);}}}>重新核验</button></div>
          {!context && <small>等待核验</small>}
          {context?.records.map(row=><div key={row.id}>
            <label className={styles.choice}><input type="checkbox" checked={selected.includes(row.id)} disabled={selected.length>=12&&!selected.includes(row.id)} onChange={event=>{if(reset())setSelected(event.target.checked?[...selected,row.id]:selected.filter(value=>value!==row.id));}}/>#{row.id} · {row.title}</label>
            <details><summary>复核 #{row.review_id} · {row.cards.length} 张证据卡</summary>{row.cards.map(card=><p key={card.id}><b>{card.id}　</b>{card.observation}<br/>支持范围　{card.support}<br/>判断边界　{card.limit}</p>)}</details>
          </div>)}
          {!!context?.unavailable && <small>{context.unavailable} 项缺少可核验的解释，已排除。</small>}
          {!selected.length && <small>当前仅依据录入内容分析，未引用技术证据。</small>}
        </div>}
        <div className={styles.two}>
          <label>代理立场<select value={form.side} onChange={event=>change({side:event.target.value,template:"memo"})}><option value="claimant">主张方</option><option value="respondent">回应方</option></select></label>
          <label>初稿类型<select value={form.template} onChange={event=>change({template:event.target.value})}><option value="memo">分析备忘录</option><option value="letter">律师函</option>
            {form.side==="claimant"?<option value="claim">民事起诉状</option>:<option value="defense">民事答辩状</option>}</select></label>
          <label>委托方<input value={form.client} maxLength={200} onChange={event=>change({client:event.target.value})}/></label>
          <label>相对方<input value={form.opponent} maxLength={200} onChange={event=>change({opponent:event.target.value})}/></label>
        </div>
        <label>事实陈述<textarea rows={4} maxLength={12000} placeholder="区分已核实事实、当事人陈述和争议事项" value={form.facts} onChange={event=>change({facts:event.target.value})}/></label>
        <label>委托目标或具体请求<textarea rows={2} maxLength={1500} placeholder="请填写希望文书表达的具体请求" value={form.goal} onChange={event=>change({goal:event.target.value})}/></label>
        <button className="button-primary" disabled={!context||text!==undefined||!Object.values(form).every(value=>value.trim())} onClick={()=>run("advice")}><ClipboardCheck size={17}/>生成律师建议</button>
        <small>本地规则分析 · 不向外部模型发送材料。原案件保持只读，离开前请导出初稿。</small>
      </fieldset>
      <section id="counsel-output" className={`matter-panel ${styles.output}`}>
        {error && <p className="matter-alert" role="alert">{error}</p>}
        {busy && <p role="status">正在核验证据和分析版本…</p>}
        {!plan ? <>
          <h2><BookOpenCheck size={20}/>审阅准备</h2>
          <div className={styles.brief}><span><ShieldCheck size={17}/> 本次材料</span>
            <strong>{caseId?cases.find(row=>String(row.case.id)===caseId)?.case.title:"请先选择案件"}</strong>
            {selected.length?`${selected.length} 份技术报告　·　${cards} 张证据卡` : "未选技术报告，建议仅依据录入的陈述生成。"}</div>
          {[["核对委托范围","明确代理立场和具体请求。将争议事实、当事人陈述和已核实材料分开记录。"], ["审查证明范围","逐项核对技术观测、支持范围和其他可能解释，按优先级安排补证。"],["确认后起草","编辑初稿并核对待确认项。Word 附页保留证据版本与核验记录。"]].map(([title,body],i)=><div className={styles.guide} key={title}><b>0{i+1}</b><div><strong>{title}</strong><p>{body}</p></div></div>)}
          <small>分析范围限于本次材料，未检索法规与类案。</small>
        </> : <>
          <div className={styles.bar}><h2><ListChecks size={20}/>{text===undefined?"律师核验建议":plan.title}</h2><small>{text===undefined?`${cards} 张证据卡`:"内部初稿"} · {plan.version.slice(0,8)}</small></div>
          <details open={text===undefined} className={styles.plan}>
            <summary>核验计划 · {plan.gaps.length} 项</summary>
            <div className={styles.brief}><span><Scale size={17}/>{form.side==="claimant"?"主张方":"回应方"}　/　{plan.title}</span>{plan.approach}</div>
            <div className={styles.tabs}>{["全部","P0","P1","P2"].map((key,i)=><button type="button" key={key} aria-pressed={priority===key} onClick={()=>setPriority(key)}>{["全部","优先核验","补充材料","定稿核对"][i]} {plan.gaps.filter(g=>!i||g.priority===key).length}</button>)}</div>
            {plan.gaps.filter(g=>priority==="全部"||g.priority===priority).map((gap,index)=><article key={gap.source+gap.issue+index} className={styles.item}>
              <div className={styles.bar}><strong><b data-level={gap.priority}>{gap.priority}</b>{gap.issue}</strong><small>{gap.source}</small></div>
              <p>{gap.risk}</p><p className={styles.next}><ArrowRight size={16}/>{gap.action}</p>
              <details><summary>查看待核材料{gap.source.includes(" · ")?"和证据原文":""}</summary><p>{gap.material}</p>
                {active.map(row=>row.cards.filter(c=>gap.source===`证据 #${row.id} · ${c.id}`).map(c=><div key={c.id} className={styles.evidence}><p>观测　{c.observation}</p><p>支持　{c.support}</p><p>边界　{c.limit}</p></div>))}
              </details>
            </article>)}
            <small>起草步骤　{plan.stages.join(" → ")}</small>
          </details>
          {text===undefined ? <button className="button-primary" disabled={busy} onClick={()=>run("draft")}><FilePenLine size={17}/>确认方向并起草{plan.title}</button> : <>
            <div className={styles.bar}><div className={styles.tabs}>{["编辑正文","阅读预览"].map((label,i)=><button key={label} aria-pressed={preview===!!i} onClick={()=>setPreview(!!i)}>{label}</button>)}</div><small>{text.replace(/\s/g,"").length} 字　·　{markers.length} 处待核</small></div>
            {preview?<article className={styles.paper}><h3>{plan.title}（初稿）</h3>{text.split("\n").map((line,i)=>/^[一二三四五六]、/.test(line)?<h4 key={i}>{line}</h4>:<p key={i}>{line}</p>)}</article>:
              <textarea ref={editor} className={styles.editor} disabled={busy} aria-label="初稿正文" value={text} maxLength={50000} onChange={event=>{setText(event.target.value);setReview(undefined);}}/>}
            {!!markers.length && <details className={styles.markers}><summary>定位待核内容 · {markers.length} 处</summary>{markers.map((m,i)=><button key={i} onClick={()=>locate(m.index!,m[0].length)}>{i+1}　{text.slice(0,m.index).split("\n").pop()?.slice(-18)}{m[0]}</button>)}</details>}
            <div className={styles.bar}><button className="button-secondary" disabled={busy||!text.trim()} onClick={()=>run("review")}>出稿前检查</button>
              <button className="button-primary" disabled={busy||!text.trim()} onClick={()=>run("export")}><FileDown size={16}/>检查并导出 Word 初稿</button></div>
            {review && <div className={styles.lead} role="status" data-block={review.status==="NEEDS_BUSINESS_REVISION"}><strong>{states[review.status]??review.status} · {review.owner}</strong>{review.actions.map(action=><p key={action}>{action}</p>)}</div>}
          </>}
          <small>未检索法规与类案。文书仅供律师内部审阅，证据卡与补强建议另附一页。</small>
          <details><summary>合作规则来源</summary>{Object.entries(plan.sources).map(([repo,sha])=><p key={repo}>{repo} · {sha.slice(0,10)}</p>)}</details>
        </>}
      </section>
    </div>
  </div>;
}
