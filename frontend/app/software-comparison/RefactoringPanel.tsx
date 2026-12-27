import styles from './desk.module.css';

type Link = {
  left: [string,number]; right: [string,number]; names: string[];
  fingerprint: string; kind: string; points: number|null; gap: number|null; group: number|null; blocks: number;
};
type Side = { files:number; found:number; skipped:number; omitted:number; excluded:number;
  indexed:number; matched:number; covered:number; total:number; coverage:number|null };
export type Refactoring = {error:string; pairs:Link[]} | {
  sides:Side[]; pairs:Link[]; limit:string; partial:boolean; pruned:number; skipped_groups:number;
  singles:number; splits:number; merges:number; ambiguous:number; links:number;
};

export function RefactoringPanel({data,select}:{data:Refactoring;select?:(i:number)=>void}) {
  if ('error' in data) return <p role="alert" className="ban bad">{data.error}</p>;
  return <section className={styles.stack} aria-label="函数重构复核">
    <div className={styles.row}><h3>函数重构复核</h3><small>结构分析 · S15 / S16</small></div>
    <div className={styles.dimensions}>
      {data.sides.slice(0,2).map((s,i)=><div key={i}>
        <h4>{i?'B':'A'} · 函数体区间覆盖</h4>
        <strong>{s.coverage===null?'不可比':`${(100*s.coverage).toFixed(2)}%`}</strong>
        <p>{s.covered.toLocaleString()} / {s.total.toLocaleString()} 字节 · 匹配 {s.matched} / {s.indexed} 个函数</p>
      </div>)}
      <div><h4>函数对应关系</h4><strong>{data.singles} 对</strong>
        <p>另有疑似拆分 {data.splits} 组 · 合并 {data.merges} 组</p></div>
    </div>
    {data.partial&&<div className="ban">解析或匹配覆盖不足，已停算比例。候选裁剪 {data.pruned} 次，跳过 {data.skipped_groups} 个大型匹配组。</div>}
    <small>{data.limit}</small>
    <details className="ev-more"><summary>检测范围与评分说明 · {data.ambiguous} 对存在近分或竞争候选</summary>
      {data.sides.map((s,i)=><p key={i}>{['A','B','共同上游'][i]} · 跳过 {s.skipped} / {s.files} 个文件，发现 {s.found} 个函数，未索引 {s.omitted} 个{i<2?`，扣除上游 ${s.excluded} 个`:''}</p>)}
      <p>每份最多索引 2,048 个函数，单个函数体限 64 KiB。排序分依据归一化结构、调用与短小重复模式计算。分差是本对得分减去最强竞争项得分，低于 5 分时建议复核。分值不代表同源概率。</p>
    </details>
    {data.links===0 ? <small>当前范围内未找到符合条件的候选。</small> : <div className={styles.stack}>
      <small>展示 {data.pairs.length} / {data.links} 条对应关系{select?' · 选择一行查看双栏源码':''}</small>
      <div className={styles.pairs}>{data.pairs.map((p,i)=><button key={p.fingerprint} type="button" disabled={!select} className={styles.pair} onClick={()=>select?.(i)}>
        <span><b>{p.names[0]}</b><small>{p.left.join(':')}</small></span>
        <span><b>{p.names[1]}</b><small>{p.right.join(':')}</small></span>
        <span>{p.kind}<small>{p.group?`第 ${p.group} 组 · ${p.blocks} 个语句片段`:`排序分 ${p.points}${p.gap===null?'':` · 分差 ${p.gap}${p.gap<5?' · 需复核':''}`}`}</small></span>
      </button>)}</div>
    </div>}
  </section>;
}
