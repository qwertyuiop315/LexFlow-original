import { useEffect, useState } from "react";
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
export default function DocumentFindings({
  doc,
  report,
  file,
}: {
  doc: Details;
  report: Report;
  file: File;
}) {
  const [source, setSource] = useState<string[]>([]);
  const [selected, setSelected] = useState(0);
  const [page, setPage] = useState(0);
  useEffect(() => {
    let open = true;
    file.text().then((t) => {
      if (open) setSource(t.replace(/\r\n?/g, "\n").split("\n"));
    });
    return () => {
      open = false;
    };
  }, [file]);
  const current = doc.units[selected];
  const size = 12;
  return (
    <>
      <div className={styles.summary}>
        <strong>{doc.filename} · 实验性分析</strong>
        <p>{report.card.observation}</p>
        <small>{report.card.limit}</small>
      </div>
      <div className={styles.stats}>
        <span>
          解析方式<b>{doc.parser}</b>
        </span>
        <span>
          {report.kind === "code" ? "函数数" : "段落数"}
          <b>{report.kind === "code" ? doc.functions : doc.units.length}</b>
        </span>
        <span>
          {report.kind === "code" ? (
            <>
              整份源码实验分数
              <b>
                {doc.file_score === null ? "未评分" : doc.file_score.toFixed(4)}
              </b>
            </>
          ) : (
            <>
              拒判段落
              <b>
                {doc.units.length - doc.eligible} / {doc.units.length}
              </b>
            </>
          )}
        </span>
      </div>
      {report.kind === "code" && (
        <p>
          函数级误报较多，已关闭局部评分。整份源码分数仅供实验，不能归因到某一函数。
          {doc.file_score != null &&
          doc.file_score > 0.2 &&
          doc.file_score < 0.8
            ? "本次文件分数处于拒判区间。"
            : ""}
        </p>
      )}
      {doc.parse_error && (
        <p role="alert">
          语法不完整或解析器不可用，定位可能不完整，已停用分数。
        </p>
      )}
      <p>
        <small>
          分数 ≥ 0.8 提示优先复核，≤ 0.2
          为弱线索。中间区间拒判。独立评测以整篇或整份源码为单位，局部判断尚未验证。
        </small>
      </p>
      <div className={styles.segments}>
        {doc.units.slice(page * size, (page + 1) * size).map((u, n) => (
          <button
            key={n}
            aria-pressed={selected === page * size + n}
            onClick={() => setSelected(page * size + n)}
          >
            <span>
              <strong>{u.label}</strong>　L{u.start}–{u.end}
              <small>{[...u.tags, u.reason].filter(Boolean).join(" · ")}</small>
            </span>
            <b>{u.score === null ? "未评分" : u.score.toFixed(4)}</b>
          </button>
        ))}
      </div>
      {doc.units.length > size && (
        <div className={styles.row}>
          <button
            disabled={!page}
            onClick={() => {
              setPage(page - 1);
              setSelected((page - 1) * size);
            }}
          >
            上一页
          </button>
          {page + 1} / {Math.ceil(doc.units.length / size)}
          <button
            disabled={(page + 1) * size >= doc.units.length}
            onClick={() => {
              setPage(page + 1);
              setSelected((page + 1) * size);
            }}
          >
            下一页
          </button>
        </div>
      )}
      {current && (
        <>
          <h3>原文定位 · {current.label}</h3>
          <pre className={styles.source}>
            {source
              .slice(current.start - 1, current.end)
              .map(
                (line, i) =>
                  `${current.start + i}  ${line.replace(/[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/g, (c) => "⟦U+" + c.charCodeAt(0).toString(16).toUpperCase() + "⟧")}`,
              )
              .join("\n")}
          </pre>
          <small>规范化片段 SHA-256</small>
          <code>{current.sha256}</code>
        </>
      )}
      <h3>复核建议</h3>
      <p>{report.card.alternative}</p>
      <p>{report.card.next}</p>
      <details>
        <summary>原件与结果摘要</summary>
        <small>原件</small>
        <code>{report.source_sha256}</code>
        <small>结果</small>
        <code>{report.result_sha256}</code>
        <small>实验模型</small>
        <code>{doc.model_sha256 || "未使用模型"}</code>
      </details>
    </>
  );
}
