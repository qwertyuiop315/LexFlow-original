import {useState} from 'react';
import {api,apiErrorMessage} from '@/lib/api';
import {downloadBlob} from '@/lib/local-vision';
import styles from './desk.module.css';

type Pair={left:[string,number];right:[string,number];score:number;fingerprint:string;kind:string};
export type Semantic={error:string;pairs:Pair[]}|{model:string;revision:string;limit:string;pairs:Pair[];
  coverage:{found:number;budget?:number;encoded?:number;truncated?:number;skipped:number;capped:boolean;excluded?:number}[]};

export function SemanticPanel({data,select}:{data:Semantic;select?:(index:number)=>void}){
  if('error' in data)return <p role="alert" className="matter-alert">{data.error}</p>;
  return <section className={styles.stack} aria-label="本地代码语义复核">
    <div className={styles.row}><h3>本地代码语义复核</h3><small>{data.model} · {data.revision.slice(0,10)}</small></div>
    <div className={styles.note}><p>{data.limit}</p>
      {data.coverage.map((c,i)=><small key={i} style={{display:'block'}}>{['A','B','共同上游'][i]} · 发现 {c.found} 个函数 · 跳过 {c.skipped} 个文件 {c.capped?` · 已达 ${c.budget??48} 个函数上限`:''}
        {i<2?` · 编码 ${c.encoded} 个 · 截断 ${c.truncated} 个 · 扣除上游 ${c.excluded} 个`:''}</small>)}
    </div>
    {data.pairs.length===0 && <p>未获得可比较函数，请检查解析范围和共同上游。</p>}
    {data.pairs.map((pair,i)=><button type="button" className={styles.pair} key={pair.fingerprint} disabled={!select} onClick={()=>select?.(i)}>
      <span>A · {pair.left.join(':')}</span><span>B · {pair.right.join(':')}</span><strong>余弦 {pair.score.toFixed(4)}</strong>
    </button>)}
  </section>;
}

export function VerificationKit({report}:{report:{sha256:string}}){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function run(){
    setBusy(true);setError('');
    try{
      const data=await api<{archive:string}>('/software-comparisons/tools/verification-kit',{method:'POST',body:JSON.stringify(report)});
      downloadBlob(new Blob([Uint8Array.from(atob(data.archive),c=>c.charCodeAt(0))],{type:'application/zip'}),`LexFlow-复验-${report.sha256.slice(0,12)}.zip`);
    }catch(e){setError(apiErrorMessage(e,'复验包生成失败。'));}finally{setBusy(false);}
  }
  return <><button className="button-secondary" onClick={run} disabled={busy}>{busy?'生成中…':'下载离线复验包'}</button>{error&&<small role="alert">{error}</small>}</>;
}
