"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { FileCode2, GitCompare, Layers, UploadCloud } from "lucide-react";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import { EvidenceCards, type Explanation } from "@/components/EvidenceCards";
import { ArchaeologyPanel, type Archaeology } from './ArchaeologyPanel';
import { ArchitecturePanel, type Architecture } from './ArchitecturePanel';
import { RefactoringPanel, type Refactoring } from './RefactoringPanel';
import { SemanticPanel, VerificationKit, type Semantic } from "./SemanticPanel";
import { BenchmarkPanel } from './BenchmarkPanel';
import { SoftwareTools } from './SoftwareTools';
import { AdvancedPanel, type Advanced } from "./AdvancedPanel";
import {Logic,ExpressionReview,type Professional,type Expression} from './Logic';
import { Archive, ArrowRight, Braces, ClipboardCheck, FileDown, FileSearch, GitFork, Info, LayoutDashboard, ScanLine } from 'lucide-react';
import sheet from './report.module.css';
import styles from "./desk.module.css";

type Profile = { repositories?:{url:string;commit:string;sha256:string}[]; name: string; sha256: string; files: number; lines: number; functions: number; fingerprints: number; capped: number; skipped?: string[];
  github?: {url:string;ref:string;commit:string}; languages?: Record<string,number>; notices?: [string,number,string][];
  inventory?: {packages:string[];licenses:string[];unread:string[];omitted:number;truncated:boolean;resources?:Record<string,string>;skipped_resources?:number} };
type EdgeGroup = {group:string;count:number;edges:[string,string][]};
type Insights = {coverage:(number|null)[];common_packages:string[];package_count:number;upstream_packages:number;
  assets?:{left:string;right:string;sha256:string}[];asset_count?:number;excluded_assets?:number;
  files:{left:string;right:string;shared:number;exact:boolean;coverage_a:number;coverage_b:number}[];
  calls:EdgeGroup[];modules:EdgeGroup[]};
type Search = {scanned:number;invalid:number;matches:{name:string;artifact_id:number;exact:boolean;score:number}[]};
type Dimension = { label: string; similarity: number | null; remaining: number; excluded: number; left: number; right: number; samples: string[] };
const percent = (value: number | null) => value === null ? "不适用" : `${(value * 100).toFixed(2)}%`;
type Report = {
  professional?: Professional & {expression?: Expression};
  advanced?: Advanced;
  semantic?: Semantic;
  refactoring?: Refactoring;
  architecture?: Architecture;
  archaeology?: Archaeology;
  lineage?: {conclusion:string;limit:string;rows:Omit<Dimension,"samples">[];pairs:Report["pairs"];conflicts:number;partial:boolean};
  insights?: Insights;
  structure?: Dimension[];
  profiles: Profile[];
  metrics: { shared: number; excluded: number; remaining: number; similarity: number | null; identical_files: number; shared_functions: number };
  pairs: { fingerprint: string; kind?:string; left: [string, number]; right: [string, number]; ends?:[number,number] }[];
  ir_pairs?: Report['pairs'];
  left_only: string[]; right_only: string[];
  reading: string; advice: string; limits: string; sha256: string;
};
type Result = { combined?:Record<string,string>; report: Report; artifact_id: number | null; explanation: Explanation; status?: string; note?: string; decision?: string; review_id?: number; preview?: Partial<Record<"left"|"right", [number,string][]>>[] };
const roles = ["作品 A", "作品 B", "共同上游"];
const fields = ["left", "right", "baseline"];
const endpoint = "/software-comparisons";

function inventoryLines(profile:Profile,index:number) {
  const data = profile.inventory;
  if (!data) return [];
  return [`${roles[index]} · ${Object.entries(profile.languages || {}).map(([name,count])=>`${name} × ${count}`).join(" / ")} · 排除或未支持 ${data.omitted} 个文件`,
    `静态资源 ${Object.keys(data.resources || {}).length} 个，跳过 ${data.skipped_resources || 0} 个`,
    `识别到 ${data.packages.length} 个依赖名称${data.truncated ? "（已截断）" : ""}  ${data.packages.join("、")}`,
    ...data.licenses.map(path=>`许可或声明文件 · ${path}`), ...(profile.notices || []).map(([path,line,license])=>`SPDX · ${license} · ${path}:${line}`),
    ...data.unread.map(path=>`无法解析清单 · ${path}`)];
}

function Relations({groups}:{groups:EdgeGroup[]}) {
  return <div className={styles.relations}>{groups.map(group=><div key={group.group}>
    <strong>{group.group} · {group.count}</strong>
    {group.edges.map(([from,to],index)=><div className={styles.edge} key={index}><span>{from}</span>→<span>{to}</span></div>)}
  </div>)}</div>;
}

