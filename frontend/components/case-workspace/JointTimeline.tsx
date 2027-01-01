import type { ReactNode } from "react";
import type { Quote } from "./EvidencePanel";
import styles from "./DossierPanel.module.css";

type EventNode = {
  id: number; kind: string; day: string | null; blocking: boolean; span: Quote & {key: string};
};
export type Joint = {
  status: "withheld" | "review_required"; answer: string; reason: string; topic: string;
  nodes: EventNode[]; edges: {from:number; to:number; relation:string}[]; support: number[];
};

export default function JointTimeline({result, citation}: {result:Joint; citation:(quote:Quote)=>ReactNode}) {
  const blocked = result.status === "withheld";
  return <article className={styles.card} aria-label="联合核对结果">
    <div className={styles.toolbar}>
      <strong>{result.topic}时序 · {result.nodes.length} 条记载</strong>
      <span className={styles.badge}>{blocked ? "已拦截" : "待人工复核"}</span>
    </div>
    <p className={styles.answer}>{result.answer}</p>
    <p className={blocked ? styles.warn : styles.muted}>{result.reason}</p>
    <small className={styles.muted}>只比较勾选原句中的日历日期。请核对补充协议效力、履行条件和遗漏材料，不能据此认定违约。无明确日期的记载列在最后。</small>
    <ol className={styles.timeline}>
      {result.nodes.map(node=><li key={node.id}>
        <div className={styles.line}>
          <strong>#{node.id} · {node.day ?? "日期待核"}</strong>
          <span className={node.blocking ? styles.badge : undefined}>[{node.span.key}] {node.kind}</span>
          {result.support.includes(node.id) && <small>计算依据</small>}
        </div>
        {citation(node.span)}
        {result.edges.filter(edge=>edge.from===node.id).map(edge=>
          <small key={edge.relation} className={styles.muted}>{edge.relation} #{edge.to}　</small>)}
      </li>)}
    </ol>
  </article>;
}
