import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Pip } from "@/components/ui/Display";
import type { Tone } from "@/lib/tone";
import type { Report } from "./Findings";
import styles from "./origin.module.css";

export type Details = {
  filename: string;
  file_score: number | null;
  lines: number;
  functions: number;
  parser: string;
  parse_error: boolean;
  eligible: number;
  model: string | null;
  model_sha256: string | null;
  units: {
    label: string;
    start: number;
    end: number;
    score: number | null;
    reason: string;
    tags: string[];
    sha256: string;
  }[];
};

const SIZE = 12;
const INVISIBLE = /[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/g;
const scoreTone = (score: number | null): Tone => score === null ? "none" : score >= 0.8 ? "miss" : score <= 0.2 ? "ok" : "near";

export default function DocumentFindings({ doc, report, file }: { doc: Details; report: Report; file: File }) {
  const [source, setSource] = useState<string[]>([]);
  const [selected, setSelected] = useState(0);
  const [page, setPage] = useState(0);
  useEffect(() => {
    let open = true;
    void file.text().then((t) => { if (open) setSource(t.replace(/\r\n?/g, "\n").split("\n")); });
    return () => { open = false; };
  }, [file]);
  const current = doc.units[selected];
  const pages = Math.ceil(doc.units.length / SIZE);
  const code = report.kind === "code";
  function turn(next: number) { setPage(next); setSelected(next * SIZE); }

  return <section className={`ev-stage ${styles.findings}`} aria-label="文本与源码核验">
    <dl className="ev-facts">
      <div><dt>解析方式</dt><dd><small>{doc.parser}</small></dd></div>
      <div><dt>{code ? "函数" : "段落"}</dt><dd>{code ? doc.functions : doc.units.length}</dd></div>
      {code ? <div><dt>整份源码实验分数</dt><dd>{doc.file_score === null ? <small>未评分</small> : doc.file_score.toFixed(4)}</dd></div>
        : <div><dt>拒判段落</dt><dd>{doc.units.length - doc.eligible}<small> / {doc.units.length}</small></dd></div>}
    </dl>
    {code && <p>函数级误报较多，已关闭局部评分。整份源码分数仅供实验，不能归因到某一函数。
      {doc.file_score != null && doc.file_score > 0.2 && doc.file_score < 0.8 ? "本次文件分数处于拒判区间。" : ""}</p>}
    {doc.parse_error && <p className="ban" role="alert">语法不完整或解析器不可用，定位可能不完整，已停用分数。</p>}

    {doc.units.length > 0 && <div className={styles.units}>
      <div className={styles.unitList}>
        <div role="group" aria-label={code ? "函数" : "段落"}>{doc.units.slice(page * SIZE, (page + 1) * SIZE).map((u, n) => <button type="button" key={n} aria-pressed={selected === page * SIZE + n} onClick={() => setSelected(page * SIZE + n)}>
          <Pip tone={scoreTone(u.score)} />
          <span><strong>{u.label}</strong><small>第 {u.start}–{u.end} 行{[...u.tags, u.reason].filter(Boolean).map((note) => ` · ${note}`)}</small></span>
          <b>{u.score === null ? "未评分" : u.score.toFixed(4)}</b>
        </button>)}</div>
        {pages > 1 && <div className="ev-pager">
          <button type="button" className="icon-button" aria-label="上一页" disabled={!page} onClick={() => turn(page - 1)}><ChevronLeft /></button>
          <span>{page + 1} / {pages}</span>
          <button type="button" className="icon-button" aria-label="下一页" disabled={page + 1 >= pages} onClick={() => turn(page + 1)}><ChevronRight /></button>
        </div>}
      </div>
      {current && <div className={styles.source}>
        <h3>{current.label}</h3>
        <ol start={current.start}>{source.slice(current.start - 1, current.end).map((line, i) => <li key={i} value={current.start + i}>
          {line.replace(INVISIBLE, (c) => `⟦U+${c.charCodeAt(0).toString(16).toUpperCase()}⟧`) || " "}
        </li>)}</ol>
        <small>规范化片段 SHA-256 <code>{current.sha256}</code></small>
      </div>}
    </div>}
    <p className={styles.quiet}>分数 ≥ 0.8 提示优先复核，≤ 0.2 为弱线索，中间区间拒判。独立评测以整篇或整份源码为单位，局部判断尚未验证。</p>

    <section>
      <h3>复核建议</h3>
      <p>{report.card.next}</p>
      <p>{report.card.alternative}</p>
      <details className="ev-more"><summary>原件与结果摘要</summary><dl className="ev-dl">
        <div><dt>原件 SHA-256</dt><dd><code>{report.source_sha256}</code></dd></div>
        <div><dt>结果 SHA-256</dt><dd><code>{report.result_sha256}</code></dd></div>
        <div><dt>实验模型 SHA-256</dt><dd><code>{doc.model_sha256 || "未使用模型"}</code></dd></div>
      </dl></details>
    </section>
  </section>;
}