function Details({data,profiles}:{data:Insights; profiles:Profile[]}) {
  return <div className={styles.stack}>
    <div className={styles.windows}>{data.coverage.map((value,index)=><div key={index}>
      <strong>{roles[index]} 指纹覆盖率 · {percent(value)}</strong>
      {value !== null && <meter value={value} min={0} max={1} aria-label={roles[index]+"覆盖率"}/>}
      <small>以本侧扣除上游后的不同指纹数为分母</small>
    </div>)}</div>
    <details className={styles.fold}><summary>文件级匹配 · 展示 {data.files.length} 对</summary>
      {data.files.map((row,index)=><div className={styles.pair} key={index}><span>A · {row.left} · {percent(row.coverage_a)}</span><span>B · {row.right} · {percent(row.coverage_b)}</span><strong>{row.exact ? "字节相同 · " : ""}{row.shared} 个指纹</strong></div>)}
    </details>
    <details className={styles.fold}><summary>调用与模块关系图</summary>
      <small>按调用方向展示，每组最多 12 条。上游组仅列三方共有的关系，未解析部分不参与展示。</small>
      <h3>函数调用</h3><Relations groups={data.calls}/><h3>跨文件依赖</h3><Relations groups={data.modules}/>
    </details>
    {data.assets && <details className={styles.fold}><summary>静态资源 · 剩余相同内容 {data.asset_count} 项</summary>
      <small>按 SHA-256 去重，上游可解释 {data.excluded_assets} 项。展示前 20 对，不计入代码相似度。</small>
      {profiles.map((profile,index)=><p key={index}>{roles[index]} · 已检查 {Object.keys(profile.inventory?.resources || {}).length} 个资源，跳过 {profile.inventory?.skipped_resources || 0} 个</p>)}
      {data.assets.map(asset=><div className={styles.note} key={asset.sha256}><p>{asset.left} ↔ {asset.right}</p><code>{asset.sha256}</code></div>)}
    </details>}
    <details className={styles.fold}><summary>依赖与许可线索 · 剩余共同依赖 {data.package_count} 项</summary>
      <p>上游可解释 {data.upstream_packages} 项。{data.common_packages.length ? `剩余示例 · ${data.common_packages.join("、")}` : "未识别到其他共同依赖。"}</p>
      <small>只核对依赖名称和声明位置，请另查具体版本、授权文本和分发条件。</small>
      {profiles.map((profile,index)=><div className={styles.note} key={index}>{inventoryLines(profile,index).map((line,pos)=><p key={pos}>{line}</p>)}</div>)}
    </details>
  </div>;
}

