import {useState} from 'react';
import {api,apiErrorMessage,type CaseOverview} from '@/lib/api';
import {downloadBlob} from '@/lib/local-vision';
import styles from './desk.module.css';
import {Seg} from '@/components/ui/Slide';
import {ExpressionReview,type Expression} from './Logic';

type NativeReport={error:string}|{engine:string;pairs:{left:string;right:string;signature:string}[];
  sides:{eligible:number;attempted:number;failed:number;short:number;scope?:{sampled?:number;pages?:number};rows:{rva:string;preview:string}[]}[]};

function NativeResults({data}:{data:NativeReport}) {
  if('error' in data)return <p>{data.error}</p>;
  return <>
    <h3>{data.engine} · 伪代码抽样</h3>
    {data.sides.map((side,index)=><details className="ev-more" key={index}>
      <summary>{index?'B':'A'} · 入选 {side.attempted}/{side.eligible}，有效 {side.rows.length}，失败 {side.failed}，过滤 {side.short}</summary>
      {side.scope?.pages&&<p>执行区域抽样 {side.scope.sampled} / {side.scope.pages} 个分区，入选比例仅针对区内函数。</p>}
      {!side.rows.length&&<p>未恢复有效函数，无法判断伪代码是否对应。</p>}
      {side.rows.map(row=><div key={row.rva}><strong>RVA {row.rva}</strong><pre>{row.preview}</pre></div>)}
    </details>)}
    <p>{data.pairs.length} 对唯一归一化对应 · {data.pairs.map(pair=>`${pair.left} ↔ ${pair.right}`).join('、')}</p>
    <small>按地址均匀抽样。大文件每侧最多 36 个函数，小文件最多 12 个。公共运行库也可能命中。JSON 含伪代码节选。</small>
  </>;
}

type Bytecode={
  bytecode:{engine:string;matched:number;limit:string;expression:Expression;
    classes:{name:string;sha256:string;derived:string}[];
    pairs:{left:[string,number];right:[string,number];kind:string}[]};
  preview:Record<'left'|'right',[number,string][]>[];
};

function ClassReport({result}:{result:Bytecode}) {
  const {bytecode,preview}=result;
  const pairs=[...bytecode.expression.pairs,...bytecode.pairs];
  return <>
    <h3>{bytecode.engine} · Java 反编译比较</h3>
    <p>函数候选 {bytecode.matched} 对 · 具体表达 {bytecode.expression.total} 段</p>
    {bytecode.classes.map((entry,index)=><div key={index}>{entry.name}<br/><small>原件 SHA-256　{entry.sha256}<br/>反编译文本 SHA-256　{entry.derived}</small></div>)}
    <small>{bytecode.limit} 下载的专项 JSON 含反编译片段。</small>
    {pairs.map((pair,index)=><details className="ev-more" key={index}>
      <summary>{pair.kind} · {pair.left.join(':')} ↔ {pair.right.join(':')}</summary>
      <div className={styles.windows}>{(['left','right'] as const).map(side=><pre key={side}>{preview[index][side].map(([line,text])=><span key={line}>{line}　{text}</span>)}</pre>)}</div>
    </details>)}
  </>;
}

type Binary={metadata?:{error:string}|{source:string|null;common:number[];sides:{version:string|null;imports:number;exports:number;debug:string[];source_names:string[];source_symbols:string[]}[]};profiles:{name:string;format:string;architecture:number;size:number;sha256:string;blocks:number}[];identical:boolean;compatible:boolean;anchor_similarity:number|null;shared_anchors:number;identical_regions:number;shared:number;similarity:number|null;limit:string};
type History={scanned:number;truncated:boolean;invalid:number;rebuilt:number;matches:{case_id:number;artifact_id:number;name:string;exact:boolean;score:number}[]};
type Calibration={threshold:number;train:number;test:number;projects:number;validation:{precision:number|null;recall:number;false_positive_rate:number;precision_interval:number[]|null;recall_interval:number[];tp:number;fp:number;fn:number;tn:number};limit:string};
const percent=(value:number|null)=>value===null?'不适用':`${(100*value).toFixed(2)}%`;
type Isolated={mode:string;hashes:string[];expression?:Expression;native?:NativeReport;binary?:Binary;sha256:string};
const modes=['二进制比较','跨案件检索','阈值校准','外部材料隔离比较'];
const routes=['binary','history','calibration','isolated'];
function save(text:string,name:string){downloadBlob(new Blob([text],{type:name.endsWith('.csv')?'text/csv':'application/json'}),name);}

