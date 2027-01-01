"use client";

import {useState, type ReactNode} from "react";
import type {Quote} from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

const labels = {support:"支持材料", oppose:"反向材料", law:"依据引文"};
type Role = keyof typeof labels;
export type ReviewInput = {selection:string; roles:Record<string,Role>; draft:string};
export type Argument = {
  selection:string; issue:string; topic:string; question:string; followup:string;
  sources:Record<string,Quote>; sections:Record<Role,string[]>; conclusion:string; gaps:string[];
  steps:string[]; comparisons:{left:string; right:string; differences:string[]}[];
  checks:{text:string; key:string; flags:string[]; matched:boolean; semantic?:{status:string; title:string; reasons:string[]}|null}[];
};

export default function ArgumentPanel({value,disabled,citation,submit}:{value:Argument; disabled:boolean;
  citation:(quote:Quote)=>ReactNode; submit:(input:ReviewInput)=>void}) {
  const [roles,setRoles]=useState<ReviewInput["roles"]>({});
  const [draft,setDraft]=useState("");
  const [submitted,setSubmitted]=useState<Argument|null>(null);
  const changed=()=>setSubmitted(null);
  const ready=submitted && submitted!==value;
  return <article className={styles.card} aria-label="论证与逐句核对">
    <strong>争点 · {value.topic}</strong>
    <p>{value.issue}</p><p>{value.question}</p>
    <p className={styles.muted}>请按争点标注原句。S 编号仅用于本次核对。摘录不包含句末标点，点击引文可回查上下文。</p>
    {Object.entries(value.sources).map(([k,span])=><div className={styles.stack} key={k}>
      <div className={styles.line}>
        <strong>[{k}]</strong>
        <select aria-label={`${k} 材料用途`} value={roles[k]||""} disabled={disabled} onChange={e=>{
          const next={...roles}; if(e.target.value) next[k]=e.target.value as Role; else delete next[k];
          setRoles(next); changed();
        }}><option value="">暂不引用</option>{Object.entries(labels).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select>
        <button type="button" className="btn quiet sm" disabled={disabled||draft.length+span.quote.length+k.length+4>4000}
          onClick={()=>{setDraft((draft?draft+"\n":"")+span.quote+`[${k}]。`);changed();}}>摘录 {k}</button>
      </div>{citation(span)}
    </div>)}
    <label className={styles.stack}>脱敏草稿（选填）
      <textarea aria-label="脱敏草稿" rows={5} maxLength={4000} placeholder="每句末尾加原句编号，如原文[S1]。" disabled={disabled} autoComplete="off" value={draft} onChange={e=>{setDraft(e.target.value);changed();}} />
    </label>
    <small className={styles.muted}>仅逐字一致计为匹配。转述、矛盾和推断提示由本地规则生成，请回查原句。匹配不能证明主张成立。草稿不保存。</small>
    <div className={styles.line}><button type="button" className="button-primary" disabled={disabled} onClick={()=>{setSubmitted(value);submit({selection:value.selection,roles,draft});}}>整理论证并核对草稿</button></div>
    {ready && <section className={styles.stack} aria-label="论证核对结果">
      {(Object.keys(labels) as Role[]).map(role=><div key={role}><strong>{labels[role]}</strong>
        {value.sections[role].length?value.sections[role].map(k=><p key={k}>[{k}] {value.sources[k].quote}</p>):<p className={styles.muted}>未标注</p>}</div>)}
      {value.comparisons.map(row=><p key={row.left+row.right}>[{row.left}] 与 [{row.right}] · {row.differences.length?`请核实${row.differences.join("、")}的差异`:"未检出词面差异，仍需核实上下文"}</p>)}
      {value.steps.length>0 && <div className={styles.stack}><strong>论证路径 · 待核实</strong>{value.steps.map((step,i)=><p key={i}>{step}</p>)}</div>}
      {value.checks.length>0 && <strong>逐句核对 · {value.checks.filter(c=>c.matched).length} / {value.checks.length} 匹配</strong>}
      {value.checks.map((row,i)=><div key={i} className={styles.card}><strong className={row.matched?styles.muted:styles.warn}>第 {i+1} 句 · {row.matched?"原文匹配":row.flags.join("、")}</strong><p>{row.text}</p>
        {row.semantic && !row.matched && <div className={styles.stack}>
          <strong className={styles.warn}>{row.semantic.title}</strong>
          {row.semantic.reasons.map(reason=><small key={reason}>{reason}</small>)}
        </div>}
        {!row.matched && value.sources[row.key] && citation(value.sources[row.key])}</div>)}
      <strong>待补与核实</strong><p>{value.followup}</p><p className={value.gaps.length?styles.warn:styles.muted}>{value.conclusion}</p>
    </section>}
  </article>;
}