function Review({result, caseId, refresh,tab}: {tab:number;result:Result; caseId:string; refresh:()=>void}) {
  const [version, setVersion] = useState(result.explanation);
  const [note, setNote] = useState(result.note || "");
  const [fragmentIndex,setFragmentIndex]=useState(0);
  const [basis,setBasis]=useState('功能目标或算法思想');
  const [reason,setReason]=useState('');
  const fragments=result.report.professional?.expression?.pairs??[];
  const fragment=fragments[fragmentIndex];
  function appendFinding(){
    const location=`${fragment.left.join(':')}–${fragment.ends[0]} ↔ ${fragment.right.join(':')}–${fragment.ends[1]}`;
    const next=[note,`[${basis}] ${location} · ${reason.trim()}`].filter(Boolean).join('\n');
    if(next.length>4000){setMessage('复核意见超过 4000 字，请精简后添加。');return;}
    setNote(next);
    setReason('');
    setConfirmed(undefined);
    setDecision(undefined);
    setMessage('已写入复核意见，提交复核后保存。');
  }
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [decision, setDecision] = useState(result.decision);
  const [confirmed, setConfirmed] = useState(result.status === "confirmed" ? result.review_id : undefined);
  const id = result.artifact_id;
  async function act(action: "ai"|"confirmed"|"rejected"|"document"|"delivery") {
    setBusy(true); setMessage("");
    const post = <T,>(path:string, body:object) => api<T>(path, {method:"POST",body:JSON.stringify(body)});
    try {
      if (action === "ai") {
        const answer = await post<{explanation:Explanation; mode:string}>(`/v1/evidence-artifacts/${id}/advice`, {strategy:"ai",expected_result_sha256:result.report.sha256});
        setVersion(answer.explanation);
        if (answer.explanation.sha256 !== version.sha256) { setConfirmed(undefined); setDecision(undefined); }
        setMessage(answer.mode === "llm_selected" ? "AI 已选择复核顺序，请核对建议。" : "AI 暂不可用，已采用规则建议。");
      } else if(action==='delivery') {
        const file=await post<{archive:string;sha256:string}>(`${endpoint}/cases/${caseId}/${id}/delivery`,{review_id:confirmed,explanation_sha256:version.sha256});
        saveZip(file.archive,`LexFlow-${caseId}-${id}-${confirmed}.zip`);
        setMessage(`交付包 SHA-256　${file.sha256}`);
      } else if (action === "document") {
        const doc = await post<{document_id:number;filename:string;text:string}>(`${endpoint}/cases/${caseId}/${id}/document`,{review_id:confirmed,explanation_sha256:version.sha256});
        downloadBlob(new Blob([doc.text],{type:"text/plain;charset=utf-8"}),doc.filename);
        setMessage(`已生成案件证据说明 #${doc.document_id}，可作为文书附件。`);
      } else {
        const review = await post<{id:number}>(`/evidence-artifacts/${id}/reviews`, {reviewer:"本机复核人",decision:action,note,explanation_tip:version.tip,explanation_sha256:version.sha256});
        setDecision(action); setConfirmed(action === "confirmed" ? review.id : undefined); refresh();
        setMessage(action === "confirmed" ? "已采纳当前版本，可生成文书附件。" : "已驳回，后续生成附件需重新采纳。");
      }
    } catch (error) { setMessage(apiErrorMessage(error,"操作未完成，请刷新归档记录。")); }
    finally { setBusy(false); }
  }
  if(tab!==3&&tab!==4)return null;
  return <div className={styles.stack}>
    {tab===4&&<div className={styles.note}><h3>案件交付包</h3><p>Word、PDF、Excel、技术数据、复核记录、离线复验包与摘要清单。已分析架构时附依赖图。</p>
      <button className="button-primary" disabled={!confirmed||busy} onClick={()=>act('delivery')}>下载案件交付包</button>
      {!confirmed&&<p>需关联案件并在「证据复核」中采纳当前解释。</p>}</div>}
    {tab===3&&<><EvidenceCards report={version}/>
    {id && <>
      <div className={styles.row}><h3>人工复核 · {confirmed ? "已采纳" : decision === "rejected" ? "已驳回" : "待复核"}</h3>
        <button className="button-secondary" disabled={busy} onClick={()=>act("ai")}>AI 建议复核顺序</button></div>
      <small>AI 仅接收匿名标记。采纳前请对照原件，核实来源、授权和排除范围。</small>
      {fragment&&<details className={styles.fold}>
        <summary>按片段记录思想与表达复核意见</summary>
        <fieldset className={styles.stack} disabled={busy}>
          <label className={styles.selector}>对应片段<select value={fragmentIndex} onChange={event=>setFragmentIndex(Number(event.target.value))}>
            {fragments.map((entry,index)=><option key={index} value={index}>{entry.left.join(':')}–{entry.ends[0]} ↔ {entry.right.join(':')}–{entry.ends[1]}</option>)}
          </select></label>
          <label className={styles.selector}>判断依据<select value={basis} onChange={event=>setBasis(event.target.value)}>
            {['功能目标或算法思想','接口或标准约束','共同来源或通用写法','存在可替代的具体表达','材料不足，待补证'].map(value=><option key={value}>{value}</option>)}
          </select></label>
          <textarea className={styles.noteInput} aria-label="片段理由" placeholder="记录约束来源、可替代写法或需要补充的材料" value={reason} maxLength={1000} onChange={event=>setReason(event.target.value)}/>
          <button type="button" className="button-secondary" disabled={!reason.trim()} onClick={appendFinding}>添加到复核意见</button>
          {reason.trim()&&<small>请添加到复核意见或清空片段理由后再提交。</small>}
        </fieldset>
      </details>}
      <textarea className={styles.noteInput} value={note} aria-label="复核意见" maxLength={4000} placeholder="填写复核意见或需补充的材料" disabled={busy} onChange={event=>{setNote(event.target.value);setConfirmed(undefined);setDecision(undefined);setMessage("");}}/>
      <div className={styles.actions}>
        <button className="button-primary" disabled={busy || !!confirmed || !!reason.trim()} onClick={()=>act("confirmed")}>采纳当前解释</button>
        <button className="button-secondary" disabled={busy || decision === "rejected" || !!reason.trim()} onClick={()=>act("rejected")}>驳回解释</button>
        <button className="button-secondary" disabled={busy || !confirmed} onClick={()=>act("document")}>生成案件证据说明</button>
        {confirmed && <Link className="button-secondary" href={`/counsel?case=${caseId}&evidence=${id}`}>律师建议与初稿</Link>}
      </div>
    </>}</>}
    {(tab===3||tab===4)&&<p role="status" style={{overflowWrap:'anywhere'}}>{busy ? "处理中…" : message}</p>}
  </div>;
}

function saveZip(value:string,name:string){
  downloadBlob(new Blob([Uint8Array.from(atob(value),c=>c.charCodeAt(0))],{type:'application/zip'}),name);
}

