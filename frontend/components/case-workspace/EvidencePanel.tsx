"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { api, apiErrorMessage } from "@/lib/api";
import ArgumentPanel, {type Argument, type ReviewInput} from "./ArgumentPanel";
import LayerReview, { type Layers } from "./LayerReview";
import EventGraph, { type Graph } from "./EventGraph";
import FactCalculator, { type Calculation, type FactReview } from "./FactCalculator";
import JointTimeline, { type Joint } from "./JointTimeline";
import styles from "./DossierPanel.module.css";

export type Quote = { document_id: number; version: number; start: number; end: number; passage_id: number; quote: string };
export type EvidenceReview = {
  answer: string; query: string; relation: string; reason: string; spans: (Quote & {key: string})[];
  status: "withheld" | "review_required" | "abstained";
};
type Preview = EvidenceReview & { mode: "local" | "manual" | "extract" };
const modes = { local: "本机模型", manual: "人工修订", extract: "原文摘录" };
const statuses = { withheld: "已拦截", review_required: "待人工复核", abstained: "已拒答" };

export function RevokeFeedback({ count, disabled, revoke }: {count: number; disabled: boolean; revoke: () => void}) {
  const confirm = useConfirmation();
  if (!count) return null;
  return <button className="btn quiet sm" type="button" disabled={disabled}
    onClick={async () => {
      if (await confirm({ title: "撤销本案核对反馈？", description: `将删除本案全部 ${count} 条授权反馈。材料及其他问答记录不受影响。`,
        confirmLabel: "确认撤销并清除", cancelLabel: "保留反馈", tone: "destructive" })) revoke();
    }}>撤销并清除反馈（{count}）</button>;
}

