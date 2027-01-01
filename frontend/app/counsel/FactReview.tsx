"use client";

import { useState } from "react";
import { ArrowUpRight, LocateFixed } from "lucide-react";
import styles from "./counsel.module.css";

export type Fact = {
  key: string; case_id: number; evidence_id: number; card_id: string; review_id: number;
  version: string; result_hash: string; observation: string; support: string; limit: string;
  metrics: { name: string; value: string; unit: string; side: string; denominator: string }[];
  locations: { side: string; label?: string; path: string; start: number; end: number; file_hash?: string; snapshot_hash: string }[];
  history_evidence?: { direction: "supports" | "refutes" | "unlinked"; scope: string; issue_id: number | null; issue_title: string };
};

export type Finding = { line: number; key: string; state: "exact" | "verify" | "conflict"; message: string };

export function citation(fact: Fact) {
  return "证据 #" + fact.evidence_id + " · " + fact.card_id;
}

/** Keep paragraph boundaries stable if a lawyer pastes several lines in one box. */
export function ParagraphEditor({ text, busy, update }: {
  text: string; busy: boolean; update: (next: string) => void;
}) {
  const [blocks, setBlocks] = useState(() => text.split("\n\n"));
  return <div className={styles.blocks}>{blocks.map((block, i) =>
    <label key={i}>第 {i + 1} 段
      <textarea value={block} disabled={busy} rows={Math.max(3, Math.min(10, block.split("\n").length + 1))}
        maxLength={Math.max(0, 50000 - text.length + block.length)}
        onChange={event => {
          const next = blocks.slice();
          next[i] = event.target.value;
          setBlocks(next);
          update(next.join("\n\n"));
        }} />
    </label>
  )}</div>;
}

/** The link is an entry to the original record, never an automatic verdict. */
export function AnnotatedLine({ line, facts, select }: {
  line: string; facts: Fact[]; select: (key: string) => void;
}) {
  // Bind each number to its own citation, including full-width numbers.
  // Avoid a false link when a line mixes two evidence cards.
  const segments = line.split(/(?=证据\s*[#＃]\s*[0-9０-９]+)/);
  return <p>{segments.map((segment, index) => {
    const ref = segment.match(/^证据\s*[#＃]\s*([0-9０-９]+)\s*·\s*([SＳ][0-9０-９]+)/);
    const fact = ref && facts.find(f => f.key === (ref[1] + ":" + ref[2]).normalize("NFKC"));
    if (!ref || !fact) return segment;
    const body = segment.slice(ref[0].length);
    return <span key={index}>{ref[0]}
      {body.split(/([-+＋－]?[0-9０-９]+(?:[.．][0-9０-９]+)?[ \t]*[%％‰]?)/).map((part, i) =>
        i % 2 ? <button type="button" key={i} className={styles.inline} onClick={() => select(fact.key)}
          aria-label={part.trim() + "，查看" + citation(fact)}>{part}</button> : part
      )}
    </span>;
  })}</p>;
}

export function FactPanel({ facts, active, select, insert, busy, checked }: {
  facts: Fact[]; active: string; select: (key: string) => void;
  insert: (fact: Fact) => void; busy: boolean; checked: boolean;
}) {
  const fact = facts.find(item => item.key === active) || facts[0];
  if (!fact) return null;
  return <section className={styles.source} aria-label="技术事实与出处" tabIndex={-1} id="counsel-fact">
    <header>
      <h3>技术事实与出处</h3>
      <select aria-label="切换证据卡" value={fact.key} onChange={event => select(event.target.value)}>
        {facts.map(item => <option key={item.key} value={item.key}>{citation(item)} · {item.metrics[0].name}</option>)}
      </select>
    </header>
    <p>{fact.observation}</p>
    {fact.history_evidence && <>
      {fact.history_evidence.issue_id && <b>关联争点 #{fact.history_evidence.issue_id} · {fact.history_evidence.issue_title}</b>}
      <p>{fact.history_evidence.scope}</p>
    </>}
    <small>复核 #{fact.review_id} · 解释版本 {fact.version.slice(0,12)} · {checked ? "已复查来源版本" : "起草时的记录，出稿前请重新检查"}</small>
    {fact.metrics.map((metric, i) => metric.denominator &&
      <small key={i}>{metric.side} {metric.name} {metric.value}{metric.unit}，分母为{metric.denominator}</small>
    )}
    {fact.locations.map((loc,i) => <span key={i}>
      <b>代表位置 {loc.side}{loc.label && " · "+loc.label} </b><code>{loc.path}:{loc.start}{loc.end !== loc.start ? "–" + loc.end : ""}</code>
    </span>)}
    <details><summary>支持范围、判断边界与版本</summary>
      <p>{fact.support}</p><p>{fact.limit}</p><p>报告 SHA-256　{fact.result_hash}</p>
      {fact.locations.map((loc,i) => <p key={i}>{loc.side}{loc.label && " · "+loc.label} 快照　{loc.snapshot_hash}
        {loc.file_hash && <><br/>文件　{loc.file_hash}</>}</p>)}
    </details>
    <footer>
      <button className="btn sm" type="button" disabled={busy} onClick={() => insert(fact)}>插入原始观测</button>
      <a className="btn sm quiet" target="_blank" rel="noopener noreferrer"
        href={"/software-comparison?case=" + fact.case_id + (fact.card_id==="S28"?"&history=":fact.card_id==="S27"?"&match=":"&evidence=") + fact.evidence_id}>
        {fact.card_id==="S28"?"回查演变记录":"回查比对报告"}<ArrowUpRight />
      </a>
    </footer>
  </section>;
}

export function Findings({ findings, facts, locate, select }: {
  findings: Finding[]; facts: Fact[]; locate: (line: number) => void; select: (key: string) => void;
}) {
  const flagged = findings.filter(item => item.state !== "exact");
  const matched = findings.length - flagged.length;
  if (!findings.length) return null;
  return <section className={styles.findings} aria-label="逐行核对">
    <strong>技术观测核对</strong>
    <p>{matched} 处与卡片相符，{flagged.length} 处需复核。仍须核对判断依据与结论。</p>
    {flagged.map((item, index) => <div data-state={item.state} key={index}>
      <p>{item.message}</p>
      <button type="button" className="btn sm quiet" onClick={() => locate(item.line)}>
        <LocateFixed />定位第 {item.line} 行
      </button>
      {facts.some(f => f.key === item.key) && <button type="button" className="btn sm quiet"
        onClick={() => select(item.key)}>查看原值</button>}
    </div>)}
  </section>;
}
