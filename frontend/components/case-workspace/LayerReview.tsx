import type { Quote } from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

export type Layers = {
  documents:number; segments:number; characters:number; windows:number; matched_documents:number;
  omitted_documents:number; omitted_hits:number; omitted_pairs:number; limited:boolean;
  summaries:{document_id:number; characters:number; segments:number; matches:number; ids:number[]; signals:string[]}[];
  pairs:{left:number; right:number; reason:string; decision:"open"|"reviewed"}[];
  items:{span:Quote; direct:boolean}[];
};

export default function LayerReview({data,choose,disabled}:{data:Layers; choose:(ids:number[])=>void; disabled:boolean}) {
  return <article className={styles.card} aria-label="长卷分层核对">
    <strong>长卷分层核对</strong>
    <p>扫描 {data.documents} 份材料，共 {data.characters} 字、{data.segments} 段，另查 {data.windows} 个跨段窗口。直接命中 {data.matched_documents} 份。</p>
    {data.summaries.map(row=><div className={styles.line} key={row.document_id}>
      <strong>材料 #{row.document_id}</strong>
      <span>{row.characters} 字 · {row.segments} 段 · {row.matches ? `命中 ${row.matches} 处` : "差异补查"}</span>
      <span>展示片段 {row.ids.map(id=>`#${id}`).join("、")}</span>
      {row.signals.length>0 && <small>所示片段内的事件标签（可能包含其他事项） {row.signals.join("，")}</small>}
    </div>)}
    {!!data.items.length && <p>跨材料差异线索仅供复核，请确认是否属于同一事项。未提示差异不代表各方陈述一致。</p>}
    {data.pairs.map((pair,i)=><div className={styles.line} key={i}>
      <span>{pair.decision==="open"?"待核对":"已复核"} · {pair.reason}</span>
      <button type="button" className="btn sm" disabled={disabled} onClick={()=>choose([pair.left,pair.right])}>只选片段 #{pair.left} 与 #{pair.right}</button>
    </div>)}
    {data.limited && <p className={styles.warn}>事件索引已达上限，标签与差异可能不完整。</p>}
    {!!(data.omitted_hits || data.omitted_pairs) && <p className={styles.warn}>尚有 {data.omitted_documents} 份命中材料未展示，合计省略 {data.omitted_hits} 处命中、{data.omitted_pairs} 条差异。请缩小问题范围。</p>}
  </article>;
}