export default function EvidencePanel({root, revision, pending, saved, citation, write, onError}: {
  root: string; revision: string; pending: boolean; saved: EvidenceReview[];
  citation: (quote: Quote) => ReactNode; onError: (e: unknown) => void;
  write: (action: "feedback" | "revoke", body?: object) => void;
}) {
  const [query, setQuery] = useState("");
  const [layers,setLayers] = useState<Layers|null>(null);
  const [hits, setHits] = useState<Quote[] | null>(null);
  const [ids, setIds] = useState<number[]>([]);
  const [draft, setDraft] = useState("");
  const [result, setResult] = useState<Preview | null>(null);
  const [joint, setJoint] = useState<Joint | null>(null);
  const [argument,setArgument]=useState<Argument|null>(null);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [facts, setFacts] = useState<FactReview | null>(null);
  const [topic, setTopic] = useState("付款");
  const [consent, setConsent] = useState(false);
  const [waiting, setWaiting] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  const disabled = pending || Boolean(waiting);
  const payload = {query:query.trim(), passages:ids};
  const reset = () => { setConsent(false); setResult(null); setJoint(null); setFacts(null); setGraph(null); setArgument(null); setError(""); };
  const select = (id:number) => {
    setIds(ids.includes(id) ? ids.filter(k=> k !== id) : [...ids,id]);
    setDraft(""); reset();
  };
  async function preview(action: "layers" | "search" | "check" | "joint" | "facts" | "calculate" | "graph" | "argument", manual = false, calculation?:ReviewInput | Calculation | {cross:{pair:string; confirmed:true}}) {
    if (disabled || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    if (action === "argument" && argument) { setError(""); } else if (action === "calculate") {
      setError(""); setFacts(facts && {...facts, calculation:undefined});
    } else reset();
    if (action === "search" || action === "layers") { setHits(null); setLayers(null); setIds([]); setDraft(""); }
    setWaiting(action);
    if (!manual && (action === "search" || action === "check")) setDraft("");
    try {
      const body = action === "joint" ? {revision, passages:ids, topic}
        : action === "argument" || action === "graph" || action === "facts" || action === "calculate" ? {revision,...payload,...calculation}
        : action === "search" || action === "layers" ? {revision, query:payload.query} : {revision,...payload, answer:manual ? draft.trim() : null};
      const request = {method:"POST", signal:controller.signal, body:JSON.stringify(body)};
      const value = await api<Quote[] | Layers | Preview | Joint | FactReview | Argument | Graph>(`${root}/evidence/${action}`,request);
      if (controller.signal.aborted) return;
      // A completed response can arrive after a concurrent withdrawal in another tab.
      const current = await api<{status: string; revision: string}>(root, {signal:controller.signal});
      if (controller.signal.aborted) return;
      if (current.revision !== revision || current.status !== "ready") {
        onError(new Error("材料或记忆已变化，本次核对失效。"));
        return;
      }
      if (Array.isArray(value)) {
        setHits(value); setIds(value.slice(0,4).map(h=>h.passage_id));
      } else if ("items" in value) {
        setLayers(value); setHits(value.items.map(x=>x.span));
        const pair=value.pairs.find(x=>x.decision==="open");
        setIds(pair ? [pair.left,pair.right] : value.items.slice(0,4).map(x=>x.span.passage_id));
      } else if ("sources" in value) {
        setArgument(value);
      } else if ("facts" in value) {
        setFacts(value);
      } else if ("events" in value) {
        setGraph(value);
      } else if ("nodes" in value) {
        setJoint(value);
      } else {
        setResult(value);
        if (value.status !== "withheld") setDraft(value.answer);
      }
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof Error && "status" in e && (e.status === 422 || e.status === 503)) setError(apiErrorMessage(e, "请检查输入后重试。"));
      else onError(e);
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setWaiting("");
    }
  }
  return <section className={styles.stack} aria-label="证据核对" aria-busy={disabled}>
    <p>从本案已确认的脱敏副本查找原句。请使用脱敏称谓。预览不会保存问题或回答。</p>
    <form className={styles.ask} onSubmit={e=>{e.preventDefault(); if(query.trim()) void preview("search");}}>
      <input autoComplete="off" disabled={disabled} aria-label="核对问题" placeholder="例如，合同约定的违约金是多少？" maxLength={500} value={query}
        onChange={e=>{setQuery(e.target.value); setLayers(null); setHits(null); setIds([]); setDraft(""); reset();}} />
      <button className="button-primary" disabled={disabled || !query.trim()}>查找核对材料</button>
    </form>
    <div className={styles.line}>
      <button type="button" className="btn sm" disabled={disabled || !query.trim()} onClick={()=>void preview("layers")}>长卷分层核对</button>
      <small>按材料分组并补查差异，重新检索会清空修订。</small>
    </div>
    {layers && <LayerReview data={layers} disabled={disabled} choose={next=>{setIds(next);setDraft("");reset();}} />}
    {waiting && <p role="status">{waiting === "search" ? "正在检索本案…" : "正在本机核对问题、回答与引文…"}</p>}
    {error && <p className={styles.warn} role="alert">{error}</p>}
    {hits && (hits.length ? <>
      <p className={styles.muted}>已选 {ids.length} 段，最多 4 段。仅核对勾选内容，请同时保留反向材料。更换材料会重排编号并清空修订。</p>
      <div className={styles.pair}>
        {hits.map(hit=>{
          const index = ids.indexOf(hit.passage_id);
          return <article className={styles.card} key={hit.passage_id}>
            <label className={styles.line}>
              <input type="checkbox" disabled={disabled || (index<0 && ids.length>=4)} checked={index>=0} onChange={()=>select(hit.passage_id)} />
              {index>=0 && <strong>[E{index+1}]</strong>} 材料 #{hit.document_id} · 片段 #{hit.passage_id}
            </label>
            {citation(hit)}
          </article>;
        })}
      </div>
      <div className={styles.line}>
        <button type="button" className="btn sm" disabled={disabled || !ids.length} onClick={()=>void preview("facts")}>提取事实与引文</button>
        <small className={styles.muted}>回查数值与日期，可选两项复算。</small>
      </div>
      <div className={styles.line}>
        <button type="button" className="btn sm" disabled={disabled || !ids.length} onClick={()=>void preview("graph")}>查看事实关系图谱</button>
        <small className={styles.muted}>按主体和合同核对请求、裁判与履行记录。</small>
      </div>
      {!argument && <div className={styles.line}>
        <button type="button" className="btn sm" disabled={disabled || !ids.length} onClick={()=>void preview("argument")}>论证与逐句核对</button>
        <small className={styles.muted}>整理正反材料，检查脱敏草稿中的原文引用。</small>
      </div>}
      {argument && <ArgumentPanel value={argument} disabled={disabled} citation={citation} submit={v=>void preview("argument",false,v)} />}
      {graph && <EventGraph graph={graph} citation={citation} disabled={disabled} onReview={pair=>void preview("graph",false,{cross:{pair,confirmed:true}})} />}
      {facts && <FactCalculator data={facts} citation={citation} disabled={disabled}
        clear={()=>{setError("");setFacts({...facts,calculation:undefined});}}
        submit={input=>void preview("calculate",false,input)} />}
      <div className={styles.stack}>
        <div className={styles.line}>
          <select aria-label="时序核对事项" value={topic} disabled={disabled} onChange={e=>{setTopic(e.target.value);setJoint(null);}}>
            <option>付款</option><option>交付</option>
          </select>
          <button type="button" className="btn sm" disabled={disabled || ids.length<2} onClick={()=>void preview("joint")}>联合核对时序</button>
          <small className={styles.muted}>从两份以上材料比对约定与履行日期。检索问题只用于查找材料。</small>
        </div>
        {joint && <JointTimeline result={joint} citation={citation} />}
      </div>
      <div className={styles.line}>
        <button type="button" className="button-primary" disabled={disabled || !ids.length} onClick={()=>void preview("check")}>生成并核对</button>
        <span className={styles.muted}>使用本机模型，未配置时摘录原句。请核实主体、审级和实际履行情况。</span>
      </div>
      {result && <article className={styles.card} aria-label="核对结果">
        <div className={styles.line}><strong>{statuses[result.status]}</strong><span className={styles.badge}>{result.relation}</span><small>{modes[result.mode]}</small></div>
        <p className={styles.answer}>{result.answer}</p>
        <p className={result.status === "withheld" ? styles.warn : styles.muted}>{result.reason}</p>
        {result.spans.map(span=><div key={span.key}><strong>[{span.key}] 支持原句</strong>{citation(span)}</div>)}
      </article>}
      <div className={styles.ask}>
        <input disabled={disabled || !ids.length} aria-label="人工修订答案" maxLength={500} autoComplete="off" value={draft}
          placeholder="简短回答，句末标 [E1]，或填材料不足" onChange={e=>{setDraft(e.target.value);reset();}} />
        <button type="button" className="btn sm" disabled={disabled || !ids.length || !draft.trim()} onClick={()=>void preview("check",true)}>核对修订</button>
      </div>
      {result && result.status !== "withheld" && <div className={styles.stack}>
        <label className={styles.line}>
          <input type="checkbox" disabled={disabled} checked={consent} onChange={e=>setConsent(e.target.checked)} />
          我已复核，仅授权本案保存此问题、答案与引文位置。不会跨案分享或自动训练。
        </label>
        <div><button className="btn sm" type="button" disabled={disabled || !consent || saved.length>=20}
          onClick={()=>write("feedback",{...payload,answer:result.answer,confirmed:consent})}>保存本案反馈</button></div>
      </div>}
    </> : <p className={styles.warn}>未找到相关材料，请核对问题或补充材料。</p>)}
    {saved.length>0 && <div className={styles.stack}>
      <div className={styles.toolbar}><strong>本案已授权反馈 · {saved.length}/20</strong>
        <RevokeFeedback count={saved.length} disabled={disabled} revoke={()=>write("revoke")} /></div>
      {[...saved].reverse().map((item,i)=><details className={styles.card} key={i}>
        <summary>{item.query}</summary>
        <p>{item.answer}</p>
        {item.spans.map(span=><div key={span.key}>[{span.key}]{citation(span)}</div>)}
      </details>)}
    </div>}
  </section>;
}
