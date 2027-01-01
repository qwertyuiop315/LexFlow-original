"use client";

import { useEffect, useRef, useState, type CSSProperties, type DragEvent } from "react";
import Link from "next/link";
import { ArrowRight, Download, FileCode2, FileDown, GitCompare, Github, Search, Sparkles, Upload, X } from "lucide-react";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import { EvidenceCards, type Explanation } from "@/components/EvidenceCards";
import { EvidencePageHeader, EvidenceSteps, ProcessingStatus } from "@/components/EvidenceWorkspaceUI";
import { Pip } from "@/components/ui/Display";
import { ErrorState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import { ArchaeologyPanel, type Archaeology } from "./ArchaeologyPanel";
import { ArchitecturePanel, type Architecture } from "./ArchitecturePanel";
import { RefactoringPanel, type Refactoring } from "./RefactoringPanel";
import { SemanticPanel, VerificationKit, type Semantic } from "./SemanticPanel";
import { BenchmarkPanel } from "./BenchmarkPanel";
import { SoftwareTools } from "./SoftwareTools";
import { RepositoryIndex } from "./RepositoryIndex";
import { AdvancedPanel, type Advanced } from "./AdvancedPanel";
import { ExpressionReview, Logic, type Expression, type Professional } from "./Logic";
import { AttributionCounts, AttributionPanel, type Attribution, type Adjustment, type SourcePreviews } from "./Attribution";
import { AlignmentReview } from "./AlignmentReview";
import styles from "./desk.module.css";
import sheet from "./report.module.css";

type Adaptation = {kind: "if_consteval" | "explicit_object" | "type_default"; line: number};
type Compatibility = {
  engine?: string;
  counts: Record<"full" | "partial" | "tokens" | "none", number>;
  token_files: number;
  files: {
    path: string; language: string; parser: string | null;
    mode: "full" | "partial" | "tokens" | "none";
    reason: "syntax" | "disabled" | "unavailable" | null;
    features: string[]; declaration: {path: string; language: string; version: string} | null;
    adaptations?: Adaptation[]; version_note?: string | null;
    error_lines: number[]; functions: number; fingerprints: number;
  }[];
};

function compatibilityLines(role: string, data: Compatibility) {
  const { counts, files, token_files } = data;
  const adapted = files.filter(f => f.adaptations?.length).length;
  const warnings = files.filter(f => f.version_note).length;
  const kinds = {if_consteval: "C++23 常量求值分支", explicit_object: "C++23 显式对象参数", type_default: "Python 3.13 泛型默认值"};
  const modes = {full: "完整解析", partial: "部分函数可用", tokens: "仅词元", none: "无可用指纹"};
  const reasons = {syntax: "语法未识别", disabled: "隔离进程已降级", unavailable: "解析器不可用"};
  return [
    `${role} · 完整解析 ${counts.full}/${files.length} 个文件，部分解析 ${counts.partial}，仅词元 ${counts.tokens}，无可用指纹 ${counts.none}。提取到词元指纹 ${token_files}/${files.length} 个文件。` +
      (data.engine ? `兼容适配 ${adapted} 个文件，版本待核 ${warnings} 个文件。` : ""),
    ...files.map(file => {
      const config = file.declaration;
      const steps = file.adaptations ?? [];
      const changes = steps.slice(0, 8).map(a => `第 ${a.line} 行 ${kinds[a.kind]}`).join("、");
      return [file.path, file.language, modes[file.mode], file.parser && `解析器 ${file.parser}`,
        `${file.functions} 个已解析函数，${file.fingerprints} 个词元指纹`,
        changes && `兼容适配 ${changes}${steps.length > 8 ? `等 ${steps.length} 处` : ""}`,
        file.reason && reasons[file.reason],
        file.error_lines.length > 0 && `异常行 ${file.error_lines.join("、")}（最多列 8 行）`,
        config && `项目声明 ${config.language} ${config.version}（${config.path}）`,
        file.features.length > 0 && `语法线索 ${file.features.join("、")}`,
        file.version_note && `版本待核 · ${file.version_note}`,
      ].filter(Boolean).join(" ｜ ");
    }),
  ];
}

const compatibilityNote = "语法线索和项目声明仅供核对，完整解析不保证能编译运行。兼容适配在等长副本上核对语法结构，请回查标注行。部分解析只采用无异常的函数，词元仍按原始源码提取。";

function CompatibilityFiles({role, data}: {role:string; data:Compatibility}) {
  const [onlyReview, setOnlyReview] = useState(false);
  const [filter, setFilter] = useState("");
  const [summary, ...lines] = compatibilityLines(role, data);
  const filtered = lines.filter((line, index) => {
    const row = data.files[index];
    return (!onlyReview || row.reason || row.version_note || row.adaptations?.length) &&
      line.toLowerCase().includes(filter.trim().toLowerCase());
  });
  return <details className="ev-more"><summary>{summary}</summary>
    <div className="row">
      <input type="search" aria-label={`${role} 筛选源文件`} placeholder="文件名、语言或版本" value={filter} onChange={e=>setFilter(e.target.value)} />
      <label><input type="checkbox" checked={onlyReview} onChange={e=>setOnlyReview(e.target.checked)} /> 只看兼容适配、异常和版本待核项</label>
      <small>{filtered.length} / {data.files.length} 个文件</small>
    </div>
    {filtered.map((line,i)=><p key={i} style={{overflowWrap:"anywhere"}}>{line}</p>)}
  </details>;
}

type Profile = { compatibility?: Compatibility; repositories?:{url:string;commit:string;sha256:string}[]; name: string; sha256: string; files: number; lines: number; functions: number; fingerprints: number; capped: number; skipped?: string[];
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
  attribution?: Attribution;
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
type Result = { showAttribution?: boolean; attribution_preview?: SourcePreviews; combined?:Record<string,string>; report: Report; artifact_id: number | null; explanation: Explanation; status?: string; note?: string; decision?: string; review_id?: number; preview?: Partial<Record<"left"|"right", [number,string][]>>[] };
const OPTIONS = [
  { key: "advanced", title: "增强分析", brief: "控制流与数据流、开源基线、Git 谱系", note: "会多花一些本地计算时间。两侧都来自 GitHub 时，每侧最多再读取 100 条公开提交记录。" },
  { key: "professional", title: "逻辑依赖分析", brief: "常量差异、返回值切片与复核优先级", note: "同时启用思想与表达筛查、标识符归一化和双侧行范围定位。每份最多索引 20,000 个函数，分析 384 个依赖切片和 60,000 个表达窗口。" },
  { key: "alignment", title: "改写定位（试用）", brief: "C / Python · 查找被增删语句打断的片段", note: "自动包含逻辑依赖分析。仅在对应语句中计算保留词元，插入、改动和未覆盖部分另列。每侧最多 60,000 个词元，最多展示 32 对。" },
  { key: "attribution", title: "组件与上游归因", brief: "依赖版本、许可声明与三方源码定位", note: "识别 package-lock.json、pnpm-lock.yaml 和随包文件。提交上游可逐行核对，缺少上游时只列线索。归档保存组件、声明摘录和摘要。" },
  { key: "refactoring", title: "函数重构分析", brief: "改名、跨文件迁移与拆分合并", note: "本地静态分析，按双方分别计算函数体覆盖。每份最多索引 2,048 个函数，无需模型。" },
  { key: "architecture", title: "组件架构分析", brief: "组件对应、依赖变化与循环检测", note: "建议使用多文件 ZIP 或 GitHub 仓库。多仓项目可在每份 ZIP 中按 repos/仓库名/ 放置源码。仅分析已提交的文件。" },
  { key: "archaeology", title: "软件考古与演进", brief: "单侧画像、函数时间线与来源核查", note: "本地材料只分析快照。GitHub 来源每侧最多回看五个首父链版本和三个公开引用，双仓另核对各 100 条以内的提交谱系。" },
  { key: "semantic", title: "本地代码语义模型", brief: "跨语言函数检索", note: "本机 CPU 推理，每份取前 48 个符合条件的函数；同时启用函数重构分析时，按摘要抽取最多 96 个不同函数体。每函数最多 192 个词元，去除与上游函数体字节一致的样本，展示最多 8 对候选。" },
] as const;
type OptionKey = (typeof OPTIONS)[number]["key"];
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

function Relations({ groups }: { groups: EdgeGroup[] }) {
  return <div className={styles.relations}>{groups.map(group => <div key={group.group}>
    <strong>{group.group}　{group.count}</strong>
    {group.edges.map(([from, to], index) => <div className={styles.edge} key={index}><code>{from}</code><ArrowRight aria-label="指向" /><code>{to}</code></div>)}
  </div>)}</div>;
}

function Details({ data, profiles }: { data: Insights; profiles: Profile[] }) {
  return <div className={styles.stack}>
    <div className={styles.windows}>{data.coverage.map((value, index) => <div key={index}>
      <strong>{roles[index]} 指纹覆盖率　{percent(value)}</strong>
      {value !== null && <span className="meter" role="img" aria-label={`${roles[index]}覆盖率 ${percent(value)}`} style={{ "--w": `${value * 100}%` } as CSSProperties}><i /></span>}
      <small>分母是本侧扣除上游后的不同指纹数</small>
    </div>)}</div>
    <details className="ev-more"><summary>文件级匹配，展示 {data.files.length} 对</summary>
      {data.files.map((row, index) => <div className={styles.pair} key={index}><span>{row.left}<small>作品 A 覆盖 {percent(row.coverage_a)}</small></span><span>{row.right}<small>作品 B 覆盖 {percent(row.coverage_b)}</small></span><b>{row.exact ? "字节相同，" : ""}{row.shared} 个指纹</b></div>)}
    </details>
    <details className="ev-more"><summary>调用与模块关系</summary><div className={styles.stack}>
      <small>按调用方向展示，每组最多 12 条。上游组仅列三方共有的关系，未解析部分不参与展示。</small>
      <h4>函数调用</h4><Relations groups={data.calls} /><h4>跨文件依赖</h4><Relations groups={data.modules} />
    </div></details>
    {data.assets && <details className="ev-more"><summary>静态资源，剩余相同内容 {data.asset_count} 项</summary><div className={styles.stack}>
      <small>按 SHA-256 去重，上游可解释 {data.excluded_assets} 项。展示前 20 对，不计入代码相似度。</small>
      {profiles.map((profile, index) => <p key={index}>{roles[index]} 已检查 {Object.keys(profile.inventory?.resources || {}).length} 个资源，跳过 {profile.inventory?.skipped_resources || 0} 个</p>)}
      {data.assets.map(asset => <div className={styles.note} key={asset.sha256}><p>{asset.left} ↔ {asset.right}</p><code>{asset.sha256}</code></div>)}
    </div></details>}
    <details className="ev-more"><summary>依赖与许可线索，剩余共同依赖 {data.package_count} 项</summary><div className={styles.stack}>
      <p>上游可解释 {data.upstream_packages} 项。{data.common_packages.length ? `剩余示例：${data.common_packages.join("、")}` : "未识别到其他共同依赖。"}</p>
      <small>只核对依赖名称和声明位置，请另查具体版本、授权文本和分发条件。</small>
      {profiles.map((profile, index) => <div className={styles.note} key={index}>{inventoryLines(profile, index).map((line, pos) => <p key={pos}>{line}</p>)}</div>)}
    </div></details>
  </div>;
}

function Review({ result, caseId, refresh, tab }: { tab: number; result: Result; caseId: string; refresh: () => void }) {
  const [version, setVersion] = useState(result.explanation);
  const [note, setNote] = useState(result.note || "");
  const [fragmentIndex,setFragmentIndex]=useState(0);
  const [basis,setBasis]=useState('功能目标或算法思想');
  const [reason,setReason]=useState('');
  const expression = result.report.professional?.expression;
  const fragments = [...(expression?.pairs ?? []), ...(expression?.alignment?.pairs ?? [])];
  const fragment=fragments[fragmentIndex];
  function appendFinding(){
    const location=`${'edits' in fragment ? '近似对应 ' : ''}${fragment.left.join(':')}–${fragment.ends[0]} ↔ ${fragment.right.join(':')}–${fragment.ends[1]}`;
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
  if (tab !== 3 && tab !== 4) return null;
  return <div className={styles.stack}>
    {tab === 4 && <section className={styles.note}>
      <h3>案件交付包</h3>
      <p>包含 Word、PDF、Excel、技术数据、复核记录、离线复验包与摘要清单。已分析架构时附依赖图。{result.report.attribution && "含组件清单、引用索引与上游调整记录。"}</p>
      <button type="button" className="button-primary" disabled={!confirmed || busy} onClick={() => void act("delivery")}><FileDown />下载案件交付包</button>
      {!confirmed && <small>需要先关联案件，并在「证据复核」里采纳当前解释。</small>}
    </section>}
    {tab === 3 && <>
      <EvidenceCards report={version} action={id && <><button type="button" className="btn sm" disabled={busy} onClick={() => void act("ai")}><Sparkles />让模型建议复核顺序</button><small>模型只接收匿名标记</small></>} />
      {id ? <section className={sheet.review} aria-label="人工复核">
        <header><h3>人工复核</h3><span className={`chip ${confirmed ? "ok" : decision === "rejected" ? "" : "near"}`}>{confirmed ? "已采纳" : decision === "rejected" ? "已驳回" : "待复核"}</span></header>
        <small>采纳前请对照原件，核实来源、授权和排除范围。</small>
        {fragment && <details className="ev-more"><summary>按片段记录思想与表达</summary>
          <fieldset className={styles.stack} disabled={busy}>
            <label className="field"><span>对应片段</span><select value={fragmentIndex} onChange={event => setFragmentIndex(Number(event.target.value))}>
              {fragments.map((entry, index) => <option key={index} value={index}>{"edits" in entry ? "近似对应 " : ""}{entry.left.join(":")}–{entry.ends[0]} ↔ {entry.right.join(":")}–{entry.ends[1]}</option>)}
            </select></label>
            <label className="field"><span>判断依据</span><select value={basis} onChange={event => setBasis(event.target.value)}>
              {["功能目标或算法思想", "接口或标准约束", "共同来源或通用写法", "存在可替代的具体表达", "材料不足，待补证"].map(value => <option key={value}>{value}</option>)}
            </select></label>
            <label className="field"><span>片段理由</span><textarea placeholder="记录约束来源、可替代写法或需要补充的材料" value={reason} maxLength={1000} onChange={event => setReason(event.target.value)} />
              {reason.trim() && <small>请添加到复核意见或清空片段理由后再提交。</small>}</label>
            <button type="button" className="button-secondary" disabled={!reason.trim()} onClick={appendFinding}>添加到复核意见</button>
          </fieldset>
        </details>}
        <label className="field"><span>复核意见</span><textarea value={note} maxLength={4000} placeholder="填写复核意见或需补充的材料" disabled={busy} onChange={event => { setNote(event.target.value); setConfirmed(undefined); setDecision(undefined); setMessage(""); }} /></label>
        <div className="ev-side-acts">
          <button type="button" className="button-primary" disabled={busy || !!confirmed || !!reason.trim()} onClick={() => void act("confirmed")}>采纳当前解释</button>
          <button type="button" className="button-secondary" disabled={busy || decision === "rejected" || !!reason.trim()} onClick={() => void act("rejected")}>驳回解释</button>
          <button type="button" className="button-secondary" disabled={busy || !confirmed} onClick={() => void act("document")}>生成案件证据说明</button>
          {confirmed && <Link className="button-secondary" href={`/counsel?case=${caseId}&evidence=${id}`}>去写律师建议<ArrowRight /></Link>}
        </div>
      </section> : <p className={styles.note}>这次比较没有归档。先关联案件再比较，才能记录人工复核。</p>}
    </>}
    {(busy || message) && <p className={styles.message} role="status">{busy ? "处理中" : message}</p>}
  </div>;
}

function saveZip(value:string,name:string){
  downloadBlob(new Blob([Uint8Array.from(atob(value),c=>c.charCodeAt(0))],{type:'application/zip'}),name);
}

const CHAPTERS = ["综合结论", "代码与逻辑", "架构与来源", "证据复核", "报告交付"];

function Findings({ result, caseId, refresh, replace }: { result: Result; caseId: string; refresh: () => void; replace: (result: Result) => void }) {
  const { report, artifact_id } = result;
  const [tab, setTab] = useState(result.showAttribution ? 2 : 0);
  async function adjust(edit: Adjustment) {
    try {
      const current = await api<Result>(endpoint + "/cases/" + caseId + "/" + artifact_id + "/attribution", {
        method:"POST",body:JSON.stringify({...edit,expected_sha256:report.sha256})
      });
      replace({...current, showAttribution:true, preview:result.preview, combined:result.combined, attribution_preview:result.attribution_preview});
      refresh();
    } catch (reason) { throw new Error(apiErrorMessage(reason, "调整失败，请重新打开归档。")); }
  }
  const [active, setActive] = useState(0);
  const stage = useRef<HTMLElement>(null);
  const logic = report.professional;
  const alignment = logic?.expression?.alignment;
  const matched = !!alignment?.pairs.length;
  const { profiles, metrics } = report;
  function open(index: number) {
    setTab(index);
    requestAnimationFrame(() => { if (stage.current && stage.current.getBoundingClientRect().top < 0) stage.current.scrollIntoView({ block: "start" }); });
  }
  function jump(index: number) {
    setActive(index); setTab(1);
    requestAnimationFrame(() => document.getElementById("software-locations")?.scrollIntoView({ block: "start" }));
  }
  const pairs:Report['pairs'] = [...report.pairs,...(report.ir_pairs || []),...(report.lineage?.pairs || []),...(report.professional?.pairs || []),...(report.architecture?.pairs || []),...(report.refactoring?.pairs || []),...(report.semantic?.pairs || [])];
  const rangeOffset=pairs.length;
  pairs.push(...(logic?.expression?.pairs??[]));
  // 每一段对应位置在总表里的起点，和上面拼接的顺序一致
  const lineageAt = report.pairs.length + (report.ir_pairs?.length || 0);
  const logicAt = lineageAt + (report.lineage?.pairs.length || 0);
  const architectureAt = logicAt + (logic?.pairs.length || 0);
  const refactoringAt = architectureAt + (report.architecture?.pairs.length || 0);
  const semanticAt = refactoringAt + (report.refactoring?.pairs.length || 0);
  const from = (start: number) => result.preview ? (index: number) => jump(start + index) : undefined;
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
    ...(alignment?.pairs ?? []).map(pair => `近似对应 ${pair.left.join(':')}–${pair.ends[0]} ↔ ${pair.right.join(':')}–${pair.ends[1]} · 保留 ${pair.tokens} 词元 · ${pair.fingerprint}`),
    ...(report.lineage ? [report.lineage.conclusion,...report.lineage.rows.map(row=>`${row.label} ${percent(row.similarity)} · 剩余 ${row.remaining} · 上游扣除 ${row.excluded}`),report.lineage.limit] : []),
    ...result.explanation.cards.filter(c=>/^S(?:1[4-9]|2[0-6])$/.test(c.id)).map(c=>`${c.observation} ${c.support} ${c.limit}`),
    ...(report.advanced ? ["增强分析",...result.explanation.cards.filter(c=>/^S1[0-3]$/.test(c.id)).map(c=>`${c.observation} ${c.support} ${c.limit}`)] : []),
    ...differences, ...profiles.flatMap(inventoryLines), ...(report.insights ? [
      `A / B 指纹覆盖率 ${report.insights.coverage.map(percent).join(" / ")}`,
      `剩余共同依赖 ${report.insights.package_count} 项，上游解释 ${report.insights.upstream_packages} 项`,
      ...(report.insights.assets ? [`静态资源相同 ${report.insights.asset_count} 项，上游解释 ${report.insights.excluded_assets} 项`, ...report.insights.assets.map(asset=>`${asset.left} ↔ ${asset.right}  SHA-256 ${asset.sha256}`)] : []),
      ...report.insights.files.map(row=>`${row.left} ${percent(row.coverage_a)} ↔ ${row.right} ${percent(row.coverage_b)} · ${row.shared} 个指纹`),
      ...[report.insights.calls,report.insights.modules].flatMap((groups,index)=>groups.map(group=>`${index ? "模块" : "调用"} ${group.group} ${group.count} 项 · ${group.edges.map(edge=>edge.join(" → ")).join("、")}`))] : []),
    ...(report.structure || []).flatMap(row=>[`${row.label} ${percent(row.similarity)} · A ${row.left} · B ${row.right} · 上游扣除 ${row.excluded} · 剩余 ${row.remaining}`, ...row.samples]),
    ...(profiles.some(p => p.compatibility) ? [compatibilityNote] : []),
    ...profiles.flatMap((profile, index) => profile.compatibility ? compatibilityLines(roles[index], profile.compatibility) : []),
    ...profiles.flatMap((profile,index)=>(profile.skipped || []).map(path=>`${roles[index]} 未完成语法解析 ${path}`)),
    "", report.limits, ...profiles.map((item, index) => `${roles[index]} SHA-256  ${item.sha256}`), `报告 SHA-256  ${report.sha256}`];
  const findings = logic && !('error' in logic) ? logic : undefined;
  const confirmed = result.status === "confirmed";
  // 比例高低不直接对应结论：有剩余对应就是待复核，人工采纳后才变成已确认
  const pendingLines = report.attribution?.summary.remaining || 0;
  const tone: Tone = confirmed ? "ok" : metrics.remaining > 0 || pendingLines > 0 || matched ? "near" : "none";
  return <div className={sheet.report}>
    <aside className="ev-side" data-tone={tone} aria-label="比较结论">
      <h2>{matched ? "发现近似对应" : pendingLines ? "有共同源码待核" : metrics.remaining > 0 ? "有共同结构要复核" : report.attribution?.partial ? "组件归因覆盖不完整" : alignment?.partial ? "改写定位覆盖不完整" : "没有剩余对应"}</h2>
      <p className="ev-score"><b>{metrics.similarity === null ? "—" : (metrics.similarity * 100).toFixed(1)}{metrics.similarity !== null && <small>%</small>}</b><span>词元相似度，{profiles.length === 3 ? "已扣除上游" : "未提供上游"}</span></p>
      <dl className="ev-facts">{[["剩余指纹", metrics.remaining], ["相同文件", metrics.identical_files], ["同名函数", metrics.shared_functions], ["逻辑候选", findings?.matched ?? (logic ? "未完成" : "未启用")]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{typeof value === "number" ? value : <small>{value}</small>}</dd></div>)}</dl>
      <ul className={sheet.sources}>{profiles.map((profile, index) => <li key={index}><b>{["A", "B", "上游"][index]}</b><span>{profile.name}<small>{profile.files} 个文件，{profile.lines} 行</small></span></li>)}</ul>
      <p className="push">{artifact_id ? `已归档为证据 #${artifact_id}` : "未归档"}</p>
    </aside>

    <section ref={stage} className={`ev-stage ${sheet.stage}`} aria-label="技术比较报告">
      <Seg label="报告章节" className={sheet.nav} value={String(tab)} onChange={value => open(Number(value))} options={CHAPTERS.map((label, index) => ({ value: String(index), label }))} />

      {tab === 0 && <div className={styles.stack}>
        {result.combined && <p className="ban">多仓快照只有这次能下载，请在「架构与来源」里保存，供日后复验。</p>}
        <article className={sheet.lead}>
          <h3>检测发现</h3><p>{report.reading}</p>
          {findings && <ul>{findings.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
          {logic && "error" in logic && <p>{logic.error}</p>}
          <button type="button" className="btn sm" onClick={() => open(1)}>查看代码对应<ArrowRight /></button>
        </article>
        {report.attribution && <article className={sheet.lead}>
          <h3>组件与共同上游</h3>
          <AttributionCounts data={report.attribution}/>
          <p>{report.attribution.summary.unknown ? "未提供可核查的上游源码，来源待查。" : "仅扣除满足三方定位条件的连续源码行。"}行数与基础指纹分别统计。</p>
          <button type="button" className="btn sm" onClick={() => open(2)}>核对组件与来源<ArrowRight /></button>
        </article>}
        <article className={sheet.lead}>
          <h3>复核建议{findings && <span className="chip near">{findings.level}</span>}</h3><p>{report.advice}</p>
          {findings && <ul>{findings.cautions.map(note => <li key={note}>{note}</li>)}</ul>}
          <button type="button" className="btn sm" onClick={() => open(3)}>查看 {result.explanation.cards.length} 张证据卡<ArrowRight /></button>
        </article>
        <dl className="ev-facts"><div><dt>共同指纹</dt><dd>{metrics.shared}</dd></div><div><dt>上游可解释</dt><dd>{profiles.length === 3 ? metrics.excluded : <small>未提供上游</small>}</dd></div></dl>
        <details className="ev-more"><summary>检测方法与适用限制</summary><p>{report.limits}</p></details>
      </div>}

      {tab === 1 && <div className={styles.stack}>
        {alignment && <AlignmentReview data={alignment} previews={result.preview?.slice(pairs.length)} />}
        {pairs.length > 0 && <section className={styles.stack} id="software-locations" aria-label="对应位置">
          <div className={styles.row}><h3>对应位置</h3><small>{pairs.length} 处，词元、函数结构及来源复核样本</small></div>
          {result.preview?.[active] && <div className={styles.windows}>{(["left", "right"] as const).map((side, index) => <div key={side}>
            <strong>{roles[index]}　{pairs[active][side][0]}</strong>
            <pre>{result.preview?.[active]?.[side]?.map(([line, content]) => {
              const start = pairs[active][side][1];
              const end = pairs[active].ends?.[index] ?? start;
              return <span key={line} data-hit={line >= start && line <= end}><i>{line}</i>{content}</span>;
            }) ?? "当前材料没有可显示的源码片段。"}</pre>
          </div>)}</div>}
          <small>{result.preview ? "点一行切换上面的预览，蓝色是命中行，每行只显示前 300 个字符。" : "归档不保存源码，重新上传原件比较才能看到高亮片段。"}</small>
          <div className={styles.pairs}>{pairs.map((pair, index) => <button type="button" disabled={!result.preview} aria-pressed={!!result.preview && active === index} onClick={() => setActive(index)} key={`${pair.fingerprint}-${index}`} className={styles.pair}>
            <span>{pair.left.join(":")}</span><span>{pair.right.join(":")}</span><b title={pair.fingerprint}>{pair.kind || "词元"}</b>
          </button>)}</div>
        </section>}
        {logic?.expression && <ExpressionReview data={logic.expression} select={from(rangeOffset)} />}
        {logic && <Logic data={logic} select={from(logicAt)} />}
        {report.lineage && <section className={styles.stack} aria-label="代码同源性复核">
          <h3>代码同源性复核</h3><p>{report.lineage.conclusion}</p>
          <div className={styles.dimensions}>{report.lineage.rows.map(row => <div key={row.label}><h4>{row.label}</h4><strong>{percent(row.similarity)}</strong>
            <p>A {row.left}，B {row.right}，上游扣除 {row.excluded}，剩余 {row.remaining}</p></div>)}</div>
          <small>{report.lineage.limit} 函数和子树至少 12 个结构词元，抗编辑指纹按 12 词元、5 窗口抽取，定位至函数起始行。覆盖不全或任一侧无剩余样本时不计算比例。</small>
        </section>}
        {report.refactoring && <RefactoringPanel data={report.refactoring} select={from(refactoringAt)} />}
        {report.semantic && <SemanticPanel data={report.semantic} select={from(semanticAt)} />}
        {report.advanced && <AdvancedPanel value={report.advanced} />}
        {report.structure && <section className={styles.stack} aria-label="结构对应"><h3>结构对应</h3><div className={styles.dimensions}>{report.structure.map(row => <div key={row.label}>
          <h4>{row.label}</h4><strong>{percent(row.similarity)}</strong><p>A {row.left}，B {row.right}，扣除 {row.excluded}，剩余 {row.remaining}</p>
          {row.samples.length > 0 && <details className="ev-more"><summary>对应样本</summary>{row.samples.map((sample, index) => <p key={index}>{sample}</p>)}</details>}
        </div>)}</div></section>}
        {report.insights && <section className={styles.stack} aria-label="覆盖与依赖"><h3>覆盖与依赖</h3><Details data={report.insights} profiles={profiles} /></section>}
        {profiles.some(p => p.compatibility) && <section className={styles.stack} aria-label="语法兼容与解析覆盖">
          <h3>语法兼容与解析覆盖</h3>
          <small>{compatibilityNote}</small>
          {profiles.map((profile, index) => {
            if (!profile.compatibility) return null;
            return <CompatibilityFiles key={index} role={roles[index]} data={profile.compatibility} />;
          })}
        </section>}
        <section className={styles.stack} aria-label="材料与差异"><h3>材料与差异</h3>
          {sources.map((source, index) => { const github = profiles[index].github; return <p key={index}>{source}{github && <><br /><a className="lk" href={`${github.url}/commit/${github.commit}`} target="_blank" rel="noopener noreferrer">{github.url} · {github.ref} · {github.commit}</a></>}</p>; })}
          {differences.map(line => <p key={line}>{line}</p>)}
          {profiles.map((profile, index) => profile.skipped?.length ? <details className="ev-more" key={index}><summary>{roles[index]} 有 {profile.skipped.length} 个文件未完成语法解析，结构比例不适用</summary><p>{profile.skipped.join("、")}</p></details> : null)}
          <small>{report.limits}</small>
          <details className="ev-more"><summary>校验信息 SHA-256</summary><dl className="ev-dl">{[...profiles, report].map((item, index) => <div key={index}><dt>{index === profiles.length ? "报告" : roles[index]}</dt><dd><code>{item.sha256}</code></dd></div>)}</dl></details>
        </section>
      </div>}

      {tab === 2 && <div className={styles.stack}>
        <div className={styles.dimensions}>{profiles.map((profile, index) => <div key={index}><h4>{roles[index]}</h4><b>{profile.name}</b><p>{profile.files} 个文件，{profile.lines} 行</p>
          {(profile.repositories || (profile.github ? [profile.github] : [])).map(repo => <p key={repo.url}>{repo.url}<br /><code>{repo.commit}</code></p>)}
          {profile.repositories && (result.combined?.[index] ? <button type="button" className="btn sm" onClick={() => saveZip(result.combined![index], `repositories-${index}.zip`)}><Download />保存合并快照</button> : <small>请使用比较时另存的合并快照复验。</small>)}</div>)}</div>
        {report.attribution && <AttributionPanel data={report.attribution} preview={result.attribution_preview} reportHash={report.sha256} adjust={artifact_id && caseId ? adjust : undefined}/>}
        {!report.attribution && !report.architecture && !report.archaeology && <p className={styles.note}>比较时勾选「组件与上游归因」「组件架构分析」或「软件考古与演进」，这里会显示依赖和演进记录。</p>}
        {report.architecture && <ArchitecturePanel data={report.architecture} preview={from(architectureAt)} />}
        {report.archaeology && <ArchaeologyPanel data={report.archaeology} profiles={profiles} />}
      </div>}

      {tab === 4 && <div className={`${styles.stack} ${sheet.export}`}>
        <div className="ev-side-acts">
          <button type="button" className="button-secondary" onClick={() => downloadBlob(new Blob(["\uFEFF", text.join("\n")], { type: "text/plain;charset=utf-8" }), "技术比较报告.txt")}><Download />下载报告</button>
          <button type="button" className="button-secondary" onClick={() => downloadBlob(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }), "技术比较数据.json")}>导出 JSON</button>
          <VerificationKit report={report} />
        </div>
        <small>报告 SHA-256 <code>{report.sha256}</code><br />请通过独立渠道交付摘要和原件。复验包内含报告和脚本，不含原件或模型权重。</small>
      </div>}
      <Review tab={tab} result={result} caseId={caseId} refresh={refresh} />
    </section>
  </div>;
}

/** 一个来源：本地文件或 GitHub 链接。A、B 是两张大卡，上游是一条窄的。 */
function SourceSlot({ index, file, url, extra, busy, onFile, onUrl, onExtra, onError }: {
  index: number; file: File | null; url: string | null; extra?: string; busy: boolean;
  onFile: (file: File | null) => void; onUrl: (url: string | null) => void; onExtra: (value: string) => void; onError: (message: string) => void;
}) {
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const role = roles[index];
  const remote = url !== null;
  const upstream = index === 2;
  function drop(event: DragEvent) {
    event.preventDefault(); setDragging(false);
    if (busy) return;
    if (event.dataTransfer.files.length === 1) onFile(event.dataTransfer.files[0]);
    else onError("每个位置请选择一个文件，多文件请打包为 ZIP。");
  }
  return <section className={styles.slot} data-upstream={upstream} data-ready={Boolean(file || url?.trim())} aria-label={role}>
    <header><h2>{role}{upstream && <small>可选</small>}</h2>
      <Seg small label={`${role}来源`} value={remote ? "url" : "file"} onChange={value => { if ((value === "url") !== remote) onUrl(value === "url" ? "" : null); }}
        options={[{ value: "file", label: "本地文件", disabled: busy }, { value: "url", label: <><Github />GitHub</>, disabled: busy }]} /></header>
    {remote ? <div className={styles.remote}>
      <label className="field"><span>公开仓库或版本链接</span><input type="url" autoComplete="off" spellCheck={false} maxLength={400} aria-label={`${role} GitHub 链接`} placeholder="https://github.com/owner/repo" disabled={busy} value={url} onChange={event => onUrl(event.target.value)} />
        <small>支持仓库首页、/tree/ 分支或标签、/commit/ 提交号。私有项目请上传 ZIP，不要粘贴令牌。</small></label>
      {!upstream && url.trim() && <label className="field"><span>附加仓库</span><textarea aria-label={`${role}附加仓库`} placeholder="可选，每行一个，最多三个" disabled={busy} value={extra} onChange={event => onExtra(event.target.value)} /></label>}
    </div> : <div className={styles.pick}>
      <input ref={input} className="sr-only" tabIndex={-1} aria-label={`选择${role}`} type="file" disabled={busy} accept=".zip,.c,.cc,.cpp,.cxx,.h,.hh,.hpp,.rs,.py,.java,.go,.cs,.js,.jsx,.mjs,.ts,.tsx"
        onChange={event => { if (event.target.files?.[0]) onFile(event.target.files[0]); event.target.value = ""; }} />
      <button type="button" className="drop" data-tall={!upstream} data-dragging={dragging} disabled={busy} onClick={() => input.current?.click()}
        onDragOver={event => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={drop}>
        {file ? <FileCode2 /> : <Upload />}
        <span><strong>{file?.name || (upstream ? "添加公共模板或基础版本" : "选择或拖入源码、ZIP")}</strong><small>{file ? `${(file.size / 1024).toFixed(1)} KiB，点击更换` : upstream ? "其中已经出现的指纹会从结果里扣除" : "单个源文件限 512 KiB，ZIP 限 8 MiB"}</small></span>
      </button>
      {file && <button type="button" className={`x ${styles.remove}`} disabled={busy} aria-label={`移除${role}`} onClick={() => onFile(null)}><X /></button>}
    </div>}
  </section>;
}

export default function SoftwareComparisonPage() {
  const [files, setFiles] = useState<(File | null)[]>([null, null, null]);
  const [extra,setExtra]=useState(['','']);
  const linked = useRef<{caseId: string; evidence: string} | null>(null);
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
  const [options, setOptions] = useState<Partial<Record<OptionKey, boolean>>>({});
  const [busy, setBusy] = useState(false);
  const [comparing, setComparing] = useState(false);
  const output = useRef<HTMLDivElement>(null);
  // 开始比较或打开归档后，把结果带到眼前
  const shownId = result ? `${result.artifact_id}-${result.report.sha256}` : "";
  useEffect(() => { if (comparing || shownId) output.current?.scrollIntoView({ block: "start", behavior: "smooth" }); }, [comparing, shownId]);
  useEffect(() => {
    const controller = new AbortController();
    loadCaseOverviews(controller.signal).then(rows => {
      if (controller.signal.aborted) return;
      setCases(rows);
      const params = new URLSearchParams(window.location.search);
      const target = params.get("case"), evidence = params.get("evidence");
      if (target && (params.has("match") || params.has("history"))) {
        if (rows.some(row=>String(row.case.id)===target)) setCaseId(target);
        else setArchiveError("找不到所引案件，无法打开复核记录。");
        return;
      }
      if (!target || !evidence || !/^[1-9]\d*$/.test(evidence)) return;
      if (!rows.some(row => String(row.case.id) === target)) {
        setArchiveError("找不到所引案件，无法打开归档。");
        return;
      }
      linked.current = {caseId: target, evidence};
      setCaseId(target);
    }).catch(() => {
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
      if (controller.signal.aborted) return;
      setHistory(rows);
      const target = linked.current;
      if (target?.caseId !== caseId) return;
      const item = rows.find(row => String(row.artifact_id) === target.evidence);
      const show = (entry?: Result) => {
        if (controller.signal.aborted || target !== linked.current) return;
        linked.current = null;
        if (entry) setResult(entry);
        else setArchiveError("没有找到所引报告，或归档校验失败。");
      };
      if (item) show(item);
      else void api<Result[]>(`${endpoint}/cases/${caseId}?artifact_id=${target.evidence}`, {signal: controller.signal})
        .then(found => show(found.find(row => String(row.artifact_id) === target.evidence)))
        .catch(() => show());
    }).catch(() => { if (!controller.signal.aborted) setArchiveError("未能读取归档记录。"); });
    return () => controller.abort();
  }, [caseId, saved, revision]);

  function changeFile(index: number, file: File | null) {
    if (busy) return;
    setSearch(undefined);
    setResult(null);
    setError("");
    linked.current = null;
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
    fields.forEach((_, index) => appendSource(body, index));
    extra.forEach((text, index) => { if (urls[index]?.trim()) text.split(/\r?\n/).filter(line => line.trim()).forEach(line => body.append(fields[index] + "_more", line.trim())); });
    OPTIONS.forEach(({ key }) => { if (options[key]) body.append(key, "true"); });
    if (caseId) body.append("case_id", caseId);
    setBusy(true); setComparing(true); setError(""); setResult(null);
    try { setResult(await api<Result>(endpoint, { method: "POST", body })); }
    catch (reason) { setError(apiErrorMessage(reason, "比较失败，请检查材料或本机引擎。")); }
    finally { setBusy(false); setComparing(false); }
  }
  const paired = ready(0) && ready(1);
  return <div className={`ev ${styles.page}`} data-state={result ? "result" : comparing ? "running" : "idle"}>
    <EvidencePageHeader title="软件作品技术比较" ready status="本机静态分析，不执行源码"><EvidenceSteps state={comparing ? "running" : result ? "result" : "source"} hasSource={paired} /></EvidencePageHeader>
    {error && <ErrorState message={error} />}

    <section className={styles.slots} aria-label="比较材料">{roles.map((role, index) => <SourceSlot key={role} index={index} file={files[index]} url={urls[index]} extra={extra[index]} busy={busy}
      onFile={file => changeFile(index, file)} onUrl={url => changeUrl(index, url)} onError={setError}
      onExtra={value => { setExtra(extra.map((old, position) => position === index ? value : old)); setResult(null); setSearch(undefined); }} />)}</section>

    <section className={`ev-stage ${styles.setup}`} aria-label="分析设置">
      <div className={styles.options}>{OPTIONS.map(option => <div key={option.key}>
        <label><input type="checkbox" className="sw" checked={Boolean(options[option.key] || (option.key === "professional" && options.alignment))} disabled={busy || (option.key === "professional" && options.alignment)} onChange={event => { setOptions({ ...options, [option.key]: event.target.checked }); setResult(null); }} />
          <span><strong>{option.title}</strong><small>{option.brief}</small></span></label>
        <details className="ev-more"><summary>范围</summary><p>{option.note}</p></details>
      </div>)}</div>
      <div className={styles.go}>
        <label className="field"><span>关联案件</span><select disabled={busy} value={caseId} onChange={event => {
          linked.current = null; setCaseId(event.target.value); setHistory([]); setSearch(undefined); setResult(null); setError(""); setArchiveError("");
        }}><option value="">仅本次比较，不归档</option>{cases.map(row => <option key={row.case.id} value={row.case.id}>#{row.case.id} · {row.case.title}</option>)}</select></label>
        <div>
          {caseId && <button type="button" className="button-secondary" disabled={busy || !ready(0) || !!(urls[0] && extra[0].trim())} onClick={() => void lookup()}><Search />用 A 检索本案</button>}
          <button type="button" className="button-primary" disabled={busy || !paired} onClick={() => void compare()}><GitCompare />{busy ? "处理中" : caseId ? "比较并归档" : "开始比较"}</button>
        </div>
      </div>
      <small>{caseId ? "归档包含报告、路径、函数名、依赖名称和指纹摘要，请另行保管源码。检索只用作品 A，不新增归档。" : "支持 UTF-8 编码的 C、C++、Rust、Python、Java、Go、C#、JavaScript 和 TypeScript，最多分析 256 个源文件、合计 4 MiB。"}</small>
      {archiveError && <p className="ban">{archiveError}</p>}
      {search && <div className={styles.note} role="status"><h3>历史候选 {search.matches.length} 项</h3>
        {search.matches.map((item, index) => <p key={index}>#{item.artifact_id}　{item.name}　{item.exact ? "原件 SHA-256 相同" : `估计相似度 ${percent(item.score)}`}</p>)}
        <small>已核验 {search.scanned} 份归档，跳过 {search.invalid} 份异常记录。限最近 100 份，旧报告仅匹配文件哈希。指纹抽样估计未扣上游，请使用原件复比。</small>
      </div>}
    </section>

    <div ref={output} className={styles.output} aria-live="polite">
      {comparing && <ProcessingStatus active kind="ocr" label="正在比较两份源码" />}
      {result && <Findings replace={next => setResult(current => current?.report.sha256 === result.report.sha256 && current?.artifact_id === next.artifact_id ? next : current)} key={`${result.report.sha256}-${result.review_id}-${!!result.preview}`} result={result} caseId={caseId} refresh={() => setRevision(value => value + 1)} />}
    </div>

    {history.length > 0 && <section className="ev-records" aria-label="案件归档"><header><h2>案件归档<small>{history.length}</small></h2></header>
      <div className="ev-record-list">{history.map(item => <button type="button" key={item.artifact_id} className="ev-record" disabled={busy} aria-pressed={result?.artifact_id === item.artifact_id} onClick={() => { linked.current = null; setResult(item); setError(""); }}>
        <Pip tone={item.status === "confirmed" ? "ok" : item.decision === "rejected" ? "none" : "near"} /><strong>{item.report.profiles.slice(0, 2).map(profile => profile.name).join(" / ")}</strong>
        <em>{item.status === "confirmed" ? "已采纳" : item.decision === "rejected" ? "已驳回" : "待复核"}，词元相似度 {percent(item.report.metrics.similarity)}</em><small>证据 #{item.artifact_id}</small>
      </button>)}</div></section>}
    <RepositoryIndex caseId={caseId} key={caseId} />
    <SoftwareTools cases={cases} />
    <details className={`ev-stage ev-more ${styles.bench}`}><summary>检测引擎评测</summary><BenchmarkPanel /></details>
  </div>;
}
