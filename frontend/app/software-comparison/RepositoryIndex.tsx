"use client";

import { useContext, useEffect, useRef, useState } from "react";
import { Database, Download, FolderOpen, Pause, Play, RefreshCw, Trash2 } from "lucide-react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { api, API_BASE, apiErrorMessage, downloadApiFile } from "@/lib/api";
import { AddMatch, CaseReviews, useReviewContext } from "./MatchReview";
import { HistoryReviews, useHistoryReview } from "./HistoryReview";
import { Evolution, StartHistory, type Seed } from "./Evolution";
import { IndexCoverage } from "./IndexCoverage";
import desk from "./desk.module.css";
import styles from "./repository-index.module.css";

const sides = { A: "作品 A", B: "作品 B", U: "共同上游" };
type Side = keyof typeof sides;
type Batch = {
  side: Side; batch: string; files: number;
  origin: {kind: string; ignored: number; sha256?: string; commit?: string; group?: string; parts?: number; part?: number};
};
const states = {
  collecting: "待检索", indexing: "建立指纹索引中", searching: "跨批检索中",
  paused: "已暂停", cancelled: "已取消", failed: "未完成", ready: "检索完成", interrupted: "已中断",
};
type Summary = {
  id: string; revision: number; name: string; state: keyof typeof states; control: string | null;
  batches: Batch[]; error?: string;
  stats: Record<"files"|"processed"|"functions"|"truncated"|"reused"|"no_candidates"|"failed"|
    "ignored"|"limited"|"queries"|"verified"|"searched"|"total_a"|"adaptive"|"partial_queries"|"automatic_checks"|"candidates"|"on_demand", number>;
};
type Location = { batch: string; path: string; name: string; start: number; end: number; digest: string; side: Side };
type Verification = { method: string; ranges: {left:[number, number]; right:[number, number]}[]; matched_tokens:number };
type Candidate = { right: Location; score: number; shared: number; verification: Verification | null; checked: boolean };
type Match = { upstream?: number; hot?: number; id: number; left: Location; candidates: Candidate[]; partial: boolean; issues: string[] };
type Page = { total: number; items: Match[] };
type CheckUpdate = (data: Pick<Summary,"revision"|"stats">) => void;
type Preview = { stats: Summary["stats"]; revision: number; left: string; right: string; verification: Verification | null; truncated: boolean };
type Ranking = { scores: number[]; model: string; revision: string; truncated: number };
type Task = (signal: AbortSignal) => Promise<void>;
type Action = (task: Task) => Promise<void>;
const pageSize = 10;
const isRunning = (summary: Summary) => summary.state === "indexing" || summary.state === "searching";

