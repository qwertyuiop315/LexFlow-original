import styles from './desk.module.css';

type Slice={control:number;uses:number;lines:number[];signature:string};
type RangePair = {
  left:[string,number]; right:[string,number]; ends:[number,number];
  tokens:number; fingerprint:string; kind:string;
};
export type Expression = {
  alignment?: import("./AlignmentReview").Alignment;
  pairs:RangePair[]; total:number; partial:boolean; baseline:boolean; window:number; shared:number;
  filters:{upstream:number; repeated:number; simple:number; retained:number; idiom?:number};
  sides:{masked:number; hex:number; short:number; indexed:number; omitted:number; strings?:number; arithmetic?:number; dispatch?:number}[];
};

export function ExpressionReview({data,select}:{data:Expression;select?:(index:number)=>void}) {
  const {filters}=data;
  return <section className={styles.stack} aria-label="具体表达复核">
    <h3>思想与表达筛查，{data.total} 段待核</h3>
    <p>仅比较函数体中的连续实现。请分别记录功能目标、接口或标准约束，以及作者可以自由选择的写法。</p>
    <div className={styles.dimensions}>
      <div><h4>共同窗口</h4><strong>{data.shared}</strong><p>每窗 {data.window} 个词元</p></div>
      <div><h4>上游可解释</h4><strong>{data.baseline?filters.upstream:'未提供'}</strong><p>另滤去重复 {filters.repeated}、低多样性 {filters.simple}{filters.idiom ? `、通用交换 ${filters.idiom}` : ''}</p></div>
      <div><h4>保留窗口</h4><strong>{filters.retained}</strong><p>按双方连续位置合并</p></div>
    </div>
    {data.partial&&<p className="ban">覆盖不足，请核对未解析文件、窗口长度与处理上限。</p>}
    {data.sides.some(side=>side.dispatch)&&<p className="ban">存在循环内多分支调度结构，请人工核对控制流。该结构也可能来自普通状态机。</p>}
    <details className="ev-more"><summary>查看归一化与覆盖记录</summary>
      {data.sides.map((side,index)=>side.strings!==undefined&&<p key={index}>{['A','B','上游'][index]} · 字符串还原 {side.strings}，常量折叠 {side.arithmetic}，多分支调度线索 {side.dispatch}</p>)}
      {data.sides.map((side,index)=><p key={index}>{['A','B','上游'][index]} · {side.indexed} 个窗口，短函数 {side.short}，超限 {side.omitted}，疑似混淆标识符出现 {side.masked} 次，转换十六进制整数 {side.hex} 次</p>)}
    </details>
    {data.pairs.map((pair,index)=><button type="button" key={pair.fingerprint} disabled={!select} className={styles.pair} onClick={()=>select?.(index)}>
      <span>{pair.left.join(':')}–{pair.ends[0]}</span><span>{pair.right.join(':')}–{pair.ends[1]}</span><b>{pair.tokens} 词元</b>
    </button>)}
    <small>按长度展示前 32 段，预览自起始行起最多 40 行。请在复核意见中注明片段位置、可替代写法及排除理由。</small>
  </section>;
}
type Pair={names:string[];kind:string;fingerprint:string;left:[string,number];right:[string,number];slices:(Slice|null)[]};
export type Professional={error:string;pairs:Pair[]}|{pairs:Pair[];matched:number;changed:number;repeated:number;level:string;reasons:string[];cautions:string[];limit:string;sides:{found:number;indexed:number;skipped:number;omitted:number;templates:number;sliced?:number;references:Record<string,number>}[]};
const labels:Record<string,string>={internal:'项目内',standard:'标准库',external:'外部候选',relative:'相对导入',dynamic:'动态调用',unresolved:'未解析',ambiguous:'多义',unique:'唯一同名'};
export function Logic({data,select}:{data:Professional;select?:(index:number)=>void}){
  if('error' in data)return <p role="alert" className="ban bad">{data.error}</p>;
  return <section className={styles.stack} aria-label="逻辑依赖分析">
    <h3>返回值与依赖路径，{data.matched} 对候选</h3>
    <div className={styles.dimensions}>{data.sides.map((s,i)=><div key={i}><h4>{['作品 A','作品 B','共同上游'][i]}</h4><strong>{s.indexed}<small> / {s.found} 个函数</small></strong>
      <p>切片 {s.sliced??0} 个</p>
      <small>模板 {s.templates}　跳过文件 {s.skipped}　超限函数 {s.omitted}</small>
      <p>{Object.entries(s.references).map(([key,count])=>`${labels[key]??key} ${count}`).join(' · ')}</p></div>)}</div>
    <small>{data.limit} 最多展示 32 对，优先列出常量变化。依赖按名称推测。</small>
    {data.pairs.map((pair,i)=><details className="ev-more" key={pair.fingerprint}><summary>{pair.kind}　{pair.names.join(' ↔ ')}</summary>
      {pair.slices.map((s,j)=><p key={j}>{j?'B':'A'} · {pair[j?'right':'left'].join(':')}　{s?`数据依赖 ${s.uses} · 控制依赖 ${s.control} · 涉及行 ${s.lines.join('、')}`:'无可用切片'}</p>)}
      {select&&<button type="button" className="btn sm" onClick={()=>select(i)}>查看对应源码</button>}</details>)}
  </section>;
}
