"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";

import { Archive, ArrowUpRight, Check, ChevronDown, Clipboard, Download, FileText, Save, ExternalLink, LoaderCircle, X } from "lucide-react";
import { useState, useCallback, useEffect, useRef, type CSSProperties, type ReactNode } from "react";
import Link from "next/link";
import { evidenceReport, reportMarkdown, runExternalAnalysis, fetchExternalStatus, deriveQualityMetrics, buildEvidencePayload, ARCHIVE_PURPOSES, type EvidenceArchivePurpose, type Model, type Result, type ExternalResult } from "@/lib/aigc-analysis";
import { plainError, api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { preferredMatterId } from "@/lib/content-matters";
import { downloadBlob, timestamp } from "@/lib/local-vision";
import { downloadForensicFile, forensicRequest, type ForensicRun } from "@/lib/forensics";
import { ForensicReview } from "@/components/ForensicRecords";
import { bandTone } from "@/components/EvidenceWorkspaceUI";
import { Pip } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";

export function AIGCConclusion({ result, busy, model, selectedFrame, sampleCount, onExport, onSave, onReviewed, onLocate, provenance }: {
  result: Result | null; busy: boolean; model?: Model; onExport: () => void;
  selectedFrame: number; sampleCount: number;
  onSave: () => void; onLocate: (index: number) => void;
  onReviewed: (run: ForensicRun) => void;
  provenance: ReactNode;
}) {
  const report = result ? evidenceReport(result) : null;
  const ready = Boolean(report && report.band !== "pending");
  const reviewFrames = result?.frames.flatMap((frame, index) => frame.band === "uncertain" ? [index] : []) ?? [];
  const nextReview = reviewFrames.find(index => index > selectedFrame) ?? reviewFrames[0];
  const displayTitle = report?.band === "high" ? "检出 AI 线索" : report?.band === "low" ? "未检出 AI 线索" : report?.band === "uncertain" ? "需要复核" : report?.title;
  const validation = (result?.model || model)?.validation;
  const quality = deriveQualityMetrics(validation);
  const pct = (value: number | null) => (value === null ? "—" : `${(value * 100).toFixed(1)}%`);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [fileError, setFileError] = useState("");
  const [fileBusy, setFileBusy] = useState("");
  const [review, setReview] = useState<ForensicRun | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const reviewPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (reviewOpen && review) reviewPanel.current?.scrollIntoView({ block: "nearest" });
  }, [reviewOpen, review]);

  async function toggleReview() {
    if (!result || reviewLoading) return;
    if (!result.server_run) { onSave(); return; }
    setFileError("");
    if (review) { setReviewOpen(value => !value); return; }
    setReviewLoading(true);
    try {
      const run = await forensicRequest<ForensicRun>(`/runs/${result.id}`);
      setReview(run); setReviewOpen(true);
    } catch (cause) {
      setFileError(cause instanceof Error ? cause.message : "复核记录读取失败");
    } finally {
      setReviewLoading(false);
    }
  }
  const [external, setExternal] = useState<{ index: number; reading: ExternalResult } | null>(null);
  const [extLoading, setExtLoading] = useState(false);
  const [extError, setExtError] = useState<string | null>(null);
  const [extConfigured, setExtConfigured] = useState(false);
  useEffect(() => {
    let active = true;
    fetchExternalStatus().then((status) => { if (active) setExtConfigured(status.configured && status.mode === "live"); }).catch(() => {});
    return () => { active = false; };
  }, []);

  // 归档到案件证据 (Prompt 04 案件回流). Everything stays client-driven: the panel
  // fetches the case list on open, and confirming POSTs a metadata-only artifact
  // that the backend keeps at pending_review until a human reviews it.
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [cases, setCases] = useState<CaseOverview[] | null>(null);
  const [caseId, setCaseId] = useState<number | null>(null);
  const [purpose, setPurpose] = useState<EvidenceArchivePurpose>(ARCHIVE_PURPOSES[0]);
  const [casesLoading, setCasesLoading] = useState(false);
  const [archiveLoading, setArchiveLoading] = useState(false);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const [archived, setArchived] = useState<{ id: number; status: string } | null>(null);
  const archivePanel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (archiveOpen && !casesLoading) archivePanel.current?.scrollIntoView({ block: "nearest" });
  }, [archiveOpen, casesLoading, archived, archiveError]);

  const openArchive = useCallback(async () => {
    if (casesLoading || archiveLoading) return;
    setArchiveOpen(true);
    setArchiveError(null);
    setArchived(null);
    setCases(null);
    setCaseId(null);
    setCasesLoading(true);
    try {
      const overview = await loadCaseOverviews();
      setCases(overview);
      setCaseId(preferredMatterId(overview, overview[0]?.case.id ?? null));
    } catch (err) {
      setArchiveError(apiErrorMessage(err, "案件列表加载失败，请稍后重试。"));
    } finally {
      setCasesLoading(false);
    }
  }, [casesLoading, archiveLoading]);

  const confirmArchive = useCallback(async () => {
    if (!result || caseId === null) return;
    setArchiveLoading(true);
    setArchiveError(null);
    try {
      const created = result.server_run
        ? await forensicRequest<{ id: number; status: string }>(`/runs/${result.id}/archive`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ case_id: caseId, purpose }) })
        : await api<{ id: number; status: string }>(`/cases/${caseId}/evidence-artifacts`, { method: "POST", body: JSON.stringify(buildEvidencePayload(result, purpose)) });
      setArchived({ id: created.id, status: created.status });
    } catch (err) {
      setArchiveError(apiErrorMessage(err, "归档失败，请稍后重试。"));
    } finally {
      setArchiveLoading(false);
    }
  }, [result, caseId, purpose]);


  async function copy() {
    if (!result) return;
    try { await navigator.clipboard.writeText(reportMarkdown(result)); setCopied(true); setCopyError(false); }
    catch { setCopyError(true); }
  }
  async function downloadReport(format: "pdf" | "zip") {
    if (!result || fileBusy) return;
    setFileError(""); setFileBusy(format === "pdf" ? "正在生成 PDF 检验报告" : "正在整理原件与完整证据包");
    try { await downloadForensicFile({ id: result.id, filename: result.source.title }, format); }
    catch (cause) { setFileError(cause instanceof Error ? cause.message : "报告导出失败"); }
    finally { setFileBusy(""); }
  }

  const connectIlluminarty = useCallback(async () => {
    const frame = result?.frames[selectedFrame];
    if (!frame || !extConfigured || extLoading) return;
    setExtLoading(true);
    setExternal(null);
    setExtError(null);
    try {
      const response = await fetch(frame.thumbnail);
      if (!response.ok) throw new Error("读取采样帧失败");
      const blob = await response.blob();
      const externalResult = await runExternalAnalysis(blob, "illuminarty");
      setExternal({ index: selectedFrame, reading: externalResult });
    } catch (err) {
      setExtError(`采样 ${selectedFrame + 1} · ${err instanceof Error ? plainError(err.message) : "外部引擎连接失败"}`);
    } finally {
      setExtLoading(false);
    }
  }, [result, selectedFrame, extConfigured, extLoading]);

  const extResult = external?.index === selectedFrame ? external.reading : null;
  const localScore = result?.frames[selectedFrame]?.synthetic_score;
  const externalScore = extResult?.ai_probability ?? null;
  const agreement = externalScore !== null && localScore !== undefined
    ? (localScore >= 0.5 && externalScore >= 0.5) || (localScore < 0.5 && externalScore < 0.5)
      ? "consistent" : "divergent"
    : null;

  if (busy) return null;
  const method = <dl className="aigc-method"><div><dt>检测模型</dt><dd>{result?.model.name || model?.name || "—"}</dd></div>
    <div><dt>分析范围</dt><dd>{(result?.engine || model?.id) === "face" ? "人脸区域" : "完整画面"}</dd></div>
    <div><dt>{result ? "有效采样" : "计划采样"}</dt><dd>{result ? `${result.frames.length} / ${result.sampling.requested}` : `${sampleCount} 帧`}</dd></div></dl>;
  const versions = <>
    {quality && <details className="ev-more"><summary>公开集评测 · 阈值 0.5</summary>
      <dl className="aigc-method">
        <div><dt>一致率 Accuracy</dt><dd>{pct(quality.accuracy)}</dd></div>
        <div><dt>精确率 Precision</dt><dd>{pct(quality.precision)}</dd></div>
        <div><dt>召回率 Recall（生成样本）</dt><dd>{pct(quality.recall)}</dd></div>
        <div><dt>F1</dt><dd>{quality.f1 === null ? "—" : quality.f1.toFixed(3)}</dd></div>
        <div><dt>真实样本 误报率 FPR</dt><dd>{pct(quality.realVideoFPR)}</dd></div>
        <div><dt>样本总数</dt><dd>{quality.count}（生成 {quality.fakes} · 真实 {quality.realCount}）</dd></div>
        <div><dt>保留组结果</dt><dd>{quality.holdoutCorrect}/{quality.holdoutCount}{quality.holdoutAccuracy === null ? "" : ` · ${pct(quality.holdoutAccuracy)}`}</dd></div>
      </dl>
    </details>}
    {(result?.model || model)?.sha256 && <details className="ev-more"><summary>模型版本</summary><code className="break-all text-sm">{(result?.model || model)?.sha256}</code></details>}
  </>;

  return <>
    <aside className="ev-side aigc-result forensic-report" data-tone={ready ? bandTone(report?.band) : undefined} aria-label="检验结论报告" data-result-ready={ready}>
      <div className="aigc-verdict" data-band={report?.band || "pending"} role="status"><h2>{ready ? displayTitle : "等待检测"}</h2></div>
      {result && report && ready && report.count > 0 ? <>
        <p className="ev-score"><b>{report.score.toFixed(3)}</b><span>{result.cross_check ? "SigLIP 中位分数" : "中位分数"}</span></p>
        <div className="grid gap-2.5">
          <div className="ev-mix" role="img" aria-label={`高分${report.high}，不确定${report.uncertain}，低分${report.low}`}>
            {([["miss", report.high], ["near", report.uncertain], ["ok", report.low]] as const).map(([tone, count]) => count > 0 && <i key={tone} data-tone={tone} style={{ "--g": count } as CSSProperties} />)}
          </div>
          <div className="ev-keys"><span>高分 <b>{report.high}</b></span>{report.uncertain > 0 && <span>需复核 <b>{report.uncertain}</b></span>}<span>低分 <b>{report.low}</b></span></div>
        </div>
        <div className="ev-facts forensic-evidence-metrics">
          <div><span>有效采样</span><strong>{report.count}</strong></div>
          <div><span>{result.cross_check ? "一致采样" : "高分采样"}</span><strong>{result.cross_check?.agreement_samples ?? report.high}<small> / {report.count}</small></strong></div>
        </div>
        <div className="aigc-goto">
          <button type="button" className="forensic-peak" onClick={() => onLocate(report.peak)}><span>{result.cross_check ? "SigLIP 最高分" : "最高分采样"}</span><b>{timestamp(result.frames[report.peak].time)}</b><strong>{result.frames[report.peak].synthetic_score.toFixed(3)}</strong><ArrowUpRight /></button>
          {nextReview !== undefined && <button type="button" className="forensic-peak" onClick={() => onLocate(nextReview)}><span>定位待复核帧</span><b>{timestamp(result.frames[nextReview].time)}</b><strong>#{nextReview + 1}</strong><ArrowUpRight /></button>}
        </div>
        <a className="btn push" href="#inspection-report">查看检验报告<ChevronDown /></a>
      </> : <>{ready && <p>{report?.title}</p>}{method}<div className="push">{versions}{provenance}</div></>}
    </aside>

    {result && ready && <section className="ev-stage aigc-report" id="inspection-report" tabIndex={-1} aria-label="检验报告">
      <header className="ev-head"><div><h2>检验报告</h2></div>
        <div className="ev-tools" aria-busy={Boolean(fileBusy)}>
          <button type="button" className="button-primary" disabled={Boolean(fileBusy)} onClick={() => {
            if (result.server_run) void downloadReport("pdf");
            else downloadBlob(new Blob([reportMarkdown(result)], { type: "text/markdown;charset=utf-8" }), `LexFlow-Report-${result.id.slice(0, 8)}.md`);
          }}><FileText />下载检验报告</button>
          {result.server_run && <button type="button" className="button-secondary" disabled={Boolean(fileBusy)} onClick={() => void downloadReport("zip")}><Download />完整证据包</button>}
          <button type="button" className="button-secondary" aria-label="复制检验报告" title="复制检验报告" onClick={() => void copy()}>{copied ? <Check /> : <Clipboard />}{copied ? "已复制" : "复制报告"}</button>
          <button type="button" className="button-secondary" aria-label="导出AI分析记录" title="导出 JSON 原始记录" onClick={onExport}><Download />导出 JSON</button>
          <button type="button" className="button-secondary" disabled={reviewLoading} aria-expanded={result.server_run ? reviewOpen : undefined} onClick={() => void toggleReview()}>
            {reviewLoading ? <LoaderCircle className="animate-spin" /> : <Save />}
            {result.server_run ? reviewOpen ? "收起复核" : "开始复核" : "保存复核"}
          </button>
          <button type="button" className="button-secondary" disabled={archiveLoading || casesLoading} aria-expanded={archiveOpen} onClick={() => (archiveOpen ? setArchiveOpen(false) : void openArchive())}><Archive />归档到案件证据</button>
        </div>
      </header>
      {(fileBusy || copyError || fileError) && <div className="aigc-report-pad">{fileBusy && <LoadingState label={fileBusy} />}{copyError && <ErrorState message="剪贴板不可用，请下载报告。" />}{fileError && <ErrorState message={fileError} />}</div>}
      {archiveOpen && <div className="aigc-report-pad"><div className="ev-inline" ref={archivePanel} role="dialog" aria-label="归档到案件证据">
        {archived ? <>
          <p className="flex flex-1 items-center gap-3" role="status"><Pip tone={archived.status === "pending_review" ? "near" : "ok"} />已创建证据条目 <b>#{archived.id}</b> · 状态 <b>{archived.status === "pending_review" ? "待复核" : archived.status}</b></p>
          <Link className="button-secondary" href={`/cases/${caseId}`}>查看案件证据<ArrowUpRight /></Link>
          <button type="button" className="button-ghost" onClick={() => setArchiveOpen(false)}>完成</button>
        </> : casesLoading ? <p className="flex-1" role="status">正在加载案件列表…</p>
        : cases === null ? <button type="button" className="button-secondary" onClick={() => void openArchive()}>重新加载案件</button>
        : cases.length === 0 ? <p className="flex-1">暂无案件</p>
        : <>
          <label className="field"><span>目标案件</span>
            <select value={caseId ?? ""} disabled={archiveLoading} onChange={(e) => setCaseId(Number(e.target.value))}>
              {cases.map((item) => <option key={item.case.id} value={item.case.id}>{item.case.case_no || `#${item.case.id}`} · {item.case.title}</option>)}
            </select>
          </label>
          <label className="field"><span>证据用途</span>
            <select value={purpose} disabled={archiveLoading} onChange={(e) => setPurpose(e.target.value as EvidenceArchivePurpose)}>
              {ARCHIVE_PURPOSES.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <button type="button" className="button-primary" disabled={archiveLoading || caseId === null} onClick={() => void confirmArchive()}>
            {archiveLoading ? <><LoaderCircle className="animate-spin" />归档中…</> : <><Check />确认归档</>}
          </button>
        </>}
        <button type="button" className="x" aria-label="关闭归档面板" disabled={archiveLoading} onClick={() => setArchiveOpen(false)}><X /></button>
        {archiveError && <p className="w-full text-miss-2" role="alert">{plainError(archiveError)}</p>}
      </div></div>}
      {review && <div ref={reviewPanel} className="aigc-report-pad" hidden={!reviewOpen}>
        <ForensicReview reviewOnly run={review} onChange={run => { setReview(run); onReviewed(run); }} />
      </div>}

      <div className="aigc-report-grid">
        {result.cross_check && <section className="aigc-cross">
          <h3>双模型交叉复核</h3>
          <div>{([["general", "SigLIP"], ["community", "Community"]] as const).map(([key, name]) => {
            const reading = result.cross_check!.models[key];
            const tone = reading.median === null ? "none" : reading.median >= .8 ? "miss" : reading.median <= .2 ? "ok" : "near";
            return <figure key={key} data-tone={tone} style={{ "--h": reading.median ?? 0 } as CSSProperties}><span><b>{reading.median?.toFixed(3) ?? "—"}</b><i /></span><figcaption>{name}<small>高分 {reading.high} · 低分 {reading.low}</small></figcaption></figure>;
          })}</div>
          <p>{result.cross_check.agreement_samples} / {result.cross_check.samples} 个采样一致 · {result.cross_check.opposed_samples} 个判断相反</p>
        </section>}
        <section><h3>检测模型与方法</h3>{method}{versions}{provenance}</section>
        {extConfigured && result.engine !== "face" && localScore !== undefined && <section className="aigc-external">
          <h3>外部引擎对照 · 采样 {selectedFrame + 1}</h3>
          {extLoading ? <LoadingState label="正在请求外部检测引擎" /> : extResult ? <>
            <div>
              <p><small>{result.cross_check ? "SigLIP 主模型" : "本地模型"}</small><b>{localScore.toFixed(3)}</b></p>
              <p><small>Illuminarty</small><b>{extResult.ai_probability.toFixed(3)}</b><small>置信度 {(extResult.model_confidence * 100).toFixed(1)}%</small></p>
            </div>
            <span className={`chip ${agreement === "consistent" ? "ok" : "near"}`}>{agreement === "consistent" ? "两引擎方向一致" : "两引擎方向存在分歧"}</span>
            {extResult.generator_prediction && <p>生成器预测 <b>{extResult.generator_prediction}</b></p>}
            {extResult.mode === "demo" && <span className="chip">演示结果</span>}
          </> : null}
          {extError && <ErrorState message={extError} />}
          {!extLoading && <button type="button" className="button-secondary justify-self-start" onClick={connectIlluminarty}><ExternalLink />{extResult ? "重新检测" : "发送该帧至 Illuminarty"}</button>}
        </section>}
      </div>
    </section>}
  </>;
}