function Findings({ result, caseId, refresh }: { result: Result; caseId:string; refresh:()=>void }) {
  const { report, artifact_id } = result;
  const [tab,setTab]=useState(0);
  const logic=report.professional;
  function jump(index:number){
    setActive(index);setTab(1);
    requestAnimationFrame(()=>document.getElementById('software-locations')?.scrollIntoView({block:'center'}));
  }
  const [active, setActive] = useState(0);
  const { profiles, metrics } = report;
  const pairs:Report['pairs'] = [...report.pairs,...(report.ir_pairs || []),...(report.lineage?.pairs || []),...(report.professional?.pairs || []),...(report.architecture?.pairs || []),...(report.refactoring?.pairs || []),...(report.semantic?.pairs || [])];
  const rangeOffset=pairs.length;
  pairs.push(...(logic?.expression?.pairs??[]));
  const stats = [
    ["词元相似度", metrics.similarity === null ? "不适用" : `${(metrics.similarity * 100).toFixed(2)}%`],
    ["共同指纹", metrics.shared], ["上游可解释", profiles.length === 3 ? metrics.excluded : "未提供"],
    ["剩余共同指纹", metrics.remaining], ["相同文件内容", metrics.identical_files], ["同名函数", metrics.shared_functions],
  ];
  const sources = profiles.map((item, index) => `${roles[index]} · ${item.name}  /  ${item.files} 个文件 · ${item.lines} 行 · ${item.functions} 个函数名 · ${item.fingerprints} 个指纹 · ${item.capped} 个文件达到指纹上限`);
  const differences = [report.left_only, report.right_only].map((names, index) => `仅见于${roles[index]} 的函数名（最多 20 个）  ${names.join("、") || "未发现"}`);
  const text = ["软件作品技术比较", ...sources, "", report.reading, ...stats.map(row => row.join("  ")), "", report.advice,
    ...profiles.flatMap(item=>item.github ? [`${item.name} · ${item.github.url}/commit/${item.github.commit} · ${item.github.ref}`] : []),
    "对应位置", ...pairs.map(pair => `${pair.kind || '词元'} · ${pair.left.join(":")} ↔ ${pair.right.join(":")}  ${pair.fingerprint}`),
    ...(logic?.expression?.pairs??[]).map(pair=>`表达复核 ${pair.left.join(':')}–${pair.ends[0]} ↔ ${pair.right.join(':')}–${pair.ends[1]}`),
    ...(report.lineage ? [report.lineage.conclusion,...report.lineage.rows.map(row=>`${row.label} ${percent(row.similarity)} · 剩余 ${row.remaining} · 上游扣除 ${row.excluded}`),report.lineage.limit] : []),
    ...result.explanation.cards.filter(c=>/^S(?:1[4-9]|2[0-4])$/.test(c.id)).map(c=>`${c.observation} ${c.support} ${c.limit}`),
    ...(report.advanced ? ["增强分析",...result.explanation.cards.filter(c=>/^S1[0-3]$/.test(c.id)).map(c=>`${c.observation} ${c.support} ${c.limit}`)] : []),
    ...differences, ...profiles.flatMap(inventoryLines), ...(report.insights ? [
      `A / B 指纹覆盖率 ${report.insights.coverage.map(percent).join(" / ")}`,
      `剩余共同依赖 ${report.insights.package_count} 项，上游解释 ${report.insights.upstream_packages} 项`,
      ...(report.insights.assets ? [`静态资源相同 ${report.insights.asset_count} 项，上游解释 ${report.insights.excluded_assets} 项`, ...report.insights.assets.map(asset=>`${asset.left} ↔ ${asset.right}  SHA-256 ${asset.sha256}`)] : []),
      ...report.insights.files.map(row=>`${row.left} ${percent(row.coverage_a)} ↔ ${row.right} ${percent(row.coverage_b)} · ${row.shared} 个指纹`),
      ...[report.insights.calls,report.insights.modules].flatMap((groups,index)=>groups.map(group=>`${index ? "模块" : "调用"} ${group.group} ${group.count} 项 · ${group.edges.map(edge=>edge.join(" → ")).join("、")}`))] : []),
    ...(report.structure || []).flatMap(row=>[`${row.label} ${percent(row.similarity)} · A ${row.left} · B ${row.right} · 上游扣除 ${row.excluded} · 剩余 ${row.remaining}`, ...row.samples]),
    ...profiles.flatMap((profile,index)=>(profile.skipped || []).map(path=>`${roles[index]} 未完成语法解析 ${path}`)),
    "", report.limits, ...profiles.map((item, index) => `${roles[index]} SHA-256  ${item.sha256}`), `报告 SHA-256  ${report.sha256}`];
  const findings = logic && !('error' in logic) ? logic : undefined;
  const chapters = [
    ["综合结论",LayoutDashboard], ["代码与逻辑",Braces], ["架构与来源",GitFork],
    ["证据复核",ClipboardCheck], ["报告交付",FileDown],
  ] as const;
  return <section className={`matter-panel ${sheet.report}`} aria-label="技术比较报告">
    <header className={sheet.cover}>
      <svg viewBox="0 0 340 150" aria-hidden="true" className={sheet.art}>
        {Array.from({length:17},(_,i)=><path key={i} d={`M 0 ${135+i*3} C 120 ${130-i*7}, 170 ${-65+i*10}, 350 ${45+i*6}`} />)}
      </svg>
      <div className={sheet.kicker}>LEXFLOW　 /　 SOFTWARE REVIEW</div>
      <div className={sheet.title}><h2>技术比较报告</h2><span><Archive size={14}/>{artifact_id ? `已归档 #${artifact_id}` : '未归档'}</span></div>
      <div className={sheet.sources}>{profiles.map((p,i)=><span key={i}><b>{['A','B','上游'][i]}</b>{p.name}</span>)}</div>
    </header>
    <nav className={sheet.nav} aria-label="报告章节">{chapters.map(([name,Icon],i)=>
      <button key={name} aria-pressed={tab===i} onClick={()=>setTab(i)}><Icon size={17} aria-hidden/>{name}</button>)}</nav>
    <div className={`${styles.stack} ${sheet.body}`}>
    {tab===4&&<>      <div className={styles.actions}>
        <button className="button-secondary" onClick={() => downloadBlob(new Blob(["\uFEFF", text.join("\n")], {type:"text/plain;charset=utf-8"}), "技术比较报告.txt")}>下载报告</button>
        <button className="button-secondary" onClick={() => downloadBlob(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}), "技术比较数据.json")}>导出 JSON</button>
        <VerificationKit report={report}/>
      </div>
    <small style={{overflowWrap:'anywhere'}}>报告 SHA-256　{report.sha256}<br/>请通过独立渠道交付摘要和原件。复验包内含报告和脚本，不含原件或模型权重。</small>
