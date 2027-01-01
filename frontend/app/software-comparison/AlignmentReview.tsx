import { useState } from "react";
import styles from "./desk.module.css";

const labels = {
  match: "保留", insert: "插入", delete: "删除", change: "改写", move: "移动", uncovered: "未覆盖",
};
type Kind = keyof typeof labels;
type Range = { lines: [number, number]; bytes: [number, number]; tokens: number };
type Side = "left" | "right";
type Edit = { kind: Kind } & Record<Side, Range | null>;
type Preview = Partial<Record<Side, [number, string][]>>;
type Pair = Record<Side, [string, number]> & {
  ends: [number, number]; sha256: [string, string]; tokens: number; fingerprint: string; edits: Edit[];
};
export type Alignment = {
  version: string; excluded_windows: number; candidates: number; pairs: Pair[]; partial: boolean; reasons: string[];
  filters: { upstream: number; repeated: number; simple: number }; matched_tokens: [number, number];
};

function location(span: Range | null) {
  if (!span) return "—";
  const [first, last] = span.lines;
  return <span title={`字节范围 [${span.bytes.join(", ")})`}>L{first}{first !== last && `–${last}`} · {span.tokens} 词元</span>;
}

function sourceKind(edits: Edit[], side: Side, n: number) {
  // On mixed lines a change takes precedence over any unchanged prefix or suffix.
  const hits = edits.filter(e => {
    const lines = e[side]?.lines;
    return lines && n >= lines[0] && n <= lines[1];
  });
  return hits.find(e => e.kind !== "match")?.kind ?? hits[0]?.kind;
}

export function AlignmentReview({ data, previews }: { data: Alignment; previews?: Preview[] }) {
  const [selected, setSelected] = useState(0);
  const pair = data.pairs[selected];
  const preview = previews?.[selected];
  return <section className={styles.stack} aria-label="改写定位">
    <header className={styles.row}><h3>改写定位 · {data.pairs.length} 段近似对应</h3>
      <small>仅 C / Python · {data.version}</small></header>
    <p>保留词元按对应区间统计。插入、删除、移动和改写部分均不计入。与连续窗口可能重合，请勿相加。</p>
    {data.partial && <p className="ban">覆盖不完整 · {data.reasons.join("；")}</p>}
    <small>候选函数对 {data.candidates} · 已过滤上游语句 {data.filters.upstream}、重复语句 {data.filters.repeated}、弱候选 {data.filters.simple}、与改动重合或跨越不完整语句的连续窗口 {data.excluded_windows}</small>
    {!pair ? <p>本次未定位到近似片段。请一并检查解析覆盖和连续窗口结果。</p> : <>
      {data.pairs.length > 1 && <label className="field"><span>选择近似片段</span>
        <select value={selected} onChange={e => setSelected(Number(e.target.value))}>
          {data.pairs.map((item, i) => <option key={item.fingerprint} value={i}>
            {i+1} · {item.left.join(":")} ↔ {item.right.join(":")} · {item.tokens} 词元
          </option>)}
        </select>
      </label>}
      <div className={styles.windows} key={pair.fingerprint}>
        {(["left", "right"] as const).map((side, index) => <div key={side}>
          <strong>{index ? "B" : "A"}　{pair[side][0]} · L{pair[side][1]}–{pair.ends[index]}</strong>
          {preview?.[side] && <pre tabIndex={0} aria-label={index ? "作品 B 改写预览" : "作品 A 改写预览"}>
            {preview[side].map(([line, text]) => {
              const kind = sourceKind(pair.edits, side, line);
              return <span key={line} data-edit={kind}><i>{line}</i><b>{kind && labels[kind]}</b>{text}</span>;
            })}
          </pre>}
        </div>)}
      </div>
      <small>{preview ? "每侧从起始行起最多预览 40 行，每行显示前 300 字。同一行有多种变化时优先标出改动，以区间明细为准。" : "归档仅保留位置和摘要。重新提交相同原件可查看源码。"}</small>
      <details className="ev-more"><summary>区间明细 · 保留 {pair.tokens} 个词元</summary>
        <table className={styles.edits}>
          <thead><tr><th>类型</th><th>作品 A</th><th>作品 B</th></tr></thead>
          <tbody>{pair.edits.map((edit, i) => <tr key={i}><th>{labels[edit.kind]}</th>
            <td>{location(edit.left)}</td><td>{location(edit.right)}</td></tr>)}</tbody>
        </table>
        <p>片段摘要 <code>{pair.fingerprint}</code></p>
        {pair.sha256.map((digest, i) => <p key={i}>{i ? "B" : "A"} 文件 SHA-256 <code>{digest}</code></p>)}
      </details>
    </>}
  </section>;
}