function splitDirectory(files: File[]) {
  const groups: File[][] = [];
  let bytes = 0, skipped = 0;
  const reasons={client_size:0,client_extension:0,client_directory:0};
  for (const file of [...files].sort((a,b) => a.webkitRelativePath < b.webkitRelativePath ? -1 : a.webkitRelativePath > b.webkitRelativePath ? 1 : 0)) {
    const path = file.webkitRelativePath;
    if (!path || !/\.(c|h|hh|cc|cpp|cxx|hpp|rs|py|java|js|jsx|mjs|ts|tsx|cs|go|php|rb|kt|kts)$/i.test(path)
      || /(^|\/)(\.git|\.venv|__pycache__|node_modules|vendor|third_party|__macosx|dist|build|target)\//i.test(path)
      || file.size > 512 * 1024) {
      if (file.size>512*1024) reasons.client_size++;
      else if (/(^|\/)(\.git|\.venv|__pycache__|node_modules|vendor|third_party|__macosx|dist|build|target)\//i.test(path)) reasons.client_directory++;
      else reasons.client_extension++;
      skipped++;
      continue;
    }
    if (!groups.length || groups[groups.length - 1].length >= 240 || bytes + file.size > 6 * 1024 * 1024) {
      groups.push([]);
      bytes = 0;
    }
    groups[groups.length - 1].push(file);
    bytes += file.size;
  }
  return {groups, skipped, reasons};
}

function ImportBatch({entry, url, update, act, disabled}: {
  entry: Summary; url: string; update: (s: Summary) => void; act: Action; disabled: boolean;
}) {
  const confirm = useConfirmation();
  const [side, setSide] = useState<Side>("A");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("directory");
  const [github, setGithub] = useState("");
  const [archive, setArchive] = useState<File>();
  const [directory, setDirectory] = useState<{groups: File[][]; skipped: number;reasons?:Record<string,number>}>({groups:[], skipped:0});
  const [progress, setProgress] = useState("");
  const [revision, reset] = useState(0);
  function clear() {
    setGithub(""); setArchive(undefined); setDirectory({groups:[], skipped:0});
    setProgress(""); reset(v => v+1);
  }
  const count = kind === "directory" ? directory.groups.length : 1;
  const batchAt = (i: number) => name.trim() + (count > 1 ? "-" + String(i+1).padStart(3, "0") : "");
  const existing = entry.batches.filter(b => b.side === side);
  const ready = name.trim() && (kind === "directory" ? count > 0 && count <=1024 : kind === "zip"
    ? archive && archive.size > 0 && archive.size <= 8*1024*1024 : github.trim());
  async function stage(signal: AbortSignal) {
    const incoming = new Set(Array.from({length:count}, (_,i)=>batchAt(i)));
    const replaced = existing.filter(b=>incoming.has(b.batch) || (kind==="directory" && b.origin.group===name.trim()));
    if (replaced.length && !await confirm({
      title:"替换已有批次？",
      description:sides[side]+" 有 "+replaced.length+" 个受影响的批次（"+replaced.slice(0,4).map(b=>b.batch).join("、")+
        (replaced.length>4 ? "等" : "")+"）。同名批次会整体替换。"+
        (kind==="directory" ? "最后一批完成时，将移除同组不再使用的旧分片。" : ""),
      tone:"destructive", confirmLabel:"确认替换",
    })) return;
    const uploadId=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    for (let i=0; i<count; i++) {
      if (signal.aborted) return;
      setProgress("正在加入第 "+(i+1)+" / "+count+" 批，已完成 "+i+" 批。");
      const body = new FormData();
      body.append("side",side);
      body.append("batch",batchAt(i));
      if (kind==="directory") {
        const group = directory.groups[i];
        body.append("group",name.trim());
        if(count>1)body.append("upload_id",uploadId);
        body.append("parts",String(count));
        body.append("part",String(i+1));
        body.append("paths",JSON.stringify(group.map(file => file.webkitRelativePath)));
        if(i===0 && directory.reasons)body.append("skipped_reasons",JSON.stringify(directory.reasons));
        body.append("skipped",String(i === 0 ? directory.skipped : 0));
        group.forEach(file => body.append("files",file,file.name));
      } else if (kind==="zip" && archive) {
        body.append("archive",archive);
      } else body.append("github",github.trim());
      try {
        update(await api<Summary>(url+"/stage",{method:"POST",body,signal}));
      } catch (e) {
        setProgress("第 "+(i+1)+" 批未完成。此前已完成 "+i+" 批，请先刷新核对。");
        throw e;
      }
    }
    clear(); setName("");
    setProgress("已加入"+sides[side]+" · "+count+" 批。");
    if (side==="A" && !entry.batches.some(b => b.side==="B")) setSide("B");
  }
  return <fieldset className={styles.box} disabled={disabled}>
    <legend>加入材料</legend>
    <div className={styles.fields}>
      <label className="field"><span>材料归属</span><select value={side} onChange={e=>setSide(e.target.value as Side)}>
        {Object.entries(sides).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <label className="field"><span>批次名称</span><input placeholder="例如 core-01" maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></label>
      <label className="field"><span>添加方式</span><select value={kind} onChange={e=>{clear();setKind(e.target.value);}}>
        <option value="directory">本地目录</option><option value="zip">ZIP 压缩包</option><option value="github">公开 GitHub 仓库</option>
      </select></label>
    </div>
    {kind === "github" ? <label className="field"><span>公开仓库、分支或提交链接</span>
      <input type="url" autoComplete="off" maxLength={400} placeholder="https://github.com/owner/repo" value={github} onChange={e=>setGithub(e.target.value)}/>
      <small>加入时将联网读取公开仓库。请勿填写口令或访问令牌。</small></label>
    : kind === "zip" ? <label className="field"><span>选择 ZIP（每份至多 8 MiB）</span>
      <input key={revision} type="file" accept=".zip" onChange={e=>setArchive(e.target.files?.[0])}/>
      {archive && archive.size > 8*1024*1024 && <small role="alert">文件过大，请解压后选择本地目录。</small>}</label>
    : <div><label className="field"><span>选择源码目录</span>
      <input key={revision} type="file" multiple ref={element=>{element?.setAttribute("webkitdirectory","");}}
        onChange={e=>{setProgress("");setDirectory(splitDirectory(Array.from(e.target.files || [])));}}/></label>
      <small>每批最多 240 份、合计 6 MiB。全仓检索和版本演变支持 PHP、Ruby、Kotlin。忽略常见构建目录、node_modules、不支持的扩展名和超过 512 KiB 的文件。</small>
      {!!(count || directory.skipped) && <p>可加入 {directory.groups.reduce((n,g)=>n+g.length,0)} 份 · 跳过 {directory.skipped} 份 · 分为 {count} 批</p>}
      {count>1024 && <p role="alert">超过 1,024 批，请缩小目录范围。</p>}
      {count>1 && <small>批次名会自动加上 -001 等序号。同组旧分片在最后一批上传完成后自动清理。</small>}
    </div>}
    <div className={styles.actions}><button type="button" disabled={!ready} className="button-secondary" onClick={()=>void act(stage)}><FolderOpen/>加入批次</button>
      <small>同一侧的同名批次会整体替换。材料变更后需重新检索，先前采纳的区间转为历史记录。</small></div>
    {progress && <p role="status">{progress}</p>}
  </fieldset>;
}

function Progress({entry}: {entry:Summary}) {
  const s = entry.stats;
  const searching = entry.state==="searching";
  const done = searching ? s.searched : s.processed;
  const total = searching ? s.total_a : s.files;
  return <div className={desk.stack}>
    <div role="status">
      <strong>{states[entry.state]}</strong>
      {entry.control && <span>{entry.control==="paused" ? " · 正在暂停" : " · 正在取消"}</span>}
      {isRunning(entry) && <> · {done} / {total} 份文件
        <progress className={styles.progress} aria-label="全仓检索进度" max={Math.max(1,total)} value={done}/></>}
      {entry.error && <p role="alert">{entry.error}</p>}
    </div>
    <div className={styles.stats}>
      <div>已处理文件<strong>{s.processed} / {s.files}</strong></div>
      <div>索引函数<strong>{s.functions}</strong></div>
      <div>无候选函数<strong>{s.no_candidates}</strong></div>
      <div>已定位的查询<strong>{s.verified}</strong></div>
    </div>
      <div>
        {entry.state==="ready" && <small>共 {s.candidates} 对候选 · 自动核验 {s.automatic_checks} 对 · 按需核验 {s.on_demand} 对 · 未核验 {s.candidates-s.automatic_checks-s.on_demand} 对</small>}
        <small>复用 {s.reused} · 忽略 {s.ignored} · 解析失败 {s.failed} · 受限文件 {s.limited}</small>
        <small>扩大 Winnowing 窗口 {s.adaptive ?? 0} 个函数 · 指纹截断 {s.truncated} 个函数 · 受限查询 {s.partial_queries ?? 0} / {s.queries}</small>
        {!!(s.ignored || s.failed || s.limited || s.truncated || s.adaptive || s.partial_queries) &&
          <p>覆盖不完整。{s.adaptive > 0 && "较长函数使用更大的窗口选取指纹，可能漏掉较短的对应片段。"}没有候选的函数仍需结合原文判断。</p>}
      </div>
  </div>;
}

function Code({location, text, side, proof}: {
  location: Location; text: string; side:"left"|"right"; proof: Verification|null;
}) {
  return <div>
    <b>{sides[location.side]} · {location.batch}</b>
    <code>{location.path} · L{location.start}–{location.end}</code>
    <pre tabIndex={0} aria-label={sides[location.side]+" 源码预览"}>{text.split(/\r\n?|\n/).map((line,i)=>{
      const number = location.start+i;
      return <span key={number} data-hit={proof?.ranges.some(range=>range[side][0]<=number && range[side][1]>=number)}>
        <i>{number}</i>{line}
      </span>;
    })}</pre>
    <details className="ev-more"><summary>文件 SHA-256</summary><code>{location.digest}</code></details>
  </div>;
}

function QueryResult({row,url,onCheck}: {row:Match;url:string;onCheck:CheckUpdate}) {
  const trace=useContext(StartHistory);
  const [rank, setRank] = useState<Ranking>();
  const [checked,record]=useState<Record<number,boolean>>({});
  const [active, setActive] = useState<{index:number; data:Preview}>();
  const [busy,setBusy] = useState("");
  const [error,setError] = useState("");
  const controller = useRef<AbortController | null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  async function view(index?: number) {
    const request = new AbortController();
    controller.current=request;
    setError("");
    setBusy(index===undefined ? "ranking" : String(index));
    try {
      if (index===undefined) {
        const scores=await api<Ranking>(url+"/rerank/"+row.id,{method:"POST",signal:request.signal});
        setRank(scores);
      } else {
        const data=await api<Preview>(url+"/preview/"+row.id+"/"+index,{signal:request.signal});
        if (request.signal.aborted) return;
        setActive({index,data});
        record(prev=>({...prev,[index]:!!data.verification}));
        onCheck(data);
      }
    } catch (e) { setError(apiErrorMessage(e,"无法读取候选，请刷新后重试。")); }
    finally {setBusy("");}
  }
  const order = row.candidates.map((candidate,index)=>({candidate,index}));
  if (rank) order.sort((a,b)=>rank.scores[b.index]-rank.scores[a.index] || a.index-b.index);
  const proof = active?.data.verification;
  return <article className={styles.box}>
    <div className={desk.row}><h4>{row.left.name} · A / {row.left.batch}</h4>
      {order.length > 0 && <button type="button" className="btn sm" disabled={!!busy} onClick={()=>rank ? setRank(undefined) : void view()}>
        {rank ? "恢复指纹排序" : busy==="ranking" ? "本地模型计算中" : "本地语义重排"}
      </button>}</div>
    <code>{row.left.path} · L{row.left.start}–{row.left.end}</code>
    <div className={styles.actions}><button type="button" className="btn sm" onClick={()=>trace(row.left)}>追踪 A 片段</button></div>
    {!!row.upstream && <small>有 {row.upstream} 个指纹也出现在 U，本次不参与排名，来源及许可需另行核实。</small>}
    {row.partial && <small>覆盖不完整。{row.issues.join(" · ")}</small>}
    {!order.length && <p>没有可核对的候选。请结合索引覆盖范围判断。</p>}
    {rank && <small>{rank.model} · 版本 {rank.revision} · 截断 {rank.truncated} 个函数，仅调整现有候选顺序。</small>}
    {order.map(({candidate:c,index})=><div className={styles.candidate} key={index} data-selected={active?.index===index}>
      <div><b>{c.right.name} · B / {c.right.batch}</b><code>{c.right.path} · L{c.right.start}–{c.right.end}</code>
        <small>共同指纹 {c.shared} · 排序分 {c.score.toFixed(3)}{rank && " · 语义分 "+rank.scores[index].toFixed(3)}
          {" · "}{active?.index===index ? (proof ? "已定位对应行" : "未核验出对应行") : (c.verification || checked[index]) ? "已定位对应行" : (c.checked || checked[index]!==undefined) ? "未核验出对应行" : "待核验"}</small>
      </div>
      <button type="button" className="btn sm" disabled={!!busy} aria-pressed={active?.index===index} onClick={()=>void view(index)}>
        {busy===String(index) ? "正在核验" : "预览并核验"}
      </button>
    </div>)}
    {error && <p role="alert">{error}</p>}
    {active && <section aria-label="原件核验" className={desk.stack}>
      <p>{proof ? proof.method+" · "+proof.matched_tokens+" 个对应词元" : "核验未定位到可靠对应，请人工检查。"}</p>
      {proof && <small>{proof.ranges.map(r=>"A 行 "+r.left.join("–")+" ↔ B 行 "+r.right.join("–")).join(" · ")}</small>}
      {active.data.truncated && <small>预览有截断，请结合原始文件复核。</small>}
      <div className={desk.windows}>
        <Code location={row.left} text={active.data.left} side="left" proof={proof || null}/>
        <Code location={row.candidates[active.index].right} text={active.data.right} side="right" proof={proof || null}/>
      </div>
      <div className={styles.actions}><button type="button" className="btn sm" onClick={()=>trace(row.candidates[active.index].right)}>追踪 B 片段</button></div>
      {proof && <AddMatch key={active.index} url={url} id={row.id} position={active.index}/>}
    </section>}
  </article>;
}

const filters = {
  all: "全部状态", verified: "已定位对应行", pending: "待核验", empty: "无候选",
};
const initialFilter = {q:"", status:"all" as keyof typeof filters};

function Results({url,onCheck}: {url:string;onCheck:CheckUpdate}) {
  const [draft, setDraft] = useState(initialFilter);
  const [filter, setFilter] = useState(initialFilter);
  const search = new URLSearchParams(filter).toString();
  return <div className={desk.stack}>
    <form className={styles.actions} aria-label="筛选跨批候选" onSubmit={e=>{
      e.preventDefault();
      setFilter({...draft, q:draft.q.trim()});
    }}>
      <label className={"field "+styles.fill}><span>批次、路径或函数名</span>
        <input type="search" maxLength={120} placeholder="搜索 A 或 B，例如 order.py" value={draft.q}
          onChange={e=>setDraft({...draft,q:e.target.value})}/>
      </label>
      <label className="field"><span>核验状态</span>
        <select value={draft.status} onChange={e=>setDraft({...draft,status:e.target.value as keyof typeof filters})}>
          {Object.entries(filters).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <button type="submit" className="button-secondary">筛选候选</button>
      <button type="button" className="btn sm" onClick={()=>{setDraft(initialFilter);setFilter(initialFilter);}}>清空筛选</button>
    </form>
    <small>当前范围 · {filters[filter.status]}{filter.q && " · "+filter.q}。待核验表示已有候选，核验尚未定位对应行。两种报告均覆盖所有查询。</small>
    <FilteredResults onCheck={onCheck} key={search} url={url} search={search} filtered={!!filter.q || filter.status!=="all"}/>
  </div>;
}

function FilteredResults({url,search,filtered,onCheck}: {url:string;search:string;filtered:boolean;onCheck:CheckUpdate}) {
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<Page>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(()=>{
    const controller = new AbortController();
    setError(""); setResult(undefined);
    api<Page>(url+"/results?offset="+offset+"&limit="+pageSize+"&"+search, {signal:controller.signal})
      .then(data=>{if (!controller.signal.aborted) setResult(data);})
      .catch(e=>{if(!controller.signal.aborted) setError(apiErrorMessage(e,"结果读取失败。"));});
    return ()=>controller.abort();
  },[url,offset,search,retry]);
  if (error) return <p role="alert">{error} <button type="button" className="btn sm" onClick={()=>setRetry(v=>v+1)}>重试</button></p>;
  if (!result) return <p role="status">正在读取结果…</p>;
  if (!result.total) return <p role="status">{filtered ? "没有符合条件的结果，请更改或清空筛选。" : "本次没有可展示的候选。请查看未处理文件和截断情况。"}</p>;
  return <div className={desk.stack}>
    <div className={desk.row}><h3>跨批候选 · {result.total} 项</h3>
      <div className={styles.actions}>
        <button type="button" className="btn sm" disabled={!offset} onClick={()=>setOffset(offset-pageSize)}>上一页</button>
        <span>第 {1+offset/pageSize} / {Math.ceil(result.total/pageSize)} 页</span>
        <button type="button" className="btn sm" disabled={offset+pageSize>=result.total} onClick={()=>setOffset(offset+pageSize)}>下一页</button>
      </div>
    </div>
    <small>指纹和语义分用于排列候选。预览时从本机保存的原件复核对应行并记录按需核验结果。复核结果不能单独证明源码来源或侵权。</small>
    {result.items.map(row=><QueryResult onCheck={onCheck} key={row.id} row={row} url={url}/>)}
  </div>;
}

function IndexManager({caseId}: {caseId:string}) {
  const [startPoint,setStartPoint]=useState<{index:string;revision:number;seed:Seed}>();
  const review=useReviewContext();
  const histories=useHistoryReview();
  const root = "/software-comparisons/cases/"+caseId+"/indexes";
  const [entries, setEntries] = useState<Summary[]>([]);
  const [selected, select] = useState("");
  const [name, setName] = useState("");
  const [consent, consentToStore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [tick, reload] = useState(0);
  const confirm = useConfirmation();
  const operation = useRef<AbortController | null>(null);
  const entry = entries.find(row=>String(row.id)===selected);
  const url = root+"/"+encodeURIComponent(selected);
  const running = entry && isRunning(entry);
  function update(row: Summary) {
    if(row.state==="collecting"){review?.reload();histories?.reload();}
    setEntries(prev=>[row,...prev.filter(e=>e.id!==row.id)]);
    select(String(row.id));
  }
  useEffect(()=>{
    const load = new AbortController();
    setBusy(true);
    setError("");
    api<Summary[]>(root,{signal:load.signal}).then(data=>{
      if (load.signal.aborted) return;
      setEntries(data);
      select(id=>data.some(row=>String(row.id)===id) ? id : String(data[0]?.id ?? ""));
    }).catch(e=>{if (!load.signal.aborted) setError(apiErrorMessage(e,"无法读取索引列表。"));})
      .finally(()=>{if(!load.signal.aborted) setBusy(false);});
    return ()=>{load.abort(); operation.current?.abort();};
  },[root,tick]);

  useEffect(()=>{
    if (!running || busy) return;
    const poll = new AbortController();
    const timer = setTimeout(()=>{
      api<Summary>(url,{signal:poll.signal}).then(data=>{
        if(!poll.signal.aborted) {update(data);setError("");}
      }).catch(e=>{if(!poll.signal.aborted) setError(apiErrorMessage(e,"进度读取失败，请刷新。"));});
    },900);
    return ()=>{clearTimeout(timer); poll.abort();};
  },[url,running,busy,entry]);

  async function act(task: Task) {
    const controller = new AbortController();
    operation.current=controller;
    setBusy(true);setError("");
    try {await task(controller.signal);}
    catch (e) {if(!controller.signal.aborted) setError(apiErrorMessage(e,"操作失败，请刷新后重试。"));}
    finally {setBusy(false);}
  }
  function control(action: string) {
    void act(async signal=>update(await api<Summary>(url+"/"+action,{method:"POST",signal})));
  }
  async function remove(batch?: Batch) {
    const pinned=[...(review?.items??[]),...(histories?.items??[])]
      .filter(r=>r.report.index_id===selected&&r.report.retained).map(r=>"#"+r.id);
    const kept=pinned.length ? "已选择独立留存的证据 "+pinned.slice(0,8).join("、")+(pinned.length>8?" 等 "+pinned.length+" 条":"")+"。" : "";
    if (!entry || !await confirm({
      title:batch ? "移除批次？" : "删除本机索引？",
      description:batch ? sides[batch.side]+" · "+batch.batch+" 会从本索引移除，需重新检索。" :
        "将删除「"+entry.name+"」内的源码、索引、演变追踪记录和检索结果。原目录或 ZIP 文件不受影响。"+kept+"本案区间及演变证据仍会保留。未独立留存的文件需另行提供原件。",
      tone:"destructive", confirmLabel:batch ? "确认移除" : "确认删除",
    })) return;
    void act(async signal=>{
      if(batch) {
        update(await api<Summary>(url+"/remove",{method:"POST",body:JSON.stringify({side:batch.side,batch:batch.batch}),signal}));
      } else {
        await api(url,{method:"DELETE",signal});
        const next = entries.filter(e=>e.id!==entry.id);
        review?.reload();histories?.reload();setEntries(next); select(String(next[0]?.id ?? ""));
      }
    });
  }
  function onCheck({stats,revision}: Parameters<CheckUpdate>[0]) {
    setEntries(prev=>prev.map(row=>row.id===selected && row.revision===revision && row.stats.on_demand<stats.on_demand ? {...row,stats} : row));
  }
  async function download() {
    await downloadApiFile(API_BASE+url+"/report","LexFlow-index-"+caseId+"-"+selected+".json");
  }
  const hasBoth = entry && ["A","B"].every(side=>entry.batches.some(b=>b.side===side && b.files>0));
  return <div className={desk.stack}>
    <div className={styles.actions}>
      <label className={"field "+styles.fill}><span>本案索引</span>
        <select disabled={busy} value={selected} onChange={e=>{select(e.target.value);setError("");consentToStore(false);}}>
          <option value="">新建索引</option>
          {entries.map(row=><option key={row.id} value={row.id}>{row.name} · {states[row.state]}</option>)}
        </select>
      </label>
      <button type="button" className="btn sm" disabled={busy} onClick={()=>reload(v=>v+1)}><RefreshCw/>刷新</button>
      {entry && <button type="button" className="btn sm" disabled={busy} onClick={()=>{select("");consentToStore(false);setError("");}}>新建索引</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {!entry ? <fieldset className={styles.box} disabled={busy}>
      <legend>新建本机索引</legend>
      <label className="field"><span>索引名称</span>
        <input placeholder="例如 结算模块迁移核查" value={name} maxLength={80} onChange={e=>setName(e.target.value)}/></label>
      <p>为了跨批检索和回看原文，工作台会将加入的源码、相对路径和指纹保存在本机，直到删除索引。请仅加入已获授权的材料。</p>
      <label className={desk.check}><input type="checkbox" checked={consent} onChange={e=>consentToStore(e.target.checked)}/>我同意在本机保存本案源码</label>
      <div><button type="button" disabled={busy || !name.trim() || !consent} className="button-primary" onClick={()=>void act(async signal=>{
        update(await api<Summary>(root,{method:"POST",signal,body:JSON.stringify({name:name.trim(),consent:true})}));
        consentToStore(false);setName("");
      })}>创建索引</button></div>
    </fieldset> : <>
      <div className={desk.row}><h3>{entry.name}</h3>
        <button type="button" className="btn quiet sm" disabled={busy||running} onClick={()=>void remove()}><Trash2/>删除索引</button>
      </div>
      <small>源码保存在本机。每个索引上限为 20,000 份文件、512 MiB、1,024 个批次。先分别加入 A、B，可另加共同上游过滤共享指纹。</small>
      {!running && <details open={entry.state!=="ready"} className="ev-more" key={selected}>
        <summary>追加或替换材料</summary>
        <ImportBatch entry={entry} url={url} update={update} act={act} disabled={busy}/>
      </details>}
      {!!entry.batches.length && <div className={styles.batches} aria-label="已加入的批次">
        {entry.batches.map(b=><div key={b.side+"/"+b.batch} className={styles.candidate}>
          <div><b>{sides[b.side]} · {b.batch}</b>
            <small>{b.files} 份文件 · 忽略 {b.origin.ignored || 0} 份{b.origin.commit && " · 提交 "+b.origin.commit}</small>
            {b.origin.sha256 && <small>SHA-256　{b.origin.sha256}</small>}
          </div>
          <button type="button" className="btn sm" aria-label={"移除"+sides[b.side]+"批次 "+b.batch} disabled={busy||running} onClick={()=>void remove(b)}>移除</button>
        </div>)}
      </div>}
      <Progress entry={entry}/>
      <div className={styles.actions}>
        {running ? <>
          <button type="button" className="button-secondary" disabled={busy||!!entry.control} onClick={()=>control("pause")}><Pause/>暂停检索</button>
          <button type="button" className="btn sm" disabled={busy||!!entry.control} onClick={()=>control("cancel")}>取消检索</button>
        </> : entry.state==="ready" ?
          <>
            <button className="button-secondary" type="button" disabled={busy} onClick={()=>void act(download)}><Download/>下载检索报告 JSON</button>
            {entry.stats.on_demand>0 && <button className="btn sm" type="button" disabled={busy}
              onClick={()=>void act(async()=>{await downloadApiFile(API_BASE+url+"/report?automatic=true","LexFlow-automatic-"+caseId+"-"+selected+".json");})}>
              仅下载初始自动报告</button>}
          </> :
          <button className="button-primary" type="button" disabled={!hasBoth||busy} onClick={()=>control("run")}>
            <Play/>{entry.state==="collecting" ? "开始全仓检索" : "继续检索"}
          </button>}
      </div>
      {entry.state==="ready" && <IndexCoverage key={"coverage-"+selected+"-"+tick} url={url}/>}
      {!running&&<Evolution key={"evolution-"+selected+"-"+entry.revision+"-"+tick} base={url} revision={entry.revision}
        seed={startPoint?.index===selected&&startPoint.revision===entry.revision?startPoint.seed:undefined}/>}
      {entry.state==="ready" && <StartHistory.Provider value={seed=>setStartPoint({index:selected,revision:entry.revision,seed:{...seed}})}>
        <Results onCheck={onCheck} key={selected+"-"+tick} url={url}/>
      </StartHistory.Provider>}
    </>}
  </div>;
}

export function RepositoryIndex({caseId}: {caseId:string}) {
  const [open,setOpen] = useState(false);
  useEffect(()=>{
    const p=new URLSearchParams(window.location.search);
    if(caseId && p.get("case")===caseId && (p.has("match")||p.has("history")))setOpen(true);
  },[caseId]);
  return <section className={"ev-stage "+styles.panel} aria-label="全仓检索">
    <div className={desk.row}>
      <div><h2>全仓检索</h2><small>跨目录查找移动和改写过的函数。打开后也可回看本案区间及演变证据。</small></div>
      <button type="button" className="button-secondary" aria-expanded={open} disabled={!caseId} onClick={()=>setOpen(!open)}>
        <Database/>{open ? "收起索引" : "管理本案索引"}
      </button>
    </div>
    {!caseId && <small>请先在上方选择关联案件。</small>}
    {caseId && open && <CaseReviews caseId={caseId}>
      <HistoryReviews caseId={caseId} key={caseId}><IndexManager caseId={caseId}/></HistoryReviews>
    </CaseReviews>}
  </section>;
}
