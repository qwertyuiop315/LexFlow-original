import { useState, type ReactNode } from "react";
import type { Quote } from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

type Fact = {
  id: string; text: string; actor: string; event: string; stage: string;
  start: number; end: number; cut: boolean; units: string[]; span: Quote & {key: string};
};
type Operation = "sum" | "subtract" | "difference";
export type Calculation = {left: string; right: string; operation: Operation; unit: string; confirmed: boolean};
export type FactReview = {facts: Fact[]; truncated: boolean; calculation?: Omit<Calculation, "confirmed"> & {value:string}};

const operations = {sum:"求和", subtract:"第一项减第二项", difference:"绝对差"};
const units = ["元", "万元", "亿元", "天", "个月"];

export default function FactCalculator({data, citation, disabled, clear, submit}: {
  data: FactReview; citation: (quote: Quote)=>ReactNode; disabled:boolean;
  clear: ()=>void; submit:(input: Calculation)=>void;
}) {
  const [choices, setChoices] = useState<string[]>([]);
  const [op, setOp] = useState<Operation>("sum");
  const [unit, setUnit] = useState("元");
  const [confirmed, setConfirmed] = useState(false);
  const [visible, setVisible] = useState(6);
  const {facts, calculation} = data;
  const reset = ()=>{ clear(); setConfirmed(false); };
  function toggle(id: string) {
    const next = choices.includes(id) ? choices.filter(x=>x!==id) : [...choices,id];
    const available = units.filter(u=>next.every(key=>facts.find(f=>f.id===key)?.units.includes(u)));
    if (!available.includes(unit)) setUnit(available[0] ?? "元");
    setChoices(next);
    reset();
  }
  const selected = choices.map(id=>facts.find(f=>f.id===id)).filter((f):f is Fact=>!!f);
  const allowed = units.filter(u=>selected.every(f=>f.units.includes(u)));
  const date = unit==="天" || unit==="个月";
  const operation = date ? "difference" : op;
  const expression = selected.map(f=>`${f.text} [${f.span.key}]`).join(operation==="sum" ? " ＋ " : " − ");
  return <article className={styles.card} aria-label="事实与引文">
    <div className={styles.toolbar}>
      <strong>事实候选 · {facts.length} 条</strong>
      <span className={styles.badge}>已选 {choices.length}/2</span>
    </div>
    {facts.length===0 ? <p className={styles.muted}>勾选的材料中没有可提取的数值或日期。</p> : <>
      <p className={styles.muted}>按问题相关性排列。请回查原句，按运算顺序选择两个金额或两个日期。主体、事件和审级均为推测。</p>
      {data.truncated && <p className={styles.warn}>只展示前 40 条，建议缩小材料范围。</p>}
      <div className={styles.pair}>
        {facts.slice(0,visible).map((f,index)=>{
          const position = choices.indexOf(f.id);
          return <div className={styles.fact} key={f.id}>
            <label className={styles.line}>
              <input type="checkbox" aria-label={`选择第${index+1}条 ${f.text} [${f.span.key}]`}
                disabled={disabled || !f.units.length || (position<0 && (choices.length>=2 || !f.units.some(u=>allowed.includes(u))))} checked={position>=0} onChange={()=>toggle(f.id)} />
              <strong>{f.text}</strong><small>[{f.span.key}] · 字符 {f.start+1}–{f.end}</small>
              {position>=0 && <span className={styles.badge}>第{position+1}项</span>}
            </label>
            <small className={styles.muted}>{[f.actor||"主体待核", f.event||"事件待核", f.stage].filter(Boolean).join(" · ")}</small>
            {f.cut && <small className={styles.warn}>句子可能在片段边界截断，仅供查看。</small>}
            {!f.cut && !f.units.length && <small className={styles.muted}>格式或范围不支持复算，仅供查看。</small>}
            {citation(f.span)}
          </div>;
        })}
      </div>
      {visible<facts.length && <div><button type="button" className="btn quiet sm" onClick={()=>setVisible(visible+6)}>继续显示事实（余 {facts.length-visible} 条）</button></div>}
      {facts.length>1 && <div className={styles.calculator}>
        <div className={styles.line}>
          <strong>手动复算</strong>
          <select aria-label="计算结果单位" disabled={disabled} value={unit} onChange={e=>{setUnit(e.target.value);reset();}}>
            {allowed.map(u=><option key={u}>{u}</option>)}
          </select>
          <select aria-label="运算方式" value={operation} disabled={disabled || date} onChange={e=>{setOp(e.target.value as Operation);reset();}}>
            {Object.entries(operations).map(([key,label])=><option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <p className={styles.muted}>{unit==="个月" ? "自然月序号相减，忽略日。" : unit==="天" ? "仅按完整日期计算日历日差。" : "金额按所选单位换算，减法保留正负号。"} 不判断付款是否履行或违约责任。</p>
        {selected.length===2 && <>
          <p className={styles.answer}>{operation==="difference" ? `| ${expression} |` : expression}</p>
          <label className={styles.line}><input type="checkbox" disabled={disabled} checked={confirmed} onChange={e=>{clear();setConfirmed(e.target.checked);}} />
            我已核对两处原句、主体、事项和单位，确认所选数值可以比较且未重复计入。
          </label>
          <div><button type="button" className="button-primary" disabled={disabled || !confirmed}
            onClick={()=>submit({left:choices[0],right:choices[1],unit,operation,confirmed})}>按原文复算</button></div>
          {calculation && <output aria-label="复算结果" className={styles.answer}>复算结果　<strong>{calculation.value}</strong> · 待人工复核</output>}
        </>}
      </div>}
    </>}
  </article>;
}
