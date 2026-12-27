"use client";

import { useEffect, useRef, useState } from "react";
import { Braces, Download, FileText, Fingerprint, History, Image as ImageIcon, RefreshCw, Square, Upload } from "lucide-react";
import { loadCaseOverviews } from "@/lib/case-overviews";
import {
  api,
  apiErrorMessage,
  API_BASE,
  apiAccessHeaders,
  type CaseOverview,
} from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
import { EvidenceDrop, EvidencePageHeader, EvidenceSteps, FileDropOverlay, useFileDrop } from "@/components/EvidenceWorkspaceUI";
import { Trio } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import CaseReview from "./CaseReview";
import RemotePanel, { type Plan } from "./RemotePanel";
import DocumentFindings from "./DocumentFindings";
import Findings, { type Report } from "./Findings";
import styles from "./origin.module.css";

const base = "/v1/ai-origin";
type Job = { id: string; state: string };
type Row = {
  id: string;
  filename: string;
  kind: "video" | "image" | "audio";
  created: string;
};
const modes = ["上传媒体", "引用检测记录", "文本与代码"] as const;
/** 声明由 AI 生成算命中，凭证异常和模型分歧要复核，没检出不等于人工创作，所以不给颜色。 */
function verdictTone(report: Report): Tone {
  if (report.level === "declared") return "miss";
  return ["invalid", "heuristic", "history"].includes(report.level || "") || report.coverage?.conflicts.length ? "near" : "none";
}
const checks = [
  [
    ["来源凭证", "文件里有没有 C2PA 凭证，签名能不能通过验证"],
    ["元数据", "工具名、模型名和其他生成标记"],
    ["原件摘要", "核验结果和原件的 SHA-256 逐一对应"],
  ],
  [
    ["来源凭证与元数据", "对原检测的那份原件重新核对"],
    ["模型分数", "直接引用已完成的结果，不重新推理"],
    ["分歧位置", "高低分冲突的地方可以跳转回看"],
  ],
  [
    ["逐段定位", "中文按自然行，源码按函数，都带行号"],
    ["实验分数", "中文、Python 和 C 有分数，其他语言只做规则检查"],
    ["拒判原因", "太短或分数在中间区间的，不下判断"],
  ],
];
const kinds = { video: "视频", audio: "音频", image: "图片" };
async function readBlob(
  id: string,
  endpoint: string,
  scope: string,
  signal?: AbortSignal,
) {
  const response = await fetch(
    `${API_BASE}${base}/runs/${id}/${endpoint}${scope}`,
    { headers: apiAccessHeaders(), cache: "no-store", signal },
  );
  if (!response.ok) throw Error("读取失败，请检查原件完整性和记录权限。");
  return response.blob();
}

