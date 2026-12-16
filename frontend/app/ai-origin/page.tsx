"use client";

import { useEffect, useState, useRef } from "react";
import { Download, FileSearch, ImagePlus, ShieldCheck } from "lucide-react";
import { loadCaseOverviews } from "@/lib/case-overviews";
import {
  api,
  apiErrorMessage,
  API_BASE,
  apiAccessHeaders,
  type CaseOverview,
} from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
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
  const [availability, setAvailability] = useState("正在检查本地引擎…");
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
    setNotice("正在读取检测记录…");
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
            current.state === "queued" ? "任务排队中…" : "正在核验来源声明…",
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
    setMessage("正在登记原件…");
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
  return (
    <main className="content-matters">
      <header className="matter-heading">
        <div>
          <h1>AI 生成来源分析</h1>
          <p className="matter-meta">
            核对媒体来源，定位中文段落和源码函数中的生成线索。
          </p>
        </div>
        <span className={styles.badge}>
          <ShieldCheck size={17} />
          {writing ? "默认本地 · 外发需授权" : "仅限本机 · 不外发"}
        </span>
      </header>
      <div className={styles.grid}>
        <section className={styles.panel}>
          <h2>核验材料</h2>
          <div className={styles.tabs}>
            {["上传媒体", "引用检测记录", "文本与代码"].map((label, i) => (
              <button
                key={label}
                disabled={busy || locked}
                aria-pressed={mode === i}
                onClick={() => {
                  if (mode !== i) {
                    clear();
                    setMode(i);
                  }
                }}
              >
                {label}
              </button>
            ))}
          </div>
          {cases.length > 0 && (
            <label className={styles.scope}>
              核验范围
              <select
                disabled={busy || locked}
                value={caseId}
                onChange={(e) => {
                  setCaseId(e.target.value);
                  clear();
                }}
              >
                <option value="">独立核验</option>
                {cases.map(({ case: c }) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {writing ? (
            <>
              <label className={styles.scope}>
                上传文本或源码
                <input
                  type="file"
                  disabled={busy || locked}
                  accept=".txt,.md,.py,.js,.jsx,.ts,.tsx,.java,.cs,.c,.cc,.cpp,.go,.rs"
                  onChange={(e) => {
                    const next = e.target.files?.[0];
                    e.target.value = "";
                    if (!next) return;
                    clear();
                    if (next.size > 524288) {
                      setMessage("文件超过 512 KiB");
                      return;
                    }
                    setFile(next);
                  }}
                />
              </label>
              <label className={styles.scope}>
                或粘贴中文正文
                <textarea
                  disabled={busy || locked}
                  rows={7}
                  value={draft}
                  placeholder="每个非空自然行作为一个段落"
                  onChange={(e) => {
                    const value = e.target.value;
                    changeFile((n) => n + 1);
                    setDraft(value);
                    setFile(
                      value.trim()
                        ? new File([value], "粘贴正文.txt", {
                            type: "text/plain",
                          })
                        : undefined,
                    );
                    setReport(undefined);
                    setMessage("");
                  }}
                />
              </label>
              <p>{file?.name || "UTF-8 · 单个文件 · 512 KiB 以内"}</p>
              <small>
                支持 TXT、Markdown 和九种语言的源码。中文、Python、C
                提供实验分数。其余语言仅做规则检查与函数定位。
              </small>
            </>
          ) : linked ? (
            <label className={styles.scope}>
              已完成的检测
              <select
                aria-label="检测记录"
                disabled={busy || locked}
                value={recordId}
                onChange={(e) => {
                  clear();
                  setRecordId(e.target.value);
                }}
              >
                <option value="">选择检测记录</option>
                {records.map((r) => (
                  <option key={r.id} value={r.id}>
                    {kinds[r.kind]} · {r.filename} ·{" "}
                    {new Date(r.created).toLocaleString()}
                  </option>
                ))}
              </select>
              <small>
                {notice || "引用保留原件和已完成的分数，无需重新推理。"}
              </small>
            </label>
          ) : (
            <label className={styles.input}>
              <input
                disabled={busy || locked}
                aria-label="选择媒体"
                type="file"
                accept="image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,.wav"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = "";
                  if (!f) return;
                  const max = f.type.startsWith("video")
                    ? 200
                    : f.type.startsWith("audio")
                      ? 50
                      : 16;
                  clear();
                  if (f.size > max * 1048576) {
                    setMessage(`文件超过 ${max} MiB`);
                    return;
                  }
                  setFile(f);
                }}
              />
              {file && preview && kind === "image" ? (
                <span
                  className={styles.preview}
                  style={{ backgroundImage: `url(${preview})` }}
                />
              ) : (
                <ImagePlus size={30} />
              )}
              <strong>{file?.name || "选择或拖入媒体原件"}</strong>
              <small>
                {file ? (
                  `${(file.size / 1024).toFixed(1)} KiB · 点击更换`
                ) : (
                  <>
                    PNG、JPEG、WebP · 16 MiB
                    <br />
                    MP4、WebM · 200 MiB
                    <br />
                    MP3、WAV · 50 MiB
                  </>
                )}
              </small>
            </label>
          )}
          {preview && linked && kind === "image" && (
            <div
              className={styles.preview}
              style={{ backgroundImage: `url(${preview})` }}
            />
          )}
          {preview && kind === "video" && (
            <video
              ref={(el) => {
                player.current = el;
              }}
              controls
              src={preview}
              preload="metadata"
            />
          )}
          {preview && kind === "audio" && (
            <audio
              ref={(el) => {
                player.current = el;
              }}
              controls
              src={preview}
              onTimeUpdate={(e) => {
                if (
                  stop.current !== undefined &&
                  e.currentTarget.currentTime >= stop.current
                ) {
                  e.currentTarget.pause();
                  stop.current = undefined;
                }
              }}
            />
          )}
          {writing && file && docsReady && /\.(txt|md)$/i.test(file.name) && (
            <RemotePanel
              key={generation}
              file={file}
              scope={scope}
              busy={busy}
              run={report?.run_id}
              approve={analyze}
              save={save}
              lock={lock}
              onCombined={setCombined}
            />
          )}
          {(writing ? !docsReady : !!availability) && (
            <p role="status">
              {writing ? "文本分析未启用或服务不可用" : availability}{" "}
              <button className="button-secondary" onClick={check}>
                重新检查
              </button>
            </p>
          )}
          <div className={styles.row}>
            <button
              className="button-primary"
              disabled={
                locked ||
                busy ||
                (linked
                  ? !recordId
                  : !file || (writing ? !docsReady : !!availability))
              }
              onClick={() => analyze()}
            >
              开始核验
            </button>
            {job && (
              <button
                className="button-secondary"
                onClick={() =>
                  api(base + "/runs/" + job.id + "/cancel" + scope, {
                    method: "POST",
                  }).catch(() => setMessage("取消失败，请重试"))
                }
              >
                取消任务
              </button>
            )}
          </div>
          <p role="status">{message}</p>
          <small>材料仅作临时核验，不自动归入案件。</small>
        </section>
        <section className={styles.panel} aria-live="polite">
          <div className={styles.row}>
            <h2>来源核验记录</h2>
            {report && (
              <div className={styles.row}>
                <button
                  className="button-secondary"
                  onClick={() => save("results")}
                >
                  导出 JSON
                </button>
                <button
                  className="button-primary"
                  onClick={() => save("report")}
                >
                  <Download size={15} /> 导出报告
                </button>
              </div>
            )}
          </div>
          {!report ? (
            <div className={styles.empty}>
              <FileSearch size={38} />
              <h3>{busy ? "正在核验材料" : "等待提交材料"}</h3>
              <p>
                {writing
                  ? "核验后可按行号回看原文、分数和拒判原因。"
                  : "核验后可查看来源字段、凭证状态和原件摘要。"}
                <br />
                生成线索不能确定 AI 创作比例。
              </p>
            </div>
          ) : report.document && file ? (
            <DocumentFindings
              report={report}
              doc={report.document}
              file={file}
            />
          ) : (
            <Findings report={report} seek={seek} />
          )}
        </section>
      </div>
      {caseId ? (
        <CaseReview
          key={caseId}
          caseId={caseId}
          report={report}
          combined={combined}
        />
      ) : (
        <p className={styles.summary}>
          独立核验不归档。需复核或引用时，请先选择案件再开始核验。
        </p>
      )}
    </main>
  );
}
