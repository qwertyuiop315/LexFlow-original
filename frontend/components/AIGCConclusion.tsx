"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";

import { Archive, ArrowUpRight, Check, Clipboard, Download, FileText, ScanSearch, ShieldAlert, ShieldCheck, Save, ExternalLink, Loader2, X } from "lucide-react";
import { useState, useCallback, useEffect, useRef } from "react";
import Link from "next/link";
import { evidenceReport, reportMarkdown, runExternalAnalysis, fetchExternalStatus, deriveQualityMetrics, buildEvidencePayload, ARCHIVE_PURPOSES, type EvidenceArchivePurpose, type Model, type Result, type ExternalResult } from "@/lib/aigc-analysis";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { preferredMatterId } from "@/lib/content-matters";
import { downloadBlob, timestamp } from "@/lib/local-vision";
import { downloadForensicFile, forensicRequest, type ForensicRun } from "@/lib/forensics";
import { ForensicReview } from "@/components/ForensicRecords";

export function AIGCConclusion({ result, busy, model, selectedFrame, sampleCount, onExport, onSave, onReviewed, onLocate }: {
  result: Result | null; busy: boolean; model?: Model; onExport: () => void;
  selectedFrame: number; sampleCount: number;
  onSave: () => void; onLocate: (index: number) => void;
  onReviewed: (run: ForensicRun) => void;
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
      setExtError(`采样 ${selectedFrame + 1} · ${err instanceof Error ? err.message : "外部引擎连接失败"}`);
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

  return <aside className="aigc-result forensic-report" id="inspection-report" tabIndex={-1} aria-label="检验结论报告" data-result-ready={ready} aria-busy={busy}>
    <header><div><FileText size={17} /><h2>检验报告</h2></div><span>{ready ? "检测完成" : busy ? "检验中" : "未检验"}</span></header>
    <div className="aigc-verdict" data-band={report?.band || "pending"} role="status">
      <div className="forensic-verdict-icon">{ready ? report?.band === "low" ? <ShieldCheck size={24} /> : <ShieldAlert size={24} /> : <ScanSearch size={24} />}</div>
      <strong>{ready ? displayTitle : busy ? "正在检验视觉信号" : "等待检测"}</strong>

    </div>
    {report && report.count > 0 && <div className="forensic-evidence-metrics">
      <div><span>有效采样</span><strong>{report.count}</strong></div>
      <div><span>{result?.cross_check ? "一致采样" : "高分采样"}</span><strong>{result?.cross_check?.agreement_samples ?? report?.high ?? "-"}<small> / {report?.count || "-"}</small></strong></div>
      <div><span>{result?.cross_check ? "SigLIP 中位分数" : "中位分数"}</span><strong>{report?.count ? report.score.toFixed(3) : "-"}</strong></div>
    </div>}

    {busy && !result && <div className="processing-text-lines processing-report-placeholder" aria-hidden="true"><i /><i /><i /><i /></div>}
    {result?.cross_check && ready && <section className="forensic-cross-check">
      <h3>双模型交叉复核</h3>
      <div>{([['general', 'SigLIP'], ['community', 'Community']] as const).map(([key, name]) => <p key={key}><span>{name}</span><strong>{result.cross_check!.models[key].median?.toFixed(3) ?? "—"}</strong><small>高分 {result.cross_check!.models[key].high} · 低分 {result.cross_check!.models[key].low}</small></p>)}</div>
      <p>{result.cross_check.agreement_samples} / {result.cross_check.samples} 个采样一致 · {result.cross_check.opposed_samples} 个判断相反</p>

    </section>}
    {result && report && ready && report.count > 0 && <>
      <section className="forensic-report-section">
        <h3>采样依据</h3>
        <div className="forensic-distribution" aria-label={`高分${report.high}，不确定${report.uncertain}，低分${report.low}`}>
          {([["high", report.high], ["uncertain", report.uncertain], ["low", report.low]] as const).map(([name, count]) => <i key={name} data-band={name} style={{ flex: count || "0 0 0px" }} />)}
        </div>
        <div className="forensic-legend"><span>高分 {report.high}</span>{report.uncertain > 0 && <span>需复核 {report.uncertain}</span>}<span>低分 {report.low}</span></div>
        <button className="forensic-peak" onClick={() => onLocate(report.peak)}><span>{result.cross_check ? "SigLIP 最高分" : "最高分采样"} <b>{timestamp(result.frames[report.peak].time)}</b></span><strong>{result.frames[report.peak].synthetic_score.toFixed(3)}<ArrowUpRight size={14} /></strong></button>
        {nextReview !== undefined && <button className="forensic-peak" onClick={() => onLocate(nextReview)}>
          <span>定位待复核帧 <b>{timestamp(result.frames[nextReview].time)}</b></span><strong>#{nextReview + 1}<ArrowUpRight size={14} /></strong>
        </button>}
      </section>

    </>}
    <section className="forensic-report-section forensic-method">
      <h3>检测模型与方法</h3>
      <dl><div><dt>检测模型</dt><dd>{result?.model.name || model?.name || "—"}</dd></div>
        <div><dt>分析范围</dt><dd>{(result?.engine || model?.id) === "face" ? "人脸区域" : "完整画面"}</dd></div>
        <div><dt>{result ? "有效采样" : "计划采样"}</dt><dd>{result ? `${result.frames.length} / ${result.sampling.requested}` : `${sampleCount} 帧`}</dd></div></dl>

      {quality && <details className="forensic-quality">
        <summary>公开集评测 · 阈值 0.5</summary>


          <dl className="forensic-quality-metrics">
            <div><dt>一致率 Accuracy</dt><dd>{pct(quality.accuracy)}</dd></div>
            <div><dt>精确率 Precision</dt><dd>{pct(quality.precision)}</dd></div>
            <div><dt>召回率 Recall（生成样本）</dt><dd>{pct(quality.recall)}</dd></div>
            <div><dt>F1</dt><dd>{quality.f1 === null ? "—" : quality.f1.toFixed(3)}</dd></div>
            <div><dt>真实样本 误报率 FPR</dt><dd>{pct(quality.realVideoFPR)}</dd></div>
            <div><dt>样本总数</dt><dd>{quality.count}（生成 {quality.fakes} · 真实 {quality.realCount}）</dd></div>
            <div><dt>保留组结果</dt><dd>{quality.holdoutCorrect}/{quality.holdoutCount}{quality.holdoutAccuracy === null ? "" : ` · ${pct(quality.holdoutAccuracy)}`}</dd></div>
          </dl>

      </details>}
      {(result?.model || model)?.sha256 && <details><summary>模型版本</summary>
        <code>{(result?.model || model)?.sha256}</code>
      </details>}
    </section>

    {/* External engine comparison section */}
    {extConfigured && ready && result?.engine !== "face" && localScore !== undefined && <details className="forensic-report-section forensic-external-comparison">
      <summary>外部引擎对照 · 采样 {selectedFrame + 1}</summary>

      {!extResult && !extLoading && (
        <button
          className="forensic-external-connect"
          disabled={!ready || extLoading || !extConfigured}
          onClick={connectIlluminarty}
        >
          <ExternalLink size={14} />
          发送该帧至 Illuminarty
        </button>
      )}
      {extLoading && (
        <div className="forensic-external-loading">
          <Loader2 size={14} className="forensic-spin" />
          <span>正在请求外部检测引擎...</span>
        </div>
      )}
      {extError && <p className="forensic-external-error">{extError}</p>}
      {extResult && (
        <div className="forensic-external-result">
          <div className="forensic-comparison-grid">
            <div className="forensic-comparison-cell">
              <span className="forensic-comparison-label">{result?.cross_check ? "SigLIP 主模型" : "本地模型"}</span>
              <strong className="forensic-comparison-score">{localScore.toFixed(3)}</strong>
              <small>{result?.model.name || "SigLIP"}</small>
            </div>
            <div className="forensic-comparison-vs">
              <span>VS</span>
            </div>
            <div className="forensic-comparison-cell">
              <span className="forensic-comparison-label">Illuminarty</span>
              <strong className="forensic-comparison-score">{extResult.ai_probability.toFixed(3)}</strong>
              <small>置信度 {(extResult.model_confidence * 100).toFixed(1)}%</small>
            </div>
          </div>
          <div className="forensic-comparison-agreement" data-agreement={agreement}>
            <span>{agreement === "consistent" ? "两引擎方向一致" : "两引擎方向存在分歧"}</span>
          </div>
          {extResult.generator_prediction && (
            <div className="forensic-generator-prediction">
              <dt>生成器预测</dt>
              <dd>{extResult.generator_prediction}</dd>
            </div>
          )}
          {extResult.mode === "demo" && <span className="badge">演示结果</span>}
          <button className="forensic-external-connect" onClick={connectIlluminarty} style={{ marginTop: 8 }}>
            <ExternalLink size={14} />
            重新检测
          </button>
        </div>
      )}
    </details>}

    {fileBusy && <p className="forensic-action-progress" role="status"><Loader2 size={16} className="animate-spin" />{fileBusy}</p>}
    {ready && <div className="forensic-report-actions" aria-busy={Boolean(fileBusy)}>
      <button className="button-primary" disabled={!ready || Boolean(fileBusy)} onClick={() => {
        if (!result) return;
        if (result.server_run) void downloadReport("pdf");
        else downloadBlob(new Blob([reportMarkdown(result)], { type: "text/markdown;charset=utf-8" }), `LexFlow-Report-${result.id.slice(0, 8)}.md`);
      }}><FileText size={15} />下载检验报告</button>
      {result?.server_run && <button className="button-secondary" disabled={Boolean(fileBusy)} onClick={() => void downloadReport("zip")}><Download size={15} />完整证据包</button>}
      <button className="button-secondary" aria-label="复制检验报告" title="复制检验报告" disabled={!ready} onClick={() => void copy()}>{copied ? <Check size={15} /> : <Clipboard size={15} />}{copied ? "已复制" : "复制报告"}</button>
      <button className="button-secondary" aria-label="导出AI分析记录" title="导出 JSON 原始记录" disabled={!result} onClick={onExport}><Download size={15} />导出 JSON</button>
      <button className="button-secondary" disabled={reviewLoading} aria-expanded={result?.server_run ? reviewOpen : undefined} onClick={() => void toggleReview()}>
        {reviewLoading ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
        {result?.server_run ? reviewOpen ? "收起复核" : "开始复核" : "保存复核"}
      </button>
      <button className="button-secondary forensic-archive-toggle" disabled={archiveLoading || casesLoading} aria-expanded={archiveOpen} onClick={() => (archiveOpen ? setArchiveOpen(false) : void openArchive())}><Archive size={15} />归档到案件证据</button>
    </div>}
    {review && <div ref={reviewPanel} className="inspection-review" hidden={!reviewOpen}>
      <ForensicReview reviewOnly run={review} onChange={run => { setReview(run); onReviewed(run); }} />
    </div>}
    {archiveOpen && <div className="forensic-archive-panel" ref={archivePanel} role="dialog" aria-label="归档到案件证据">
      <header><strong>归档到案件证据</strong><button className="icon-button" aria-label="关闭归档面板" disabled={archiveLoading} onClick={() => setArchiveOpen(false)}><X size={15} /></button></header>
      {archived ? <div className="forensic-archive-success">
        <p>已创建证据条目 <b>#{archived.id}</b> · 状态 <b>{archived.status === "pending_review" ? "待复核" : archived.status}</b></p>

        <Link className="button-secondary" href={`/cases/${caseId}`}>查看案件证据<ArrowUpRight size={14} /></Link>
        <button className="button-secondary" onClick={() => setArchiveOpen(false)}>完成</button>
      </div>
      : casesLoading ? <div className="forensic-archive-loading"><Loader2 size={14} className="forensic-spin" /><span>正在加载案件列表…</span></div>
      : cases === null ? <button className="button-secondary" onClick={() => void openArchive()}>重新加载案件</button>
      : cases.length === 0 ? <p className="forensic-archive-empty">暂无案件</p>
      : <>
        <label className="forensic-archive-field"><span>目标案件</span>
          <select value={caseId ?? ""} disabled={archiveLoading} onChange={(e) => setCaseId(Number(e.target.value))}>
            {cases.map((item) => <option key={item.case.id} value={item.case.id}>{item.case.case_no || `#${item.case.id}`} · {item.case.title}</option>)}
          </select>
        </label>
        <label className="forensic-archive-field"><span>证据用途</span>
          <select value={purpose} disabled={archiveLoading} onChange={(e) => setPurpose(e.target.value as EvidenceArchivePurpose)}>
            {ARCHIVE_PURPOSES.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>

        <button className="button-primary" disabled={archiveLoading || caseId === null} onClick={() => void confirmArchive()}>
          {archiveLoading ? <><Loader2 size={14} className="forensic-spin" />归档中…</> : <><Archive size={14} />确认归档</>}
        </button>
      </>}
      {archiveError && <p className="forensic-archive-error" role="alert">{archiveError}</p>}
    </div>}
    {copyError && <p role="alert">剪贴板不可用，请下载报告。</p>}
    {fileError && <p role="alert">{fileError}</p>}
  </aside>;
}
