"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { ArrowUpRight, Download } from "lucide-react";
import { api } from "@/lib/api";
import { deriveQualityMetrics, type Model, type QualityMetrics } from "@/lib/aigc-analysis";
import benchmarksData from "@/lib/aigc-benchmarks.json";
import evaluationData from "@/lib/aigc-evaluation.json";
import { Nil, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";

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
const ENGINE_LABEL: Record<string, string> = { general: "通用生成检测", face: "人脸深伪检测", community: "第二模型复核" };

const pct = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${(value * 100).toFixed(1)}%`);
const dec = (value: number | null | undefined) => (value === null || value === undefined ? "—" : value.toFixed(3));
const shortHash = (value?: string) => (value ? `${value.slice(0, 12)}…` : "—");

type MetricRow = {
  key: string; label: string; short: string; part?: string; value: number | null; detail: string; tone?: "neutral" | "risk";
};

function buildMetricRows(q: QualityMetrics): MetricRow[] {
  const { confusion } = q;
  return [
    { key: "accuracy", short: "一致率", label: "一致率 Accuracy", value: q.accuracy, detail: `${q.correct} / ${q.count}` },
    { key: "precision", short: "精确率", part: `${confusion.tp} / ${confusion.tp + confusion.fp}`, label: "精确率 Precision", value: q.precision, detail: `TP / (TP+FP) = ${confusion.tp} / ${confusion.tp + confusion.fp}` },
    { key: "recall", short: "召回率", part: `${confusion.tp} / ${q.fakes}`, label: "召回率 Recall（生成样本）", value: q.recall, detail: `TP / 生成 = ${confusion.tp} / ${q.fakes}` },
    { key: "f1", short: "F1", label: "F1", value: q.f1, detail: "2·P·R / (P+R)" },
    // 前几项越高越好，误报率相反，放最后
    { key: "holdout", short: "保留组", part: `${q.holdoutCorrect} / ${q.holdoutCount}`, label: "保留组一致率 Holdout", value: q.holdoutAccuracy, detail: `${q.holdoutCorrect} / ${q.holdoutCount}` },
    { key: "fpr", short: "误报率", part: `${confusion.fp} / ${q.realCount}`, label: "真实样本误报率 FPR", value: q.realVideoFPR, detail: `FP / 真实 = ${confusion.fp} / ${q.realCount}`, tone: "risk" },
  ];
}

export function ModelBenchmarkCenter() {
  const [engines, setEngines] = useState<Model[] | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setError("");
    api<{ engines: Model[] }>("/vision/aigc/status")
      .then((data) => { if (active) setEngines(Array.isArray(data.engines) ? data.engines : []); })
      .catch(() => { if (active) setError("无法读取评测数据，请重试。"); });
    return () => { active = false; };
  }, [reload]);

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

  const measured = engineViews.flatMap(({ model, quality }) => quality ? [{ model, quality }] : []);
  const waiting = engineViews.filter(({ quality }) => !quality);

  return <div className="bm">
    <header className="page-heading">
      <Title>检测模型质量评测</Title>
      <div className="acts">
        <Link href="/aigc" className="btn quiet">AI 成分分析</Link>
        <button type="button" className="btn" disabled={!engines} onClick={() => exportMetrics("csv")}><Download />导出 CSV</button>
        <button type="button" className="btn" disabled={!engines} onClick={() => exportMetrics("json")}><Download />导出 JSON</button>
      </div>
    </header>

    {error ? <ErrorState message={error} onRetry={() => setReload((value) => value + 1)} />
      : !engines ? <LoadingState label="正在读取评测数据" />
        : !engines.length && <Nil title="还没有检测引擎" />}

    {measured.map(({ model, quality }) => <EngineCard key={model.id} model={model} quality={quality} />)}

    {waiting.length > 0 && <section className="bm-waiting" aria-label="还没有评测的引擎">
      {waiting.map(({ model }) => <article key={model.id} className="card">
        <div><small>{ENGINE_LABEL[model.id] || model.id}</small><h2>{model.name}</h2><p>{model.scope}</p></div>
        <span className="chip">暂无评测数据</span>
        <Identity model={model} />
      </article>)}
    </section>}

    <section className="bm-demo" aria-labelledby="bm-demo-title">
      <div className="section-header"><h2 id="bm-demo-title">公开演示集</h2><p>{EVALUATION.scope}</p></div>
      <div className="bm-demo-grid">
        {(["general", "face"] as const).map((key) => {
          const row = EVALUATION[key];
          return <article key={key} className="card bm-pair">
            <div>
              <h3>{ENGINE_LABEL[key]}</h3>
              <p className="bm-rate"><b>{pct(row.agreement_at_0_5).slice(0, -1)}</b>%</p>
              <p>{row.real_count ? `含 ${row.real_count} 份真实样本` : "没有真实样本"}</p>
              {row.count < 10 && <span className="chip near">样本不到 10 份</span>}
            </div>
            <div className="bm-bars" aria-hidden="true">
              <span style={{ "--v": 1 } as CSSProperties}><b>{row.count}</b><i /><small>样本</small></span>
              <span data-main style={{ "--v": row.agreement_at_0_5 } as CSSProperties}><b>{row.correct_at_0_5}</b><i /><small>判对</small></span>
            </div>
            <p className="sr-only">{row.count} 份样本，判对 {row.correct_at_0_5} 份，一致率 {pct(row.agreement_at_0_5)}</p>
          </article>;
        })}
        <article className="card bm-families">
          <header><h3>样本从哪来</h3><p aria-hidden="true"><i />生成 <i data-real />真实</p></header>
          <ul>{families.map((group) => <li key={`${group.engine}-${group.family}`} aria-label={`${group.family}，${group.category}，真实 ${group.real} 份，生成 ${group.fake} 份`}>
            <strong>{group.family}</strong>
            <span aria-hidden="true">{Array.from({ length: group.n }, (_, index) => <i key={index} data-real={index >= group.fake} />)}</span>
            <b aria-hidden="true">{group.n}</b>
          </li>)}</ul>
        </article>
      </div>
    </section>
  </div>;
}

function Identity({ model }: { model: Model }) {
  return <dl className="bm-identity">
    <div><dt>版本</dt><dd title={model.revision}>{shortHash(model.revision)}</dd></div>
    <div><dt>权重 SHA-256</dt><dd title={model.sha256}>{shortHash(model.sha256)}</dd></div>
    <div><dt>判定阈值</dt><dd>0.5</dd></div>
    {model.source && <div><dt>来源</dt><dd><a href={model.source} target="_blank" rel="noreferrer">模型主页<ArrowUpRight /></a></dd></div>}
  </dl>;
}

/** 一个引擎：左边总成绩，中间每份样本判到了哪里，右边五项指标。 */
function EngineCard({ model, quality }: { model: Model; quality: QualityMetrics }) {
  const { confusion } = quality;
  const [accuracy, ...metrics] = buildMetricRows(quality);
  const groups = [
    { key: "fake", label: "生成样本", total: quality.fakes, right: confusion.tp, wrong: confusion.fn, missed: "判成真实" },
    { key: "real", label: "真实样本", total: quality.realCount, right: confusion.tn, wrong: confusion.fp, missed: "判成生成" },
  ].filter((group) => group.total > 0);
  return <section className="card bm-engine" aria-labelledby={`bm-engine-${model.id}`}>
    <div className="bm-summary">
      <small>{ENGINE_LABEL[model.id] || model.id}</small>
      <h2 id={`bm-engine-${model.id}`}>{model.name}</h2>
      <p className="bm-rate"><b>{accuracy.value === null ? "—" : (accuracy.value * 100).toFixed(1)}</b>%</p>
      <p className="bm-count">{quality.count} 份样本，判对 {quality.correct} 份{quality.smallSample && <span className="chip near">保留组不到 30 份</span>}</p>
      <p className="bm-scope">{model.validation?.scope || model.scope}</p>
      <Identity model={model} />
    </div>
    <div className="bm-mosaic" role="group" aria-label="混淆矩阵">
      {groups.map((group) => <div key={group.key} style={{ "--g": group.total } as CSSProperties}>
        <h3>{group.label}<small>{group.total}</small></h3>
        {group.wrong > 0 && <p data-wrong style={{ "--g": group.wrong } as CSSProperties}><b>{group.wrong}</b><span>{group.missed}</span></p>}
        {group.right > 0 && <p style={{ "--g": group.right } as CSSProperties}><b>{group.right}</b><span>判对</span></p>}
      </div>)}
    </div>
    <dl className="bm-metrics">
      {metrics.map((row) => <div key={row.key} data-tone={row.tone} title={row.detail} style={{ "--v": Math.max(0, Math.min(1, row.value ?? 0)) } as CSSProperties}>
        <dd>{row.key === "f1" ? dec(row.value) : pct(row.value)}</dd><i aria-hidden="true" /><dt>{row.short}{row.part && <small>{row.part}</small>}</dt>
      </div>)}
    </dl>
  </section>;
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
