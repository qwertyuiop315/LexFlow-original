"use client";

import { useState } from "react";
import { Download, Search } from "lucide-react";
import { downloadBlob } from "@/lib/local-vision";
import desk from "./desk.module.css";
import styles from "./attribution.module.css";

type Package = {
  name: string; version: string; declared: string; locked: boolean; direct: boolean;
  chain: string[]; files: string[]; line: number; line_path: string; source: string;
  manifest: string; declaration_line: number; installed_name: string; installed_version: string;
  installed_manifest: string; install_conflict: boolean; purl: string;
};
type Location = {
  path: string; start: number; end: number; sha256: string; excerpt_sha256: string;
  components: {name: string; version: string}[];
};
type Region = {
  id: string; left: Location; right: Location; sources: Location[]; lines: number;
  kind: string; eligible: boolean; excluded: boolean; reason: string; source_count: number;
};
type Side = {
  role: string; issues: string[]; partial: boolean; packages: Package[];
  inventory: {path: string; sha256: string; bytes: number}[];
  roots: {path: string; name: string; version: string; license: string}[];
  notices: {kind: string; path: string; line: number; value: string; sha256: string}[];
};
export type Attribution = {
  sides: Side[]; regions: Region[]; summary: {shared: number; automatic: number; excluded: number; remaining: number; unknown: boolean};
  variants: Record<string, Record<string, string[]>>; file_matches: {role: string; path: string; sources: string[]; source_count: number; sha256: string}[];
  coverage: {files: number; indexed: number}[]; issues: string[]; partial: boolean; limit: string;
  algorithm: string; version: string; history: {at: string; reason: string; reviewer: string; region: string; action: string; parent: string}[];
};
export type Adjustment = {region: string; action: "retain" | "restore"; reason: string; reviewer: string};
export type SourcePreviews = Record<string, string[][]>;

const roles: Record<string, string> = {A:"作品 A", B:"作品 B", U:"共同上游"};
const kinds: Record<string, string> = {spdx:"SPDX", license:"许可文件", notice:"声明", copyright:"版权", manifest:"清单许可"};
const label = (row: Region) => row.excluded ? "已扣除" : row.eligible ? "人工保留" : "待核";
const span = (loc: Location) => loc.path + " · L" + loc.start + "–" + loc.end;

export function AttributionCounts({data}: {data: Attribution}) {
  const s = data.summary;
  return <div className={styles.counts}>
    <div>共同源码<strong>{s.shared} 行</strong></div>
    <div>上游扣除<strong>{s.excluded} 行</strong></div>
    <div>保留待核<strong>{s.remaining} 行</strong></div>
  </div>;
}

function Source({role, loc, lines}: {role: string; loc: Location; lines?: string[]}) {
  return <div className={styles.source}>
    <strong>{role}</strong> <code>{span(loc)}</code>
    {loc.components.map((c, i) => <small key={i}>{c.name} {c.version || "版本未知"}</small>)}
    {lines?.length ? <pre tabIndex={0}>{lines.map((line,i) => <span key={i}><i>{loc.start+i}</i>{line}{"\n"}</span>)}</pre> : null}
    <details className="ev-more"><summary>文件与区间摘要</summary>
      <small>文件 SHA-256</small><code>{loc.sha256}</code>
      <small>区间 SHA-256</small><code>{loc.excerpt_sha256}</code>
    </details>
  </div>;
}

