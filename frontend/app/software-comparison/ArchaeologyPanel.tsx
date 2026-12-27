import {downloadBlob} from '@/lib/local-vision';
import styles from './desk.module.css';
import css from './archaeology.module.css';

type Sample={name:string;path:string;line:number;sha256:string;tests:[string,number][]};
type Portrait={files:number;indexed:number;found:number;skipped:number;omitted:number;bytes:number;languages:Record<string,number>;tests:number;focus:Sample|null;largest:{path:string;functions:number;bytes:number}[]};
const states={head:'当前快照',same:'结构一致',renamed:'异名同结构',modified:'同名结构变化',unknown:'无法核实',absent:'当前文件未定位',ambiguous:'多个候选',untracked:'仅提交记录'};
const labels={root:'已到达首父链起点',limited:'仅展示最近五个首父链提交',partial:'仅取得部分历史',unavailable:'历史暂不可用',local:'本地快照未附 Git 历史'};
type Trace={status:keyof typeof labels;events:{commit:string;date:string;state:keyof typeof states;path?:string;line?:number;name?:string;previous?:string;changes:number}[];
  refs:{kind:'pull'|'issues';commit:string;number:number}[];hotspots:{path:string;count:number}[];gaps:string[]};
type Profile={name:string;sha256:string;github?:{url:string;commit:string}};
export type Archaeology={error:string}|{local:{sides:Portrait[];shared:number;excluded:number;partial:boolean};history:Trace[];git:{summary:string;common?:string}};

function describe(s:Portrait){
  const langs=Object.entries(s.languages).sort((a,b)=>b[1]-a[1]).map(([name,n])=>`${name} ${n} 份`).join('、');
  return `本次纳入 ${s.files} 份源码文件（${langs}），共 ${s.bytes.toLocaleString()} 字节。发现 ${s.found} 个函数，已索引 ${s.indexed} 个。按路径识别出 ${s.tests} 个测试候选文件。`;
}
function exportSide(p:Profile,s:Portrait,t:Trace){
  const f=s.focus;
  const lines=['软件作品技术画像',p.name,`原件 SHA-256 ${p.sha256}`,p.github?`${p.github.url} · ${p.github.commit}`:'本地快照',describe(s),`跳过 ${s.skipped} 个文件，未索引 ${s.omitted} 个函数。`,
    '索引函数较多的文件',...s.largest.map(x=>`${x.path} · ${x.functions} 个函数 · ${x.bytes} 字节`),
    ...(f?[`追踪样本 ${f.name} · ${f.path}:${f.line}`,`样本文件 SHA-256 ${f.sha256}`,...f.tests.map(x=>`测试文本线索 ${x.join(':')}`)]:['无可追踪样本']),
    labels[t.status],...t.events.map(e=>`${e.date} ${e.commit} ${states[e.state]} ${e.path??''} ${e.line??''}`),
    ...t.refs.map(r=>`${r.commit} ${p.github?.url}/${r.kind}/${r.number}`),...t.hotspots.map(h=>`变更清单出现 ${h.count} 次 · ${h.path}`),...t.gaps,
    '提交时间不能单独证明首次创作或复制方向。测试文本、引用编号及文件变更频次仅供核查。'];
  downloadBlob(new Blob(['\uFEFF',lines.join('\n')],{type:'text/plain;charset=utf-8'}),`技术画像-${p.sha256.slice(0,10)}.txt`);
}

export function ArchaeologyPanel({data,profiles}:{data:Archaeology;profiles:Profile[]}){
  if('error' in data)return <p role="alert" className="ban bad">{data.error}</p>;
  return <section aria-label="软件考古与演进" className={styles.stack}>
    <div className={styles.row}><h3>软件考古与演进</h3><small>证据卡 S19 – S21</small></div>
    <div className={styles.note}><p>{data.git.summary}</p>
      <p>{data.local.shared?`找到 ${data.local.shared} 种双方各出现一次的共同结构，优先追踪其中较长的函数。`:'未找到可独立定位的共同结构。两侧分别选样，不能据此建立对应关系。'}{profiles.length===3?` 已排除 ${data.local.excluded} 种上游结构。`:' 未提供共同上游。'}</p>
      {data.local.partial&&<small>存在解析或索引缺口，当前结果仅覆盖已处理范围。</small>}
    </div>
    <div className={css.grid}>{data.local.sides.map((s,i)=>{
      const p=profiles[i],t=data.history[i],f=s.focus,url=p.github?.url;
      return <article className={css.side} key={i}>
        <div className={styles.row}><h4>作品 {i?'B':'A'}　{p.name}</h4><button type="button" className="btn sm" onClick={()=>exportSide(p,s,t)}>下载单侧画像</button></div>
        <p>{describe(s)}</p>
        <details className="ev-more"><summary>文件分布与解析范围</summary>{s.largest.map(x=><p key={x.path}>{x.path} · {x.functions} 个函数 · {x.bytes} 字节</p>)}<small>按索引函数数列前五项。跳过 {s.skipped} 个文件，未索引 {s.omitted} 个函数。</small></details>
        {f?<div className={css.focus}><small>追踪函数</small><strong>{f.name}</strong><span>{f.path}:{f.line}</span>
          {f.tests.map(x=><small key={x[0]}>测试文本命中 · {x.join(':')}</small>)}
          {!f.tests.length&&<small>测试候选文件中未找到同名调用文本。</small>}</div>:<small>暂无可独立追踪的函数。</small>}
        <h4>版本时间线<small>{labels[t.status]}</small></h4>
        {t.events.length>0&&<ol className={css.timeline}>{t.events.map(e=><li key={e.commit}>
          <div className={styles.row}><time dateTime={e.date}>{e.date.slice(0,10)} UTC</time><span className="chip">{states[e.state]}</span></div>
          <a className="lk" href={`${url}/commit/${e.commit}`} target="_blank" rel="noopener noreferrer">{e.commit.slice(0,12)}</a> · 变更清单 {e.changes} 项
          {e.path&&e.line&&<p><a className="lk" href={`${url}/blob/${e.commit}/${e.path.split('/').map(encodeURIComponent).join('/')}#L${e.line}`} target="_blank" rel="noopener noreferrer">{e.name} · {e.path}:{e.line}</a></p>}
          {e.previous&&<small>旧路径 {e.previous}</small>}
          {t.refs.filter(r=>r.commit===e.commit).map(r=><p key={r.number}><a className="lk" href={`${url}/${r.kind}/${r.number}`} target="_blank" rel="noopener noreferrer">提交提及 {r.kind==='pull'?'PR':'Issue'} #{r.number}</a></p>)}
        </li>)}</ol>}
        {t.hotspots.length>0&&<details className="ev-more"><summary>近期变更频次 · 前五项</summary>{t.hotspots.map(h=><p key={h.path}>{h.count} 次 · {h.path}</p>)}</details>}
        {t.gaps.map(g=><small key={g}>{g}</small>)}
      </article>;
    })}</div>
    <small>按第一父提交回溯，最多五个版本。时间由提交记录提供，无法单独确认首次创作或复制方向。测试文本命中与提交提及均需回到原文核实。</small>
  </section>;
}
