import {useState} from 'react';
import {ArrowRight, GitBranch, Repeat2} from 'lucide-react';
import styles from './desk.module.css';
import graph from './architecture.module.css';

type Position=[string,number];
type Anchor={a:number;b:number;count:number;names:string[];left:Position;right:Position;preview?:number};
type Edge={src:number;dst:number;sites:number;kinds:string[];at:Position;target:string;cross:boolean;preview?:number;state:'common'|'only'|'unknown'|'unaligned'};
type Info={files:number;skipped:string[];omitted:number;reused:number};
type Side=Info & {nodes:{label:string;functions:number;files:string[];anchors:number}[];edges:Edge[];cycles:number[][];
  eligible:number;shared:number;coverage:number|null;cross_repo:number;resolved:number;unresolved:number;ambiguous:number;excluded:number;mode:string};
type Pair={left:Position;right:Position;kind:string;fingerprint:string};
export type Architecture={error:string;pairs:Pair[]}|{sides:[Side,Side];links:Anchor[];partial:boolean;uncertain:boolean;upstream:Info|null;
  common:number;union:number;similarity:number|null;cycle_groups:number;conflicts:number;limit:string;pairs:Pair[]};
const states={common:'两侧共有',only:'仅本侧可见',unknown:'对侧待核',unaligned:'端点未对齐'};
const percent=(x:number|null)=>x===null?'不可比':`${(x*100).toFixed(1)}%`;

type Choose=(side:number,node:number)=>void;
function MapView({side,index,current,onPick}:{side:Side;index:number;current:number;onPick:Choose}) {
  const [all,setAll]=useState(false);
  if(side.nodes.length<2)return null;
  const ids=side.nodes.map((_,i)=>i);
  const near=new Set([current,...side.edges.filter(e=>e.src===current||e.dst===current).flatMap(e=>[e.src,e.dst])]);
  const large=ids.length>10||side.edges.length>22;
  const shown=large&&!all&&current>=0?ids.filter(i=>near.has(i)):ids;
  const positions=new Map(shown.map((id,i)=>[id,30+i*50]));
  const prefix=`p4-${index}`;
  return <div>
    {large&&<button className={graph.toggle} type="button" onClick={()=>setAll(!all)}>{all?'聚焦相邻组件':'查看全部组件'}</button>}
    <div className={graph.map}>
      <svg viewBox={`0 0 400 ${shown.length*50+10}`} role="group" aria-label={`作品 ${index?'B':'A'} 有向依赖图`}>
        <defs>{['common','other'].map((key,i)=><marker key={key} id={`${prefix}-${key}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill={i?'#a26b24':'#387964'}/></marker>)}</defs>
        {side.edges.map(e=>{
          const start=positions.get(e.src),end=positions.get(e.dst);
          if(start===undefined||end===undefined)return null;
          const forward=start<end, x=forward?292:108;
          const offset=(forward?1:-1)*Math.min(122,30+Math.abs(start-end)*0.38);
          const common=e.state==='common';
          return <path key={`${e.src}-${e.dst}`} d={`M${x} ${start+5} C${x+offset} ${start+5} ${x+offset} ${end-5} ${x} ${end-5}`} stroke={common?'#387964':'#a26b24'} strokeDasharray={common?undefined:'5 4'} opacity={current===e.src||current===e.dst?1:0.5} fill="none" strokeWidth="2" markerEnd={`url(#${prefix}-${common?'common':'other'})`}><title>{side.nodes[e.src].label} → {side.nodes[e.dst].label} · {states[e.state]}</title></path>;
        })}
        {shown.map(id=>{
          const label=side.nodes[id].label;
          const active=current===id;
          return <g key={id} role="button" tabIndex={0} aria-label={`定位 ${label}`} aria-pressed={active} transform={`translate(200 ${positions.get(id)})`} onClick={()=>onPick(index,id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onPick(index,id);}}}>
            <title>{label}</title><rect x="-91" y="-17" width="182" height="34" rx="8" stroke="#86ab9a" fill={active?'#215948':'#fff'}/>
            <text textAnchor="middle" y="5" fontSize="14" fill={active?'#fff':'#214b3f'}>{label.length>18?'…'+label.slice(-17):label}</text>
          </g>;
        })}
      </svg>
    </div>
  </div>;
}