function PackageList({side}: {side: Side}) {
  const [query,setQuery] = useState("");
  const [limit,setLimit] = useState(16);
  const list = side.packages.filter(p => [p.name,p.version,...p.chain].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  return <div className={desk.stack}>
    {side.roots.map((r,i) => <div key={i}><b>{r.name || "项目清单"} {r.version}</b>　{r.license || "许可待核"}<small>{r.path}</small></div>)}
    <label className={styles.search}><Search size={16}/><input type="search" placeholder="搜索包名、版本或依赖路径" aria-label="搜索组件" value={query} onChange={e => {setQuery(e.target.value); setLimit(16);}} /></label>
    <small>共 {list.length} 条记录。安装目录只说明提交材料中有文件，版本以对应清单为线索。</small>
    {list.slice(0,limit).map((p,i) => <details className={styles.item} key={p.purl + i + query}>
      <summary><b>{p.name}</b>　{p.version || "版本未知"}　{p.direct ? "直接依赖" : p.chain.length ? "间接依赖" : "未关联依赖链"}
        <small>{p.declared && "声明 " + p.declared + " · "}{p.locked ? "已锁定" : "未锁定"} · {p.files.length ? "有安装文件" : "未见安装文件"}{p.install_conflict && " · 安装信息冲突"}</small>
      </summary>
      <p>{p.chain.join(" → ") || "无可回查的依赖路径"}</p>
      {p.declaration_line > 0 && <p>声明位置　{p.manifest} · L{p.declaration_line}</p>}
      {p.line_path && <p>核对位置　{p.line_path} · L{p.line}</p>}
      {p.installed_manifest && <p>安装清单　{p.installed_manifest} · {p.installed_name} {p.installed_version}</p>}
      {p.files.map(f => <small key={f}>{f}</small>)}
      <code>{p.purl}</code>
    </details>)}
    {list.length > limit && <button className="btn sm" type="button" onClick={() => setLimit(limit + 32)}>显示更多组件</button>}
  </div>;
}

function RegionReview({data,preview,adjust}: {data: Attribution;preview?: SourcePreviews;adjust?: (body: Adjustment) => Promise<void>}) {
  const [selected, select] = useState(data.history.at(-1)?.region || data.regions.find(r => r.eligible)?.id || data.regions[0]?.id);
  const [reason, setReason] = useState("");
  const [reviewer, setReviewer] = useState("本机复核人");
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const row = data.regions.find(r => r.id === selected);
  if (!row) return <p>没有定位到双方共有的有效源码行。可继续查看依赖、许可和覆盖情况。</p>;
  const excerpt = preview?.[row.id];
  return <div className={desk.stack}>
    <label className="field"><span>共同区间 · {data.regions.length} 段</span>
      <select aria-label="选择共同区间" disabled={busy} value={row.id} onChange={e => {select(e.target.value);setReason("");setError("");}}>
        {data.regions.map((r,i) => <option key={r.id} value={r.id}>{i+1} · {label(r)} · {r.lines} 行 · {span(r.left)}</option>)}
      </select>
    </label>
    <div><b>{label(row)} · {row.kind === "file" ? "整份文件的有效行" : "局部片段"}</b>　{row.reason}
      {row.eligible && !row.excluded && <small>人工调整优先，已将此区间计回待核行。</small>}</div>
    <div className={styles.sides}>
      <Source role="A" loc={row.left} lines={excerpt?.[0]}/>
      <Source role="B" loc={row.right} lines={excerpt?.[1]}/>
    </div>
    {row.sources.length > 0 && <div><b>上游位置 · {row.source_count} 处</b>
      {row.sources.map((loc,i) => <Source key={i} role={"U"+(i+1)} loc={loc} lines={!i ? excerpt?.[2] : undefined}/> )}
    </div>}
    <small>{excerpt ? "每侧预览前 8 行，每行前 180 字。多来源时预览首项，位置最多列出 8 处。" : "归档只保存定位与摘要，核对源码请使用对应原件。"} 区间编号 {row.id.slice(0,12)}</small>
    {row.eligible && (adjust ? <fieldset className={styles.edit} disabled={busy}>
      <legend>调整上游扣除</legend>
      <label className="field"><span>复核人</span><input value={reviewer} maxLength={100} onChange={e=>setReviewer(e.target.value)}/></label>
      <label className="field"><span>调整理由</span><textarea maxLength={500} rows={2} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <small>保存后报告版本会变化，原采纳失效，须重新复核后才能交付。</small>
      <button className="btn sm" type="button" disabled={!reviewer.trim() || !reason.trim()} onClick={async () => {
        setBusy(true);setError("");
        try {
          await adjust({reviewer,reason,region:row.id,action:row.excluded ? "retain" : "restore"});
          setReason("");
        } catch (e) {setError(e instanceof Error ? e.message : "调整失败，请重新打开归档。");}
        finally {setBusy(false);}
      }}>{row.excluded ? "保留此区间" : "恢复自动扣除"}</button>
      {error && <p role="alert">{error}</p>}
    </fieldset> : <small>关联案件并归档后可保留此区间或恢复自动扣除。</small>)}
  </div>;
}

export function AttributionPanel({data,preview,adjust,reportHash}: {
  data: Attribution; preview?: SourcePreviews; adjust?: (body: Adjustment) => Promise<void>; reportHash: string;
}) {
  const [tab,setTab] = useState(0);
  const [which,setWhich] = useState(0);
  const side = data.sides[which];
  const variants = Object.entries(data.variants);
  const warnings = [...data.issues,...data.sides.flatMap(s => s.issues.map(msg => roles[s.role] + " · " + msg))];
  return <section aria-label="组件与共同上游" className={styles.panel}>
    <h3>组件与共同上游</h3>
    <AttributionCounts data={data}/>
    <small>自动规则可扣 {data.summary.automatic} 行，人工调整 {data.history.length} 次。与词元指纹分别统计。{data.limit}</small>
    {data.summary.unknown && <p className="ban">缺少有效上游源码，来源待查。依赖同名不会触发扣除。</p>}
    {data.partial && <p className="ban">部分材料未完整覆盖，请展开核对提示。</p>}
    {!!variants.length && <details className="ev-more"><summary>存在不同版本 · {variants.length} 个组件</summary>
      {variants.map(([name,values]) => <p key={name}>{name}　{Object.entries(values).map(([key, versions]) => roles[key] + " " + versions.join("、")).join(" / ")}</p>)}
    </details>}
    {!!warnings.length && <details className="ev-more"><summary>核对提示 · {warnings.length} 项</summary>{warnings.map((msg,i)=><p key={i}>{msg}</p>)}</details>}
    <div className={styles.tabs}>{["源码区间","组件清单","许可与版权","文件与覆盖","调整记录"].map((title,i) =>
      <button type="button" key={i} aria-pressed={tab===i} onClick={()=>setTab(i)}>{title}</button>)}</div>
    {tab>0 && tab<4 && <div className={styles.tabs}>{data.sides.map((s,i)=><button type="button" key={i} aria-pressed={i===which} onClick={()=>setWhich(i)}>{roles[s.role]}</button>)}</div>}
    {tab===0 && <RegionReview data={data} preview={preview} adjust={adjust}/>}
    {tab===1 && <PackageList side={side} key={side.role}/>}
    {tab===2 && <div className={desk.stack}>
      {side.notices.length===0 && <p>本次未提取到声明，请核对原件和发布材料。</p>}
      {side.notices.map((n,i)=><div key={i} className={styles.source}>
        <b>{kinds[n.kind]||n.kind}</b>　{n.value}<small>{n.path} · L{n.line}</small><code>{n.sha256}</code>
      </div>)}
    </div>}
    {tab===3 && <>
      <p>本次读取 {side.inventory.length} 份材料。源码定位覆盖 {data.coverage[which].files} 个文件，索引 {data.coverage[which].indexed} 行。</p>
      {side.role !== "U" && <details className="ev-more"><summary>与上游文件字节相同 · {data.file_matches.filter(f=>f.role===side.role).length} 项</summary>
        {data.file_matches.filter(f=>f.role===side.role).map((f,i)=><p key={i}>{f.path} → {f.sources.join("、")}（共 {f.source_count} 处）</p>)}
      </details>}
      <details className="ev-more"><summary>原始文件摘要</summary>{side.inventory.map(f=><p key={f.path}>{f.path} · {f.bytes} 字节<small>{f.sha256}</small></p>)}</details>
    </>}
    {tab===4 && (data.history.length ? data.history.slice().reverse().map((h,i)=><article className={styles.source} key={i}>
      <b>{h.action==="retain" ? "人工保留" : "恢复自动扣除"}</b>　{h.reviewer} · {new Date(h.at).toLocaleString()}
      <p>{h.reason}</p><small>区间 {h.region.slice(0,12)} · 上一版本 {h.parent}</small>
    </article>) : <p>尚无人工调整。</p>)}
    <button className="btn sm quiet" type="button" onClick={()=>downloadBlob(new Blob([JSON.stringify({report_sha256:reportHash,...data},null,2)],{type:"application/json"}),"组件与来源索引.json")}><Download/>下载组件与来源索引</button>
    <small>{data.version} · {data.algorithm} · 每份材料最多 512 个源码文件、50,000 行，全局最多列出 128 对区间。</small>
  </section>;
}