</>}
    {tab===0&&<>
    {result.combined&&<p>多仓快照仅本次可下载，请在「架构与来源」中保存，供日后复验。</p>}
    <div className={sheet.overview}>
      <div className={sheet.dial}>
        <svg viewBox="0 0 120 120" aria-hidden="true">
          <circle cx="60" cy="60" r="53"/>
          {metrics.similarity!==null&&metrics.similarity>0&&<circle cx="60" cy="60" r="53" pathLength="100" strokeDasharray={`${metrics.similarity*100} 100`} transform="rotate(-90 60 60)"/>}
        </svg>
        <strong>{stats[0][1]}</strong><span>词元相似度</span>
      </div>
      <dl className={sheet.numbers}>
        {stats.slice(1).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        <div><dt>逻辑候选对</dt><dd>{findings?.matched??(logic?'未完成':'未启用')}</dd></div>
      </dl>
    </div>
    <div className={sheet.columns}>
      <article>
        <h3><ScanLine size={18}/>检测发现</h3>
        <p>{report.reading}</p>
        {findings&&<ul>{findings.reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>}
        {logic&&'error' in logic&&<p>{logic.error}</p>}
        <button onClick={()=>setTab(1)}>查看代码对应<ArrowRight size={15}/></button>
      </article>
      <article>
        <h3><FileSearch size={18}/>复核建议{findings&&<span>{findings.level}</span>}</h3>
        <p>{report.advice}</p>
        {findings&&<ul>{findings.cautions.map(note=><li key={note}>{note}</li>)}</ul>}
        <button onClick={()=>setTab(3)}>查看证据卡（{result.explanation.cards.length}）<ArrowRight size={15}/></button>
      </article>
    </div>
    <details className={sheet.methods}><summary><Info size={16}/>检测方法与适用限制</summary><p>{report.limits}</p></details></>}
    {tab===1&&<>
    {logic?.expression&&<ExpressionReview data={logic.expression} select={result.preview?index=>jump(rangeOffset+index):undefined}/>}
    {logic&&<Logic data={logic} select={result.preview?i=>jump(report.pairs.length+(report.ir_pairs?.length||0)+(report.lineage?.pairs.length||0)+i):undefined}/>}
    {report.lineage && <section className={styles.stack} aria-label="代码同源性复核">
      <h3>代码同源性复核</h3><div className={styles.note}>{report.lineage.conclusion}</div>
      <div className={styles.dimensions}>{report.lineage.rows.map(row=><div key={row.label}>
        <h3>{row.label}</h3><strong>{percent(row.similarity)}</strong>
        <p>A {row.left} · B {row.right} · 上游扣除 {row.excluded} · 剩余 {row.remaining}</p>
      </div>)}</div>
      <small>{report.lineage.limit} 函数和子树至少 12 个结构词元，抗编辑指纹按 12 词元、5 窗口抽取，定位至函数起始行。覆盖不全或任一侧无剩余样本时不计算比例。</small>
    </section>}
    </>}
    {tab===2&&<>
    {profiles.map((p,i)=><div className={styles.note} key={i}><strong>{roles[i]} · {p.name}</strong><p>{p.files} 个文件 · {p.lines} 行</p>
      {(p.repositories||(p.github?[p.github]:[])).map(r=><p key={r.url}>{r.url} · <code>{r.commit}</code></p>)}
      {p.repositories&&(result.combined?.[i]?<button className="button-secondary" onClick={()=>saveZip(result.combined![i],`repositories-${i}.zip`)}>保存合并快照</button>:<small>请使用比较时另存的合并快照复验。</small>)}</div>)}
    {!report.architecture&&!report.archaeology&&<small>启用组件架构分析或软件考古后可查看依赖和演进记录。</small>}
    {report.archaeology && <ArchaeologyPanel data={report.archaeology} profiles={profiles}/>}
    {report.architecture && <ArchitecturePanel data={report.architecture} preview={result.preview?(i)=>{
      jump(report.pairs.length+(report.ir_pairs?.length||0)+(report.lineage?.pairs.length||0)+(logic?.pairs.length||0)+i);
    }:undefined}/>}
    </>}
    {tab===1&&<>
    {report.refactoring && <RefactoringPanel data={report.refactoring} select={result.preview?(i)=>{
      setActive(rangeOffset-(report.semantic?.pairs.length||0)-(report.refactoring?.pairs.length||0)+i);
      document.getElementById('software-locations')?.scrollIntoView({block:'center'});
    }:undefined}/>}
    {report.semantic && <SemanticPanel data={report.semantic} select={result.preview?(i)=>{
      setActive(rangeOffset-(report.semantic?.pairs.length||0)+i);
      document.getElementById('software-locations')?.scrollIntoView({block:'center'});
    }:undefined}/>}
    {report.advanced && <AdvancedPanel value={report.advanced}/>}
    {report.structure && <div className={styles.dimensions}>{report.structure.map(row=><div key={row.label}>
      <h3>{row.label}</h3><strong>{percent(row.similarity)}</strong>
      <p>A {row.left} · B {row.right} · 扣除 {row.excluded} · 剩余 {row.remaining}</p>
      {row.samples.length > 0 && <details><summary>查看对应样本</summary>{row.samples.map((sample,index)=><p key={index}>{sample}</p>)}</details>}
    </div>)}</div>}
    {profiles.map((profile,index)=>profile.skipped?.length ? <details key={index}><summary>{roles[index]} 有 {profile.skipped.length} 个文件未完成语法解析，结构比例不适用</summary>{profile.skipped.join("、")}</details> : null)}
    <div>{sources.map((source,index) => {const github=profiles[index].github;return <div key={source}><p>{source}</p>
      {github && <a className={styles.commit} href={`${github.url}/commit/${github.commit}`} target="_blank" rel="noopener noreferrer">{github.url} · {github.ref} · {github.commit}</a>}</div>;})}</div>
    {report.insights && <Details data={report.insights} profiles={profiles}/>}
    {pairs.length > 0 && <div>
      <h3 id="software-locations">对应位置 <small>词元、函数结构及来源复核样本</small></h3>
      {result.preview?.[active] && <div className={styles.windows}>{(["left","right"] as const).map((side,index)=><div key={side}>
        <strong>{roles[index]} · {pairs[active][side][0]}</strong>
        <pre>{result.preview?.[active]?.[side]?.map(([line,content])=>{
          const start=pairs[active][side][1];
          const end=pairs[active].ends?.[index]??start;
          return <span key={line} data-hit={line>=start&&line<=end}>{line}  {content}</span>;
        }) ?? "当前材料没有可显示的源码片段。"}</pre>
      </div>)}</div>}
      <small>{result.preview ? "选择下方位置切换预览。高亮显示命中行，每行预览前 300 字符。" : "归档不保存源码。重新上传原件比较可查看高亮片段。"}</small>
      {pairs.map((pair,index) => <button type="button" disabled={!result.preview} aria-pressed={!!result.preview && active===index} onClick={()=>setActive(index)} key={`${pair.fingerprint}-${index}`} className={styles.pair}>
        <span>A · {pair.left.join(":")}</span><span>B · {pair.right.join(":")}</span><code title={pair.fingerprint}>{pair.kind || '词元'} · {pair.fingerprint.slice(0, 12)}</code>
      </button>)}
    </div>}
    <div>{differences.map(line => <p key={line}>{line}</p>)}</div>
    <small>{report.limits}</small>
    <details><summary>校验信息 · SHA-256</summary>{[...profiles, report].map((item,index) => <p key={index}>{index === profiles.length ? "报告" : roles[index]} <code>{item.sha256}</code></p>)}</details>
    </>}
    <Review tab={tab} result={result} caseId={caseId} refresh={refresh}/>
    </div>
  </section>;
}

export default function SoftwareComparisonPage() {
  const [files, setFiles] = useState<(File | null)[]>([null, null, null]);
  const [extra,setExtra]=useState(['','']);
  const [professional,setProfessional]=useState(false);
  const [urls,setUrls] = useState<(string|null)[]>([null,null,null]);
  const ready = (index:number)=>!!(files[index] || urls[index]?.trim());
  function changeUrl(index:number,value:string|null) {
    changeFile(index,null);
    setUrls(current=>current.map((old,position)=>position===index ? value : old));
  }
  function appendSource(body:FormData,index:number) {
    const file=files[index], url=urls[index]?.trim();
    if(url) body.append(fields[index]+"_url",url);
    else if(file) body.append(fields[index],file);
  }
  const [cases, setCases] = useState<CaseOverview[]>([]);
  const [caseId, setCaseId] = useState("");
  const [history, setHistory] = useState<Result[]>([]);
  const [search,setSearch] = useState<Search>();
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [archiveError, setArchiveError] = useState("");
  const [advanced,setAdvanced]=useState(false);
  const [archaeology,setArchaeology]=useState(false);
  const [architecture,setArchitecture]=useState(false);
  const [refactoring,setRefactoring]=useState(false);
  const [semantic,setSemantic]=useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    loadCaseOverviews(controller.signal).then(setCases).catch(() => {
      if (!controller.signal.aborted) setArchiveError("案件列表暂不可用，仍可直接比较。");
    });
    return () => controller.abort();
  }, []);
  const saved = result?.artifact_id;
  const [revision,setRevision] = useState(0);
  useEffect(() => {
    if (!caseId) return;
    const controller = new AbortController();
    api<Result[]>(`${endpoint}/cases/${caseId}`, {signal:controller.signal}).then(rows => {
      if (!controller.signal.aborted) setHistory(rows);
    }).catch(() => { if (!controller.signal.aborted) setArchiveError("未能读取归档记录。"); });
    return () => controller.abort();
  }, [caseId, saved, revision]);

  function changeFile(index: number, file: File | null) {
    if (busy) return;
    setSearch(undefined);
    setResult(null);
    setError("");
    setFiles(current => current.map((item, position) => position === index ? file : item));
  }
  async function lookup() {
    if (!ready(0) || !caseId) return;
    const body = new FormData(); appendSource(body,0);
    setBusy(true); setError(""); setSearch(undefined);
    try {setSearch(await api<Search>(`${endpoint}/cases/${caseId}/search`,{method:"POST",body}));}
    catch (reason) {setError(apiErrorMessage(reason,"历史检索失败。"));}
    finally {setBusy(false);}
  }
  async function compare() {
    setSearch(undefined);
    const body = new FormData();
    fields.forEach((_, index) => appendSource(body,index));
    if(professional)body.append('professional','true');
    extra.forEach((text,i)=>{if(urls[i]?.trim())text.split(/\r?\n/).filter(x=>x.trim()).forEach(x=>body.append(fields[i]+'_more',x.trim()));});
    if (archaeology) body.append("archaeology","true");
    if (architecture) body.append("architecture","true");
    if (refactoring) body.append("refactoring","true");
    if (semantic) body.append("semantic","true");
    if (advanced) body.append("advanced","true");
    if (caseId) body.append("case_id", caseId);
    setBusy(true); setError(""); setResult(null);
    try { setResult(await api<Result>(endpoint, {method:"POST", body})); }
    catch (reason) { setError(apiErrorMessage(reason, "比较失败，请检查材料或本机引擎。")); }
    finally { setBusy(false); }
  }
  return <div className="content-matters">
    <header className="matter-heading"><div><p className="matter-meta">知识产权保护 · 源码分析</p>
      <h1>软件作品技术比较</h1><p>对照两份源码，定位共同结构和函数差异，供人工复核。</p></div></header>
    <section className={`matter-panel ${styles.stack}`}>
      <div className={styles.row}><h2>比较材料</h2><small>本机静态分析 · 不执行源码</small></div>
      <div className={styles.files}>{roles.map((role, index) => {
        const file = files[index];
        const remote = urls[index] !== null;
        const Icon = file ? FileCode2 : index === 2 ? Layers : UploadCloud;
        return <div className={styles.slot} key={role}>
          <div className={styles.tabs}><strong>{role}{index===2 && "（可选）"}</strong>
            <div role="group" aria-label={role+"来源"}>{["本地文件","GitHub"].map((name,position)=><button type="button" key={name} disabled={busy} aria-pressed={remote===!!position} onClick={()=>{if(remote!==!!position)changeUrl(index,position ? "" : null);}}>{name}</button>)}</div>
          </div>
          {remote ? <label className={styles.remote}>公开仓库或版本链接
            <input type="url" autoComplete="off" spellCheck={false} maxLength={400} aria-label={role+" GitHub 链接"} placeholder="https://github.com/owner/repo" disabled={busy} value={urls[index] || ""} onChange={event=>changeUrl(index,event.target.value)}/>
            {index<2&&urls[index]?.trim()&&<textarea aria-label={role+'附加仓库'} className={styles.noteInput} placeholder="附加仓库（可选，每行一个，最多三个）" disabled={busy} value={extra[index]} onChange={e=>{setExtra(extra.map((v,i)=>i===index?e.target.value:v));setResult(null);setSearch(undefined);}}/>}
          </label> : <label className={styles.drop} data-ready={!!file} onDragOver={event => event.preventDefault()} onDrop={event => {
            event.preventDefault();
            if (event.dataTransfer.files.length === 1) changeFile(index, event.dataTransfer.files[0]);
            else setError("每个位置请选择一个文件，多文件请打包为 ZIP。");
          }}>
            <input aria-label={role} type="file" disabled={busy} accept=".zip,.c,.cc,.cpp,.cxx,.h,.hh,.hpp,.rs,.py,.java,.go,.cs,.js,.jsx,.mjs,.ts,.tsx" onChange={event => {
              const selected = event.target.files?.[0];
              if (selected) changeFile(index, selected);
              event.target.value = "";
            }}/>
            <Icon size={25}/><span>
              <span>{file?.name || (index === 2 ? "添加公共模板或基础版本，扣除其中已出现的指纹" : "点击选择或拖入源码 / ZIP")}</span></span>
          </label>}
          {file && <button className={styles.remove} disabled={busy} aria-label={`移除${role}`} onClick={() => changeFile(index, null)}>×</button>}
        </div>;
      })}</div>
      {urls.some(url=>url!==null) && <small>支持仓库首页、/tree/分支或标签、/commit/提交号。后端联网下载公开快照并固定提交版本。请勿粘贴令牌，私有项目请上传 ZIP。</small>}
      <div className={styles.note}>
        <label><input type="checkbox" checked={advanced} disabled={busy} onChange={event=>{setAdvanced(event.target.checked);setResult(null);}}/> <strong>增强分析</strong>　控制流与数据流 · 开源基线 · Git 谱系</label>
        <p>增加本地计算时间。两侧均为 GitHub 来源时，额外读取每侧最多 100 条公开提交记录。</p>
      </div>
      <div className={styles.note}>
        <label><input type="checkbox" checked={professional} disabled={busy} onChange={e=>{setProfessional(e.target.checked);setResult(null);}}/> <strong>逻辑依赖分析</strong>　常量差异、返回值切片与复核优先级</label>
        <p>同时启用思想与表达筛查、标识符归一化和双侧行范围定位。每份最多索引 20,000 个函数，分析 384 个依赖切片和 60,000 个表达窗口。</p>
      </div>
      <div className={styles.note}>
        <label><input type="checkbox" checked={refactoring} disabled={busy} onChange={event=>{setRefactoring(event.target.checked);setResult(null);}}/> <strong>函数重构分析</strong>　改名、跨文件迁移与拆分合并</label>
        <p>本地静态分析，按双方分别计算函数体覆盖。每份最多索引 2,048 个函数，无需模型。</p>
      </div>
      <div className={styles.note}>
        <label><input type="checkbox" checked={architecture} disabled={busy} onChange={event=>{setArchitecture(event.target.checked);setResult(null);}}/> <strong>组件架构分析</strong>　组件对应、依赖变化与循环检测</label>
        <p>建议使用多文件 ZIP 或 GitHub 仓库。多仓项目可在每份 ZIP 中按 repos/仓库名/ 放置源码。仅分析已提交的文件。</p>
      </div>
      <div className={styles.note}>
        <label><input type="checkbox" checked={archaeology} disabled={busy} onChange={event=>{setArchaeology(event.target.checked);setResult(null);}}/> <strong>软件考古与演进</strong>　单侧画像、函数时间线与来源核查</label>
        <p>本地材料只分析快照。GitHub 来源每侧最多回看五个首父链版本和三个公开引用，双仓另核对各 100 条以内的提交谱系。</p>
      </div>
      <div className={styles.note}>
        <label><input type="checkbox" checked={semantic} disabled={busy} onChange={event=>{setSemantic(event.target.checked);setResult(null);}}/> <strong>本地代码语义模型</strong>　跨语言函数检索</label>
        <p>本机 CPU 推理，{refactoring?'每份按摘要抽取最多 96 个不同函数体':'每份取前 48 个符合条件的函数'}，每函数最多 192 个词元。去除与上游函数体字节一致的样本，展示最多 8 对候选。</p>
      </div>
      <small>支持 UTF-8 编码的 C、C++、Rust、Python、Java、Go、C#、JavaScript 和 TypeScript。单个源文件限 512 KiB，每份 ZIP 限 8 MiB，最多分析 256 个源文件、合计 4 MiB。</small>
      <div className={styles.row}>
        <label className={styles.selector}>关联案件<select disabled={busy} value={caseId} onChange={event => {
          setCaseId(event.target.value); setHistory([]); setSearch(undefined); setResult(null); setError(""); setArchiveError("");
        }}><option value="">仅本次比较，不归档</option>{cases.map(row => <option key={row.case.id} value={row.case.id}>#{row.case.id} · {row.case.title}</option>)}</select></label>
        <div className={styles.actions}>{caseId && <button className="button-secondary" disabled={busy || !ready(0) || !!(urls[0]&&extra[0].trim())} onClick={lookup}>用 A 检索本案</button>}
        <button className="button-primary" disabled={busy || !ready(0) || !ready(1)} onClick={compare}><GitCompare size={17}/>{busy ? "处理中…" : caseId ? "比较并归档" : "开始比较"}</button></div>
      </div>
      {caseId && <small>归档包含报告、路径、函数名、依赖名称和指纹摘要，请另行保管源码。检索仅使用作品 A，不新增归档。</small>}
      {search && <div className={styles.note}><h3>历史候选 · {search.matches.length} 项</h3>
        <small>已核验 {search.scanned} 份归档，跳过 {search.invalid} 份异常记录。限最近 100 份，旧报告仅匹配文件哈希。指纹抽样估计未扣上游，请使用原件复比。</small>
        {search.matches.map((item,index)=><p key={index}>#{item.artifact_id} · {item.name} · {item.exact ? "原件 SHA-256 相同" : `估计相似度 ${percent(item.score)}`}</p>)}
      </div>}
      {archiveError && <small>{archiveError}</small>}
      {error && <p role="alert" className="matter-alert">{error}</p>}
    </section>
    <div aria-live="polite">{result && <Findings key={`${result.report.sha256}-${result.review_id}-${!!result.preview}`} result={result} caseId={caseId} refresh={()=>setRevision(value=>value+1)}/>}</div>
    <SoftwareTools cases={cases}/>
    <details className="matter-panel"><summary>检测引擎评测</summary><BenchmarkPanel/></details>
    {!!history.length && <section className={`matter-panel ${styles.stack}`}><h2>案件归档 <small>最近 30 份</small></h2>
      {history.map(item => <button key={item.artifact_id} disabled={busy} className="button-secondary" onClick={() => {setResult(item); setError("");}}>#{item.artifact_id} · {item.report.profiles.map(profile => profile.name).join(" / ")}</button>)}
    </section>}
  </div>;
}
