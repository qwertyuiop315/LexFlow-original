import {useState} from 'react';
import {api,apiErrorMessage} from '@/lib/api';
import {downloadBlob} from '@/lib/local-vision';
import styles from './desk.module.css';
import css from './benchmark.module.css';

type Rate={tp:number;fp:number;tn:number;fn:number;skipped:number;total:number;precision:number|null;recall:number|null;f1:number|null;fpr:number|null;coverage:number|null};
const names={TP:'命中',TN:'正确排除',FP:'误报',FN:'漏检',NA:'不可评'};
type Row={id:string;language:string;family:string;outcome:keyof typeof names;hits:number;elapsed_ns:number};
type Report={schema:string;time:string;summary:Rate;language:Record<string,Rate>;family:Record<string,Rate>;suite:string;outcomes:string;rows:Row[];
  hashes:Record<string,string>;toolchain:{python:string;system:string;arch:string};timing:{wall_ns:number;cpu_ns:number;python_peak:number;median_ns:number;p95_ns:number};
  semantic:{status:string;revision?:string;model?:string;correct?:number;suite?:string;rows?:{source:number;target:number;actual:number|null;score:number|null}[]};
  behavior:{count:number;runs:{name:string;mismatches:number;median_ns:number|null}[]}};
const pct=(v:number|null)=>v===null?'—':`${(v*100).toFixed(2)}%`;
const ms=(n:number)=>`${(n/1e6).toFixed(2)} ms`;
function save(r:Report,csv=false){
  const body=csv?['编号,语言,场景,结果,候选数,耗时纳秒',...r.rows.map(x=>[x.id,x.language,x.family,names[x.outcome],x.hits,x.elapsed_ns].join(','))].join('\n'):JSON.stringify(r,null,2);
  downloadBlob(new Blob([csv?'\uFEFF':'',body],{type:csv?'text/csv':'application/json'}),`LexFlow-P6-${r.time.slice(0,19).replaceAll(':','-')}.${csv?'csv':'json'}`);
}
function compare(old:Report,current:Report){
  if(!Array.isArray(old.rows)||old.schema!==current.schema||old.suite!==current.suite||old.rows.length!==current.rows.length)throw Error();
  const changed:string[]=[];
  current.rows.forEach((r,i)=>{
    const prev=old.rows[i];
    if(prev.id!==r.id||prev.language!==r.language||prev.family!==r.family||!Object.hasOwn(names,prev.outcome))throw Error();
    if(prev.outcome!==r.outcome)changed.push(`${r.id} ${names[prev.outcome]} → ${names[r.outcome]}`);
  });
  const model=old.semantic.status==='ok'&&current.semantic.status==='ok'&&current.semantic.suite===old.semantic.suite?
    `模型 ${String(old.semantic.revision).slice(0,10)} → ${current.semantic.revision?.slice(0,10)}，对应正确 ${Number(old.semantic.correct)} → ${current.semantic.correct}。`:'两次均需启用同一组语义样本才可比较模型。';
  return `结构引擎 ${(old.hashes['logic.py']||old.hashes['correspondence.py']).slice(0,10)} → ${(current.hashes['logic.py']||current.hashes['correspondence.py']).slice(0,10)}。${changed.length} 项判定变化。${changed.join('、')} ${model}`;
}