function Neighbors({side,index,current,onPick,preview}:{side:Side;index:number;current:number;onPick:Choose;preview?:(i:number)=>void}){
  const node=side.nodes[current];
  const edges=side.edges.filter(e=>e.src===current||e.dst===current);
  const cycle=side.cycles.find(g=>g.includes(current));
  return <article className={graph.side}>
    <header><b>作品 {index?'B':'A'}</b><small>{side.nodes.length} 个组件 · {side.edges.length} 条依赖</small></header>
    <select aria-label={`作品 ${index?'B':'A'} 组件`} value={current} onChange={e=>onPick(index,Number(e.target.value))}>
      <option value={-1} disabled>未建立对应，选择组件查看</option>
      {side.nodes.map((n,i)=><option key={i} value={i}>{n.label}</option>)}
    </select>
    <MapView side={side} index={index} current={current} onPick={onPick}/>
    {node?<>
      <div className={graph.center}><GitBranch size={18}/><strong>{node.label}</strong><small>{node.files.length} 文件 · {node.functions} 函数 · {node.anchors} 独有锚点</small></div>
      {cycle&&<div className={graph.cycle}><Repeat2 size={16}/>循环组 · {cycle.map(i=>side.nodes[i].label).join('、')}</div>}
      <div className={graph.edges}>{edges.map(e=>{
        const other=e.src===current?e.dst:e.src;
        return <div key={`${e.src}/${e.dst}`} className={graph.edge}>
          <button type="button" onClick={()=>onPick(index,other)} title="切换焦点组件">
            <small>{e.src===current?'依赖':'被依赖'}</small><ArrowRight size={16} style={{transform:e.src===current?'':'rotate(180deg)'}}/>
            <b>{side.nodes[other].label}</b><span data-state={e.state}>{states[e.state]}</span>
          </button>
          <small>{e.cross?'跨仓 · ':''}{e.kinds.map(k=>k==='call'?'调用':'导入').join(' / ')} · {e.sites} 处 · {e.at.join(':')}</small>
          {preview&&e.preview!==undefined&&<button type="button" className={graph.source} onClick={()=>preview(e.preview!)}>对照引用行</button>}
        </div>})}</div>
      {!edges.length&&<small>没有定位到跨组件依赖。</small>}
      <details><summary>组件文件清单</summary>{node.files.map(f=><p key={f}>{f}</p>)}</details>
    </>:<p>可在上方单独查看本侧组件。</p>}
  </article>;
}

export function ArchitecturePanel({data,preview}:{data:Architecture;preview?:(i:number)=>void}) {
  const [focus,setFocus]=useState<[number,number]|null>(null);
  if('error' in data)return <p role="alert" className="matter-alert">{data.error}</p>;
  const [a,b]=data.sides;
  const first=data.links[0];
  const selected=focus??[first?.a??(a.nodes.length?0:-1),first?.b??-1];
  const active=data.links.find(x=>x.a===selected[0]&&x.b===selected[1]);
  const pick:Choose=(side,id)=>{
    const pair=data.links.find(x=>(side?x.b:x.a)===id);
    setFocus(pair?[pair.a,pair.b]:side?[-1,id]:[id,-1]);
  };
  return <section className={styles.stack} aria-label="组件架构对照">
    <div className={styles.row}><h3>组件架构对照</h3><small>有向依赖图 · S17 / S18</small></div>
    <div className={styles.dimensions}>
      <div><h3>组件对应</h3><strong>{data.links.length} 对</strong><p>A {a.nodes.length} 个 · B {b.nodes.length} 个 · 暂缓 {data.conflicts} 对</p></div>
      <div><h3>已对齐依赖交并比</h3><strong>{percent(data.similarity)}</strong><p>共有 {data.common} 条 · 并集 {data.union} 条</p></div>
      <div><h3>循环组成员对应</h3><strong>{data.cycle_groups} 组</strong><p>A {a.cycles.length} 组 · B {b.cycles.length} 组</p></div>
    </div>
    {data.uncertain&&<div className={styles.note}>存在未解析引用、重名或分析缺失，已暂停计算比例。下方保留可定位的依赖。</div>}
    <small>选择任一侧组件或相邻节点，另一侧同步定位。箭头指向依赖方。实线表示两侧共有，虚线表示单侧或待核。</small>
    <div className={graph.grid}>{data.sides.map((side,i)=><Neighbors key={i} side={side} index={i} current={selected[i]} onPick={pick} preview={preview}/>)}</div>
    {active&&<div className={graph.anchor}><div><strong>{active.count} 个共同结构锚点</strong>　{active.names.join(' ↔ ')}<br/><small>{active.left.join(':')} ↔ {active.right.join(':')}</small></div>
      {preview&&active.preview!==undefined&&<button type="button" className="button-secondary" onClick={()=>preview(active.preview!)}>查看锚点源码</button>}</div>}
    <details className={styles.fold}><summary>全部组件对应与循环组 · {data.links.length} 对</summary>
      {data.links.map(x=><button className={styles.pair} key={x.a} onClick={()=>pick(0,x.a)} type="button"><span>{a.nodes[x.a].label}</span><span>{b.nodes[x.b].label}</span><strong>{x.count} 个锚点</strong></button>)}
      {data.sides.map((s,i)=>s.cycles.map((g,j)=><p key={`${i}-${j}`}>{i?'B':'A'} · 循环组 {j+1}　{g.map(n=>s.nodes[n].label).join('、')}</p>))}
    </details>
    <details className={styles.fold}><summary>依赖覆盖、解析范围与限制</summary>
      {data.sides.map((s,i)=><p key={i}>{i?'B':'A'} · 按{s.mode==='file'?'文件':'目录'}聚合 · 已对齐边保留率 {percent(s.coverage)}（{s.shared}/{s.eligible}） · 跨仓 {s.cross_repo} 条 · 引用已解析 {s.resolved} 处，未解析 {s.unresolved} 处，歧义 {s.ambiguous} 处 · 上游排除 {s.excluded} 个函数 · 未处理 {s.omitted} 项 · 跳过 {s.skipped.length}/{s.files} 个文件 {s.skipped.join('、')}</p>)}
      {data.upstream&&<p>共同上游跳过 {data.upstream.skipped.length} 个文件，未处理 {data.upstream.omitted} 项。仅从对齐锚点中扣除上游函数。</p>}
      <p>{data.limit}</p><p>两侧缺少可比较的有向边时不计算交并比。最多提供 32 组双栏定位，归档仅保留路径和行号。</p>
    </details>
  </section>;
}