export default function OriginPage() {
  const [cases, setCases] = useState<CaseOverview[]>([]);
  const [caseId, setCaseId] = useState("");
  const scope = caseId ? `?case_id=${caseId}` : "";
  useEffect(() => {
    const ctrl = new AbortController();
    loadCaseOverviews(ctrl.signal)
      .then(setCases)
      .catch(() => {});
    return () => ctrl.abort();
  }, []);
  const [availability, setAvailability] = useState("正在检查本地引擎");
  const [combined, setCombined] = useState<{ job: string; sha: string }>();
  const [locked, lock] = useState(false);
  const [generation, changeFile] = useState(0);
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState("");
  const [message, setMessage] = useState("");
  const [job, setJob] = useState<Job>();
  const [sending, setSending] = useState(false);
  const [report, setReport] = useState<Report>();
  const [mode, setMode] = useState(0);
  const linked = mode === 1,
    writing = mode === 2;
  const [draft, setDraft] = useState("");
  const [docsReady, setDocsReady] = useState(false);
  const [records, setRecords] = useState<Row[]>([]);
  const [recordId, setRecordId] = useState("");
  const [notice, setNotice] = useState("");
  const player = useRef<HTMLMediaElement | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const stop = useRef<number | undefined>(undefined);
  const kind = linked ? report?.kind : file?.type.split("/")[0];
  function clear() {
    setReport(undefined);
    setPreview("");
    changeFile((n) => n + 1);
    setFile(undefined);
    setDraft("");
    setRecordId("");
    setMessage("");
    stop.current = undefined;
  }
  useEffect(() => {
    if (!linked) return;
    const ctrl = new AbortController();
    setRecords([]);
    setNotice("正在读取检测记录");
    api<Row[]>(base + "/records" + scope, { signal: ctrl.signal })
      .then((rows) => {
        if (!ctrl.signal.aborted) {
          setRecords(rows);
          setNotice(
            rows.length
              ? ""
              : caseId
                ? "该案件暂无已归档的媒体检测。"
                : "暂无已完成的媒体检测记录。",
          );
        }
      })
      .catch((e) => {
        if (!ctrl.signal.aborted)
          setNotice(apiErrorMessage(e, "本地记录暂不可用"));
      });
    return () => ctrl.abort();
  }, [linked, scope, caseId]);
  useEffect(() => {
    if (!report?.record) return;
    const ctrl = new AbortController();
    let url = "";
    readBlob(report.run_id, "original", scope, ctrl.signal)
      .then((blob) => {
        if (!ctrl.signal.aborted) {
          url = URL.createObjectURL(blob);
          setPreview(url);
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted)
          setMessage("原件无法读取，请核对摘要及权限。");
      });
    return () => {
      ctrl.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [report, scope]);
  function seek(p: { start: number; end?: number }) {
    const el = player.current;
    if (!el || !el.readyState) {
      setMessage("请等待原件加载或检查浏览器是否支持该编码。");
      return;
    }
    el.pause();
    el.currentTime = p.start;
    stop.current = p.end;
    el.scrollIntoView({ block: "nearest" });
    setMessage(`已定位至 ${p.start.toFixed(4)} 秒`);
    if (p.end !== undefined)
      void el.play().catch(() => setMessage("已定位，请点击播放。"));
  }
  function stopAtEnd(el: HTMLMediaElement) {
    if (stop.current === undefined || el.currentTime < stop.current) return;
    el.pause();
    stop.current = undefined;
  }
  async function save(
    format: "report" | "results" | "combined" | "combined-report",
  ) {
    if (!report) return;
    try {
      downloadBlob(
        await readBlob(report.run_id, format, scope),
        `origin-${report.source_sha256.slice(0, 12)}${format.startsWith("combined") ? "-v2" : ""}.${format.endsWith("report") ? "html" : "json"}`,
      );
    } catch {
      setMessage("导出失败，请重新核验记录。");
    }
  }
  const busy = sending || !!job;
  function check() {
    api<{ available: boolean; documents?: boolean; reason?: string }>(
      base + "/capabilities",
    )
      .then((c) => {
        setDocsReady(!!c.documents);
        return setAvailability(
          c.available ? "" : c.reason || "AICheck 未安装或校验失败",
        );
      })
      .catch((e) => setAvailability(apiErrorMessage(e, "无法连接本地服务")));
  }
  useEffect(check, []);
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  useEffect(() => {
    if (!job) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll(id: string) {
      const path = base + "/runs/" + id;
      try {
        const current = await api<Job>(path + scope);
        if (stopped) return;
        if (["queued", "running"].includes(current.state)) {
          setMessage(
            current.state === "queued" ? "排队中" : "正在核验",
          );
          timer = setTimeout(() => poll(id), 650);
          return;
        }
        if (["completed", "partial"].includes(current.state)) {
          const result = await api<Report>(path + "/results" + scope);
          if (stopped) return;
          setReport(result);
          setMessage("");
        } else
          setMessage(
            current.state === "cancelled"
              ? "任务已取消"
              : "核验失败，请检查原件和本地引擎后重试。",
          );
      } catch (e) {
        if (!stopped) setMessage(apiErrorMessage(e, "任务查询失败"));
      }
      if (!stopped) setJob(undefined);
    }
    void poll(job.id);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [job, scope]);
  async function analyze(plan?: Plan) {
    if ((linked ? !recordId : !file) || busy) return false;
    setSending(true);
    if (linked) setPreview("");
    setReport(undefined);
    setMessage("正在登记原件");
    try {
      const material = plan
        ? { id: plan.material_id }
        : linked
          ? null
          : await api<{ id: string }>(
              base +
                "/materials" +
                scope +
                (writing ? (scope ? "&" : "?") + "document=1" : ""),
              {
                method: "POST",
                body: file,
              },
            );
      setJob(
        await api<Job>(base + "/runs" + scope, {
          method: "POST",
          body: JSON.stringify({
            approved_preview: plan?.id,
            material_id: material?.id,
            filename: writing ? file?.name : undefined,
            record_id: linked ? recordId : undefined,
            operation_id: crypto.randomUUID(),
          }),
        }),
      );
      return true;
    } catch (e) {
      setMessage(apiErrorMessage(e, "无法启动核验"));
      return false;
    } finally {
      setSending(false);
    }
  }
  function pickMedia(f?: File) {
    if (!f || busy || locked) return;
    const type = f.type.split("/")[0];
    if (!(type in kinds)) {
      setMessage("只支持图片、视频和音频原件。");
      return;
    }
    const max = type === "video" ? 200 : type === "audio" ? 50 : 16;
    clear();
    if (f.size > max * 1048576) {
      setMessage(`文件超过 ${max} MiB`);
      return;
    }
    setFile(f);
  }
  function pickDocument(f?: File) {
    if (!f || busy || locked) return;
    clear();
    if (f.size > 524288) {
      setMessage("文件超过 512 KiB");
      return;
    }
    setFile(f);
  }
  function write(value: string) {
    changeFile((n) => n + 1);
    setDraft(value);
    setFile(value.trim() ? new File([value], "粘贴正文.txt", { type: "text/plain" }) : undefined);
    setReport(undefined);
    setMessage("");
  }
  const drop = useFileDrop(writing ? pickDocument : pickMedia, busy || locked || linked);
  const engineReady = writing ? docsReady : !availability;
  const ready = engineReady && (linked ? !!recordId : !!file);
  const state = busy ? "running" : report ? "result" : "source";

  return <div className={`ev ${styles.page}`} data-state={report ? "result" : busy ? "running" : "idle"}>
    <EvidencePageHeader title="AI 生成来源分析" ready={engineReady} status={engineReady ? "引擎就绪" : availability === "正在检查本地引擎" ? availability : "引擎未启用"}>
      <EvidenceSteps state={state} hasSource={linked ? !!recordId : !!file} />
    </EvidencePageHeader>

    <div className={styles.board}>
      <section className={`ev-stage ${styles.intake}`} aria-label="核验材料" {...drop.handlers}>
        <FileDropOverlay visible={drop.dragging} />
        <Seg className={styles.modes} label="材料类型" value={String(mode)} onChange={(value) => { if (!busy && !locked && Number(value) !== mode) { clear(); setMode(Number(value)); } }}
          options={modes.map((label, i) => ({ value: String(i), label, disabled: busy || locked }))} />
        {cases.length > 0 && <label className="field"><span>核验范围</span>
          <select disabled={busy || locked} value={caseId} onChange={(e) => { setCaseId(e.target.value); clear(); }}>
            <option value="">独立核验，不归入案件</option>
            {cases.map(({ case: c }) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </label>}

        {writing ? <>
          <input ref={picker} type="file" className="sr-only" tabIndex={-1} aria-label="上传文本或源码" disabled={busy || locked}
            accept=".txt,.md,.py,.js,.jsx,.ts,.tsx,.java,.cs,.c,.cc,.cpp,.go,.rs" onChange={(e) => { pickDocument(e.target.files?.[0]); e.target.value = ""; }} />
          <label className="field"><span>中文正文</span>
            <textarea className={styles.draft} disabled={busy || locked} rows={7} value={draft} placeholder="粘贴正文，每个非空自然行算一段" onChange={(e) => write(e.target.value)} />
          </label>
          <button type="button" className="drop" data-dragging={drop.dragging} disabled={busy || locked} onClick={() => picker.current?.click()}>
            {file && !draft ? <FileText /> : <Braces />}
            <span><strong>{file && !draft ? file.name : "上传文本或源码"}</strong><small>TXT、Markdown 或九种语言的源码，UTF-8，512 KiB 以内</small></span>
          </button>
        </> : linked ? <label className="field"><span>已完成的检测</span>
          <select aria-label="检测记录" disabled={busy || locked} value={recordId} onChange={(e) => { clear(); setRecordId(e.target.value); }}>
            <option value="">选择检测记录</option>
            {records.map((r) => <option key={r.id} value={r.id}>{kinds[r.kind]} · {r.filename} · {new Date(r.created).toLocaleString("zh-CN")}</option>)}
          </select>
          <small>{notice || "引用保留原件和已完成的分数，无需重新推理。"}</small>
        </label> : <>
          <input ref={picker} type="file" className="sr-only" tabIndex={-1} aria-label="选择媒体" disabled={busy || locked}
            accept="image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,.wav" onChange={(e) => { pickMedia(e.target.files?.[0]); e.target.value = ""; }} />
          {file ? <button type="button" className="drop" disabled={busy || locked} onClick={() => picker.current?.click()}>
            <ImageIcon /><span><strong>{file.name}</strong><small>{file.size < 1048576 ? `${(file.size / 1024).toFixed(1)} KiB` : `${(file.size / 1048576).toFixed(1)} MiB`}，点击更换</small></span>
          </button> : <EvidenceDrop title="选择媒体原件" dragging={drop.dragging} disabled={busy || locked} onPick={() => picker.current?.click()} art={<Fingerprint className={styles.art} strokeWidth={0.9} />}
            hint={<>PNG、JPEG、WebP 最大 16 MiB<br />MP4、WebM 最大 200 MiB，MP3、WAV 最大 50 MiB</>} />}
        </>}

        {/* eslint-disable-next-line @next/next/no-img-element */}
        {preview && kind === "image" && <img className={styles.preview} src={preview} alt="待核验原图" />}
        {preview && kind === "video" && <video className={styles.preview} ref={(el) => { player.current = el; }} controls src={preview} preload="metadata" onTimeUpdate={(e) => stopAtEnd(e.currentTarget)} />}
        {preview && kind === "audio" && <audio className={styles.preview} ref={(el) => { player.current = el; }} controls src={preview} onTimeUpdate={(e) => stopAtEnd(e.currentTarget)} />}

        {writing && file && docsReady && /\.(txt|md)$/i.test(file.name) && <RemotePanel key={generation} file={file} scope={scope} busy={busy} run={report?.run_id}
          approve={analyze} save={save} lock={lock} onCombined={setCombined} />}

        {!engineReady && availability !== "正在检查本地引擎" && <div className="ban" role="status">
          <span className="flex-1">{writing ? "文本分析未启用或服务不可用" : availability}</span>
          <button type="button" className="btn sm" onClick={check}><RefreshCw />重新检查</button>
        </div>}
        {message && !busy && <p className="ban" role="status">{message}</p>}
        <div className={styles.go}>
          <button type="button" className="button-primary" disabled={locked || busy || !ready} onClick={() => void analyze()}><Fingerprint />开始核验</button>
          <small>{writing ? "默认只在本机处理，外发片段需要单独授权。" : "只在本机处理，不外发。"}</small>
        </div>
      </section>

      <div className={styles.output} aria-live="polite">
        {busy ? <section className="ev-side ev-run" aria-label="核验进度">
          <div className="ev-run-top"><Trio small /><strong role="status">{message || "正在核验"}</strong></div>
          <div className="ev-wait" role="progressbar" aria-label="正在核验"><i className="free" /></div>
          {job && <button type="button" className="btn push" onClick={() => api(base + "/runs/" + job.id + "/cancel" + scope, { method: "POST" }).catch(() => setMessage("取消失败，请重试"))}><Square />取消任务</button>}
        </section> : report ? <>
          <aside key={report.run_id} className={`ev-side ${styles.verdict}`} data-tone={verdictTone(report)} aria-label="核验结论">
            <h2>{report.card.observation}</h2>
            <p>{report.card.support}</p>
            <p>{report.card.limit}</p>
            <div className="ev-side-acts">
              <button type="button" className="btn" onClick={() => void save("report")}><Download />导出报告</button>
              <button type="button" className="btn quiet" onClick={() => void save("results")}>导出 JSON</button>
            </div>
          </aside>
          {report.document && file ? <DocumentFindings key={report.run_id} report={report} doc={report.document} file={file} /> : <Findings report={report} seek={seek} />}
        </> : <section className={`ev-side ${styles.guide}`} aria-label="核验内容">
          {linked ? <History aria-hidden="true" strokeWidth={1.3} /> : writing ? <Braces aria-hidden="true" strokeWidth={1.3} /> : <Upload aria-hidden="true" strokeWidth={1.3} />}
          <h2>会核对什么</h2>
          <dl>{checks[mode].map(([name, text]) => <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}</dl>
          <p>生成线索不能确定 AI 创作比例，也不能证明是人工创作。</p>
        </section>}
      </div>
    </div>

    {caseId ? <CaseReview key={caseId} caseId={caseId} report={report} combined={combined} />
      : report && <p className={styles.quiet}>独立核验不归档。需要复核或引用时，请先选择案件再核验。</p>}
  </div>;
}