export function BenchmarkPanel(){
  const [report,setReport]=useState<Report>();
  const [baseline,setBaseline]=useState('');
  const [professional,setProfessional]=useState(false);
  const [model,setModel]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [axis,setAxis]=useState<'family'|'language'>('family');
  const [filter,setFilter]=useState('');
  async function run(){
    setBusy(true);setError('');setBaseline('');setFilter('');setReport(undefined);
    const body=new FormData();body.append('professional',String(professional));body.append('model',String(model));
    try{setReport(await api<Report>('/software-comparisons/tools/benchmark',{method:'POST',body}));}
    catch(e){setError(apiErrorMessage(e,'评测未完成，请检查本地依赖。'));}finally{setBusy(false);}
  }
  const s=report?.summary;
  return <section className={`matter-panel ${styles.stack}`} aria-label="检测引擎评测">
    <div className={styles.row}><h2>检测引擎评测</h2><small>本地运行 · 不读取案件材料</small></div>
    <div className={styles.row}><label className={css.option}><input type="checkbox" checked={professional} disabled={busy} onChange={e=>setProfessional(e.target.checked)}/> 评测逻辑依赖规则</label><label className={css.option}><input type="checkbox" checked={model} disabled={busy} onChange={e=>setModel(e.target.checked)}/> 同时评测本地跨语言模型</label>
      <button type="button" className="button-secondary" disabled={busy} onClick={run}>{busy?'正在评测…':'运行内置评测'}</button></div>
    <small>使用九种语言的合成样本，检查函数匹配与重构检测。各语言复用了相同的算式，结果仅供版本回归，不能推算实际案件准确率。</small>
    {error&&<p role="alert">{error}</p>}
    {report&&s&&<>
      <div className={styles.stats}>{[['精确率',s.precision],['召回率',s.recall],['F1',s.f1],['误报率',s.fpr],['可评比例',s.coverage]].map(([k,v])=><div key={String(k)}><small>{k}</small><strong>{pct(v as number|null)}</strong></div>)}<div><small>样本总数</small><strong>{s.total}</strong></div></div>
      <div className={styles.note}>命中 {s.tp} · 正确排除 {s.tn} · 误报 {s.fp} · 漏检 {s.fn} · 不可评 {s.skipped}。不可评样本单列，未计入精确率与召回率。</div>
      <div className={styles.row}><h3>分组表现</h3><div className={styles.tabs}><div>{(['family','language'] as const).map(k=><button type="button" key={k} aria-pressed={k===axis} onClick={()=>{setAxis(k);setFilter('');}}>{k==='family'?'按场景':'按语言'}</button>)}</div></div></div>
      <small>绿色为正确判定，橙色为误报或漏检，灰色为不可评。选择分组查看样本。</small>
      <div className={css.groups}>{Object.entries(report[axis]).map(([key,r])=><button type="button" key={key} aria-pressed={filter===key} onClick={()=>setFilter(filter===key?'':key)}>
        <span>{key}</span><span className={css.bar}><i style={{width:`${100*(r.tp+r.tn)/r.total}%`}}/><i style={{width:`${100*(r.fp+r.fn)/r.total}%`}}/></span><small>{r.skipped===r.total?'不可评':`正确 ${r.tp+r.tn}/${r.total-r.skipped}`}{r.skipped>0&&r.skipped<r.total?` · 跳过 ${r.skipped}`:''}</small>
      </button>)}</div>
      <details className={styles.fold} open={!!filter}><summary>{filter||'误报、漏检及不可评样本'} · 点击分组查看明细</summary>
        {report.rows.filter(r=>filter?r[axis]===filter:!['TP','TN'].includes(r.outcome)).map(r=><div className={styles.pair} key={r.id}><span>{r.language} · {r.id}</span><span>{r.family}</span><strong>{names[r.outcome]} · {ms(r.elapsed_ns)}</strong></div>)}
      </details>
      <div className={styles.dimensions}>
        <div><h3>静态分析耗时</h3><strong>{ms(report.timing.wall_ns)}</strong><p>中位 {ms(report.timing.median_ns)} · P95 {ms(report.timing.p95_ns)}</p><p>CPU {ms(report.timing.cpu_ns)} · Python 分配峰值 {(report.timing.python_peak/1048576).toFixed(2)} MiB</p></div>
        <div><h3>受控行为测试</h3><strong>{report.behavior.count} 组输入</strong>{report.behavior.runs.map(r=><p key={r.name}>{r.name} · {r.mismatches?`${r.mismatches} 项偏差，排除计时`:ms(r.median_ns!)}</p>)}</div>
        <div><h3>Python → TypeScript</h3><strong>{report.semantic.status==='ok'?`${report.semantic.correct} / ${report.semantic.rows?.length}`:report.semantic.status==='disabled'?'未启用':'模型不可用'}</strong>
          {report.semantic.rows?.map(r=><p key={r.source}>第 {r.source} 行 → {r.actual??'无'} · 预期第 {r.target} 行</p>)}<small>{report.semantic.model}</small></div>
      </div>
      <small>耗时含 Python 内存追踪开销。行为测试只运行内置函数，先校验输出，再预热两轮、交错测量八轮。模型与性能均单独统计。</small>
      <div className={styles.row}><h3>版本对照</h3><div className={styles.actions}><button className="button-secondary" onClick={()=>save(report)}>导出评测 JSON</button><button className="button-secondary" onClick={()=>save(report,true)}>下载明细 CSV</button></div></div>
      <label className={styles.remote}>选择此前导出的同样本 JSON，仅在浏览器中读取<input type="file" accept=".json" onChange={async e=>{
        const file=e.target.files?.[0];if(!file)return;
        try{if(file.size>1024*1024)throw Error();setBaseline(compare(JSON.parse(await file.text()),report));}catch{setBaseline('样本或文件格式不一致，无法直接对照。');}
      }}/></label>
      {baseline&&<p role="status">{baseline}</p>}
      <small className={css.hash}>{report.toolchain.system} · {report.toolchain.arch} · Python {report.toolchain.python} · 样本 SHA-256 {report.suite}</small>
    </>}
  </section>;
}
