"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowLeft, Download, FileJson, Gauge, Info, LoaderCircle, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { deriveQualityMetrics, type Model, type QualityMetrics } from "@/lib/aigc-analysis";
import benchmarksData from "@/lib/aigc-benchmarks.json";
import evaluationData from "@/lib/aigc-evaluation.json";

// Real dataset composition file (41-sample public demo catalog). Only fields used here are typed.
type BenchmarkSample = {
  id: string; family: string; engine: string; label: string; category: string; repository: string;
};
// Real per-engine evaluation on the same 41-sample demo set (agreement at threshold 0.5).
type EngineEval = {
  count: number; correct_at_0_5: number; agreement_at_0_5: number;
  high: number; low: number; uncertain: number; real_count: number;
};
type EvaluationFile = { scope: string; general: EngineEval; face: EngineEval };

const SAMPLES = benchmarksData as BenchmarkSample[];
const EVALUATION = evaluationData as EvaluationFile;
const ENGINE_LABEL: Record<string, string> = { general: "通用生成检测", face: "人脸深伪检测" };

const pct = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${(value * 100).toFixed(1)}%`);
const dec = (value: number | null | undefined) => (value === null || value === undefined ? "—" : value.toFixed(3));
const shortHash = (value?: string) => (value ? `${value.slice(0, 12)}…` : "—");

type MetricRow = {
  key: string; label: string; value: number | null; detail: string; tone?: "neutral" | "risk";
};

function buildMetricRows(q: QualityMetrics): MetricRow[] {
  const { confusion } = q;
  return [
    { key: "accuracy", label: "一致率 Accuracy", value: q.accuracy, detail: `${q.correct} / ${q.count}` },
    { key: "precision", label: "精确率 Precision", value: q.precision, detail: `TP / (TP+FP) = ${confusion.tp} / ${confusion.tp + confusion.fp}` },
    { key: "recall", label: "召回率 Recall（生成样本）", value: q.recall, detail: `TP / 生成 = ${confusion.tp} / ${q.fakes}` },
    { key: "f1", label: "F1", value: q.f1, detail: "2·P·R / (P+R)" },
    { key: "fpr", label: "真实样本误报率 FPR", value: q.realVideoFPR, detail: `FP / 真实 = ${confusion.fp} / ${q.realCount}`, tone: "risk" },
    { key: "holdout", label: "保留组一致率 Holdout", value: q.holdoutAccuracy, detail: `${q.holdoutCorrect} / ${q.holdoutCount}` },
  ];
}

export function ModelBenchmarkCenter() {
  const [engines, setEngines] = useState<Model[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api<{ engines: Model[] }>("/vision/aigc/status")
      .then((data) => { if (active) setEngines(Array.isArray(data.engines) ? data.engines : []); })
      .catch(() => { if (active) setError("无法读取评测数据，请重试。"); });
    return () => { active = false; };
  }, []);

  const families = useMemo(() => {
    const acc: Record<string, { family: string; engine: string; category: string; repository: string; n: number; real: number; fake: number }> = {};
    SAMPLES.forEach((sample) => {
      const key = `${sample.engine}::${sample.family}`;
      if (!acc[key]) acc[key] = { family: sample.family, engine: sample.engine, category: sample.category, repository: sample.repository, n: 0, real: 0, fake: 0 };
      acc[key].n += 1;
      if (sample.label === "real") acc[key].real += 1;
      else if (sample.label === "fake") acc[key].fake += 1;
    });
    return Object.values(acc).sort((a, b) => (a.engine === b.engine ? b.n - a.n : a.engine.localeCompare(b.engine)));
  }, []);

  const engineViews = useMemo(() => {
    if (!engines) return [];
    const order = (id: string) => (id === "general" ? 0 : id === "face" ? 1 : 2);
    return [...engines]
      .sort((a, b) => order(a.id) - order(b.id))
      .map((model) => ({ model, quality: deriveQualityMetrics(model.validation) }));
  }, [engines]);

  function exportMetrics(format: "csv" | "json") {
    if (!engines) return;
    const generatedAt = new Date().toISOString();
    if (format === "json") {
      const payload = {
        exported_at: generatedAt,
        threshold: 0.5,
        note: "公开基准集，非独立生产验证。全部为真实评测数值，未做二次校准。",
        engines: engineViews.map(({ model, quality }) => ({
          id: model.id, name: model.name, revision: model.revision, sha256: model.sha256,
          scope: model.validation?.scope ?? model.scope, validation: model.validation ?? null,
          quality: quality
            ? { confusion: quality.confusion, accuracy: quality.accuracy, precision: quality.precision,
                recall: quality.recall, f1: quality.f1, real_video_fpr: quality.realVideoFPR,
                holdout_accuracy: quality.holdoutAccuracy, small_sample: quality.smallSample }
            : null,
        })),
        demo_set_evaluation: { scope: EVALUATION.scope, general: EVALUATION.general, face: EVALUATION.face },
        family_composition: families,
      };
      downloadFile(JSON.stringify(payload, null, 2), "application/json", "model-benchmark.json");
      return;
    }
    const rows: string[][] = [["engine", "metric", "value", "detail"]];
    engineViews.forEach(({ model, quality }) => {
      if (!quality) { rows.push([model.id, "validation", "无独立验证数据", ""]); return; }
      rows.push([model.id, "confusion_TP", String(quality.confusion.tp), "实际生成·预测生成"]);
      rows.push([model.id, "confusion_FP", String(quality.confusion.fp), "实际真实·预测生成"]);
      rows.push([model.id, "confusion_FN", String(quality.confusion.fn), "实际生成·预测真实"]);
      rows.push([model.id, "confusion_TN", String(quality.confusion.tn), "实际真实·预测真实"]);
      buildMetricRows(quality).forEach((row) => rows.push([model.id, row.key, row.value === null ? "—" : row.value.toFixed(4), row.detail]));
    });
    const csv = rows.map((cols) => cols.map((cell) => `"${cell.replace(/"/g, '""')}"`).join(",")).join("\r\n");
    downloadFile("\uFEFF" + csv, "text/csv;charset=utf-8", "model-benchmark.csv");
  }

  if (error) {
    return (
      <div className="benchmark-center">
        <BenchmarkHeading onExport={exportMetrics} exportDisabled />
        <div className="benchmark-state benchmark-state-error" role="alert">
          <AlertTriangle size={18} />
          <div><strong>{error}</strong></div>
        </div>
      </div>
    );
  }

  if (!engines) {
    return (
      <div className="benchmark-center">
        <BenchmarkHeading onExport={exportMetrics} exportDisabled />
        <div className="benchmark-state" role="status">
          <LoaderCircle size={18} className="benchmark-spin" />
          <span>正在读取评测数据…</span>
        </div>
      </div>
    );
  }

  if (!engines.length) {
    return (
      <div className="benchmark-center">
        <BenchmarkHeading onExport={exportMetrics} exportDisabled />
        <div className="benchmark-state" role="status">
          <Info size={18} />
          <span>暂无检测引擎数据</span>
        </div>
      </div>
    );
  }

  return (
    <div className="benchmark-center">
      <BenchmarkHeading onExport={exportMetrics} />



      {engineViews.map(({ model, quality }) => (
        <section key={model.id} className="benchmark-card" aria-labelledby={`bmc-engine-${model.id}`}>
          <header className="benchmark-model-head">
            <div>
              <span className="benchmark-eyebrow">{ENGINE_LABEL[model.id] || model.id}</span>
              <h2 id={`bmc-engine-${model.id}`}>{model.name}</h2>
            </div>
            <dl className="benchmark-identity">
              <div><dt>版本</dt><dd title={model.revision}>{shortHash(model.revision)}</dd></div>
              <div><dt>权重 SHA-256</dt><dd title={model.sha256}>{shortHash(model.sha256)}</dd></div>
              <div><dt>判定阈值</dt><dd>0.5</dd></div>
              <div><dt>数据范围</dt><dd className="benchmark-scope">{model.validation?.scope || model.scope || "—"}</dd></div>
            </dl>

          </header>

          {quality ? (
            <>


              <div className="benchmark-panels">
                <div className="benchmark-panel">
                  <h3>混淆矩阵</h3>
                  <table className="benchmark-confusion">
                    <caption>{quality.count} 份样本 · 生成 {quality.fakes} · 真实 {quality.realCount} · 阈值 0.5</caption>
                    <thead>
                      <tr>
                        <td className="benchmark-confusion-corner" aria-hidden="true" />
                        <th scope="col">预测：生成</th>
                        <th scope="col">预测：真实</th>
                        <th scope="col" className="benchmark-confusion-total">合计</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <th scope="row">实际：生成</th>
                        <td className="benchmark-cell-pos">TP {quality.confusion.tp}</td>
                        <td>FN {quality.confusion.fn}</td>
                        <td className="benchmark-confusion-total">{quality.confusion.tp + quality.confusion.fn}</td>
                      </tr>
                      <tr>
                        <th scope="row">实际：真实</th>
                        <td>FP {quality.confusion.fp}</td>
                        <td className="benchmark-cell-pos">TN {quality.confusion.tn}</td>
                        <td className="benchmark-confusion-total">{quality.confusion.fp + quality.confusion.tn}</td>
                      </tr>
                      <tr className="benchmark-confusion-foot">
                        <th scope="row">合计</th>
                        <td>{quality.confusion.tp + quality.confusion.fp}</td>
                        <td>{quality.confusion.fn + quality.confusion.tn}</td>
                        <td className="benchmark-confusion-total">{quality.count}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div className="benchmark-panel">
                  <h3>核心指标</h3>
                  <table className="benchmark-metrics">
                    <caption>判定阈值 0.5</caption>
                    <thead>
                      <tr><th scope="col">指标</th><th scope="col">数值</th><th scope="col">占比示意</th><th scope="col">计算口径</th></tr>
                    </thead>
                    <tbody>
                      {buildMetricRows(quality).map((row) => (
                        <tr key={row.key}>
                          <th scope="row">{row.label}</th>
                          <td className="benchmark-metric-value">{row.key === "f1" ? dec(row.value) : pct(row.value)}</td>
                          <td className="benchmark-metric-bar-cell">
                            <span className="benchmark-bar" aria-hidden="true">
                              <i data-tone={row.tone || "neutral"} style={{ width: `${Math.max(0, Math.min(1, row.value ?? 0)) * 100}%` }} />
                            </span>
                          </td>
                          <td className="benchmark-metric-detail">{row.detail}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            <p className="benchmark-empty" role="note">
              <Info size={15} />
              <span>暂无评测数据</span>
            </p>
          )}
        </section>
      ))}

      <section className="benchmark-card" aria-labelledby="bmc-version">
        <header className="benchmark-section-head"><h2 id="bmc-version">版本对比</h2></header>
        <p className="benchmark-empty" role="note">
          <Info size={15} />
          <span>暂无历史版本</span>
        </p>
      </section>

      <section className="benchmark-card" aria-labelledby="bmc-grouped">
        <header className="benchmark-section-head">
          <h2 id="bmc-grouped">分组指标</h2>
          <span className="benchmark-scope-tag">{EVALUATION.scope}</span>
        </header>

        <div className="benchmark-panel">
          <h3>引擎级评测（公开演示集）</h3>
          <table className="benchmark-group-table">
            <caption>公开演示集 · 阈值 0.5；与上方验证集分别统计。</caption>
            <thead>
              <tr><th scope="col">引擎</th><th scope="col">样本数 n</th><th scope="col">命中 @0.5</th><th scope="col">一致率 @0.5</th><th scope="col">真实样本</th><th scope="col">备注</th></tr>
            </thead>
            <tbody>
              {(["general", "face"] as const).map((key) => {
                const row = EVALUATION[key];
                return (
                  <tr key={key}>
                    <th scope="row">{ENGINE_LABEL[key]}</th>
                    <td>{row.count}</td>
                    <td>{row.correct_at_0_5}</td>
                    <td>{pct(row.agreement_at_0_5)}</td>
                    <td>{row.real_count}</td>
                    <td>{row.count < 10 ? <span className="benchmark-tag-small">n&lt;10 样本过少</span> : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="benchmark-panel">
          <h3>家族样本构成（公开演示集）</h3>
          <table className="benchmark-group-table">
            <caption>按生成家族及来源统计样本构成，不代表各家族准确率。</caption>
            <thead>
              <tr><th scope="col">家族 / 来源</th><th scope="col">引擎</th><th scope="col">类别</th><th scope="col">样本数 n</th><th scope="col">真实 / 生成</th><th scope="col">备注</th></tr>
            </thead>
            <tbody>
              {families.map((group) => (
                <tr key={`${group.engine}-${group.family}`}>
                  <th scope="row">{group.family}</th>
                  <td>{ENGINE_LABEL[group.engine] || group.engine}</td>
                  <td>{group.category}</td>
                  <td>
                    <span className="benchmark-count-inline">
                      <span className="benchmark-bar benchmark-bar-inline" aria-hidden="true"><i data-tone="neutral" style={{ width: `${Math.min(1, group.n / 13) * 100}%` }} /></span>
                      {group.n}
                    </span>
                  </td>
                  <td>{group.real} / {group.fake}</td>
                  <td>{group.n < 10 ? <span className="benchmark-tag-small">n&lt;10 样本过少</span> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <footer className="benchmark-footer">

        <Link href="/aigc" className="benchmark-back-link"><ArrowLeft size={14} />返回 AI 成分分析</Link>
      </footer>
    </div>
  );
}

function BenchmarkHeading({ onExport, exportDisabled }: { onExport: (format: "csv" | "json") => void; exportDisabled?: boolean }) {
  return (
    <div className="benchmark-heading">
      <div className="benchmark-heading-main">
        <span className="benchmark-wordmark"><Gauge size={16} />模型评测中心</span>
        <h1>检测模型质量评测</h1>

      </div>
      <div className="benchmark-heading-actions">
        <button type="button" className="button-secondary" disabled={exportDisabled} onClick={() => onExport("csv")}>
          <Download size={15} />导出 CSV
        </button>
        <button type="button" className="button-secondary" disabled={exportDisabled} onClick={() => onExport("json")}>
          <FileJson size={15} />导出 JSON
        </button>
      </div>
    </div>
  );
}

function downloadFile(content: string, mime: string, filename: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
