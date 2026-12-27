import styles from "./desk.module.css";

type Commit = {commit:string;date:string|null};
export type Advanced = {error:string} | {
  git:{summary:string;status:string;timelines?:Commit[][];scanned?:number[]};
  coverage:{functions:number;skipped:number;files_skipped:number}[];
  rows:{label:string;similarity:number|null;remaining:number;excluded:number;samples:string[]}[];
  library:{digest:string;packages:number;files:number;excluded:number;checked:number;
    hits:{side:string;path:string;package:string;source:string;license:string;exact:boolean;shared:number|null}[]};
};
export function AdvancedPanel({value}:{value:Advanced}) {
  if('error' in value)return <p role="alert" className="ban bad">{value.error}</p>;
  const {git,library,coverage,rows}=value;
  return <section className={styles.stack} aria-label="增强分析报告">
    <h3>函数关系与来源</h3>
    <div className={styles.dimensions}>
      {rows.map(row=><div key={row.label}><h4>{row.label}</h4>
        <strong>{row.similarity===null?"不适用":`${(row.similarity*100).toFixed(2)}%`}</strong>
        <p>剩余 {row.remaining} 种 · 上游扣除 {row.excluded} 种</p>
        {!!row.samples.length && <details className="ev-more"><summary>查看函数位置</summary>{row.samples.map((text,i)=><p key={i}>{text}</p>)}</details>}
      </div>)}
      <div><h4>开源文件排除</h4><strong>{library.excluded} / {library.checked}</strong><p>含上游 · {library.packages} 个 npm 包 · {library.files} 个 JS 基线文件</p></div>
    </div>
    <small>{coverage.map((row,i)=>`${['A','B','上游'][i]} 跳过 ${row.files_skipped} 个文件、${row.skipped} 个函数`).join('　')}。复杂语句、分析超限或样本不足时比例不适用。静态关系仅供核验。</small>
    <details className="ev-more"><summary>开源库命中与版本 · {library.hits.length} 条</summary>
      <p>仅从增强指标中排除字节一致的文件。片段匹配保留供人工核对。</p>
      {library.hits.map((hit,i)=><p key={i}>{hit.side} · {hit.path} ↔ {hit.package}/{hit.source} · {hit.license} · {hit.exact?'一致，已排除':`${hit.shared} 个片段指纹，待核验`}</p>)}
      <small>索引 SHA-256　{library.digest}</small>
    </details>
    <div className={styles.note}><h4>Git 提交谱系</h4><p>{git.summary}</p>
      {git.timelines?.map((path,i)=><details className="ev-more" key={i}><summary>作品 {i?'B':'A'} · 读取 {git.scanned?.[i]} 条 · {path.length>1?'沿父提交回溯':'版本记录'}</summary>
        {path.map(item=><p key={item.commit}>{item.date??'读取窗口外'}　{item.commit}</p>)}</details>)}
      {git.timelines && <small>{git.status==='partial'?'历史窗口有限。':''}时间取自提交记录，不能确定首次创作时间或作者。</small>}
    </div>
  </section>;
}