export function SoftwareTools({cases}:{cases:CaseOverview[]}){
  const [tab,setTab]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [result,setResult]=useState<(Binary & {native?:NativeReport})|Bytecode|History|Calibration|Isolated>();
  function reset(){setResult(undefined);setError('');}
  async function run(form:HTMLFormElement){
    reset();setBusy(true);
    const body=new FormData(form);const source=body.get('source');
    if(source instanceof File&&!source.name)body.delete('source');
    try {setResult(await api<Binary|Bytecode|History|Calibration>('/software-comparisons/tools/'+routes[tab],{method:'POST',body}));}
    catch(e){setError(apiErrorMessage(e,'请核对输入后重试。'));}finally{setBusy(false);}
  }
  return <section className={`ev-stage ${styles.tools}`} aria-label="专项分析">
    <div className={styles.row}><h2>专项分析</h2><Seg small label="专项分析类型" value={String(tab)} onChange={value=>{if(Number(value)!==tab){reset();setTab(Number(value));}}} options={modes.map((label,i)=>({value:String(i),label,disabled:busy}))}/></div>
    <form key={tab} onChange={reset} onSubmit={e=>{e.preventDefault();void run(e.currentTarget);}}>
      <fieldset disabled={busy} className={styles.stack}>
        {tab===3?<><small>每次使用独立的离线容器。容器不可用时停止分析。仅返回专项结果，不写入案件。</small>
          <label className="field"><span>材料类型</span><select name="mode"><option value="source">源码或 ZIP · 每份 ≤ 8 MiB</option><option value="class">Java class · 每份 ≤ 512 KiB</option><option value="native">PE / ELF · 每份 ≤ 8 MiB</option></select></label>
          <div className={styles.files}>{['left','right'].map((name,i)=><label key={name} className="field"><span>外部材料 {i?'B':'A'}</span><input type="file" name={name} required/></label>)}</div></>:
        tab===0?<><small>两份 Java .class 自动反编译并比较，每份上限 512 KiB。PE 和小端 ELF 静态比较每份上限 8 MiB。</small>
          <div className={styles.files}>{['left','right'].map((name,i)=><label key={name} className="field"><span>发布文件 {i?'B':'A'}</span><input type="file" name={name} required/></label>)}</div>
          <label className={styles.check}><input type="checkbox" name="metadata" value="true"/> PE / ELF 读取版本、符号与资源摘要</label>
          <label className={styles.check}><input type="checkbox" name="decompile" value="true"/> PE / ELF 静态反编译与分区抽样（每份 ≤ 8 MiB）</label>
          <label className="field"><span>PE / ELF 关联源码或已有反编译文本（可选，按源码扩展名提交）</span><input type="file" name="source"/></label></>:
        tab===1?<><label className="field"><span>待检索源码或 ZIP</span><input type="file" name="left" required/></label>
        <div className={styles.cases}>{cases.map(({case:c})=><label className={styles.check} key={c.id}><input type="checkbox" name="case_ids" value={c.id}/> #{c.id} · {c.title}</label>)}{!cases.length&&<small>暂无可选案件</small>}</div>
        <small>只检索勾选的 1–50 个案件，最多读取最近 10,000 份待复核或已采纳的比较报告。按原件哈希及抽样指纹排序，未扣除公共上游。</small></>:
        <><label className="field"><span>标注样本 CSV</span><input name="samples" type="file" required accept=".csv"/></label>
        <small>每行填写项目、样本对唯一编号、分组（train 或 test）、同一指标的 0–1 分数和真实标签（1 同源，0 非同源）。每组至少 10 个正例和 10 个负例，项目不得跨组。</small>
        <button type="button" className="button-secondary" onClick={()=>save('project,pair,split,score,label\n','标注样本.csv')}>下载 CSV 表头</button></>}
        <button className="button-primary" disabled={busy}>{busy?'正在分析':`开始${modes[tab]}`}</button>
      </fieldset>
    </form>
    {error&&<p role="alert" className="ban bad">{error}</p>}
    {result&&<div className={`${styles.note} ${styles.stack}`} role="status">
      {'mode' in result?<><h3>隔离比较完成</h3>
        {result.expression&&<ExpressionReview data={result.expression}/>}
        {result.binary&&<p>可执行区域块相似度 {percent(result.binary.similarity)}</p>}
        {result.native&&<NativeResults data={result.native}/>}
        <small>报告 SHA-256　{result.sha256}</small></>:
      'bytecode' in result?<ClassReport result={result}/>:'profiles' in result?<><h3>{result.identical?'原件 SHA-256 一致':result.compatible?'原件不同':'平台或架构不同'}</h3>
        <div className={styles.dimensions}><div><h4>块相似度</h4><strong>{percent(result.similarity)}</strong></div><div><h4>共同块</h4><strong>{result.shared}</strong></div><div><h4>字节一致的区域</h4><strong>{result.identical_regions}</strong></div></div>
        {result.native&&<NativeResults data={result.native}/>}
        <p>按内容采样的窗口相似度 {percent(result.anchor_similarity)} · 共同窗口 {result.shared_anchors} 个</p>
        {result.profiles.map((p,i)=><div key={i}>{p.name} · {p.format} · 架构号 {p.architecture} · {p.blocks} 种块<br/><small>SHA-256　{p.sha256}</small></div>)}<small>{result.limit}</small>
        {result.metadata&&('error' in result.metadata?<p>{result.metadata.error}</p>:<>
          <p>共同导入项、导出符号、字符串样本、资源段　{result.metadata.common.join(' / ')}</p>
          {result.metadata.sides.map((s,i)=><div key={i}>{i?'B':'A'} · 版本或构建标识 {s.version||'未读取'} · 导入 {s.imports} · 导出 {s.exports}<p>调试文件 {s.debug.join('、')||'未读取'}　来源同名项 {[...s.source_names,...s.source_symbols].join('、')||'无'}</p></div>)}
          {result.metadata.source&&<small>来源 SHA-256　{result.metadata.source}</small>}<small>仅静态抽样，符号可被移除，同名项不能证明构建关系。</small></>)} </>:
       'matches' in result?<><h3>候选作品 · {result.matches.length} 项</h3><small>范围 {result.scanned} 份，更新索引 {result.rebuilt} 份，异常 {result.invalid} 份。{result.truncated?'已达检索上限。':''}最多显示前 30 项，需用原件复比。</small>
        {result.matches.map((hit,i)=><div key={i}>案件 #{hit.case_id} · 证据 #{hit.artifact_id} · {hit.name}　{hit.exact?'原件哈希一致':percent(hit.score)}</div>)}</>:
       <><h3>训练组候选阈值 ≥ {result.threshold} · 验证组表现</h3><p>{result.projects} 个项目 · 训练 {result.train} 对 · 验证 {result.test} 对</p>
        <p>精确率 {percent(result.validation.precision)}　{result.validation.precision_interval?.map(percent).join(' – ')}</p>
        <p>召回率 {percent(result.validation.recall)}　{result.validation.recall_interval.map(percent).join(' – ')}</p>
        <p>误报率 {percent(result.validation.false_positive_rate)} · 误报 {result.validation.fp} 对 · 漏报 {result.validation.fn} 对</p><small>{result.limit} 本次结果不会自动改写检测规则。</small></>}
      <button type="button" className="btn sm" onClick={()=>save(JSON.stringify(result,null,2),`${modes[tab]}.json`)}>下载专项报告 JSON</button>
    </div>}
    <small>专项分析只读，不自动归档。离开前请下载结果。</small>
  </section>;
}
