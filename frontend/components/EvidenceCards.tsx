"use client";

import { useState } from "react";
import { ChevronDown, FileSearch, ListChecks } from "lucide-react";
import styles from "./EvidenceCards.module.css";
import { api } from "@/lib/api";

export type Explanation = { original_sha256: string[]; reading: string; sha256: string; tip: string; suggestion: string; cards: {id: string; observation: string; support: string; limit: string}[] };

export function EvidenceCards({ report }: { report: Explanation }) {
  const [all, setAll] = useState(false);
  const cards = all ? report.cards : report.cards.slice(0, 3);
  return <section className={styles.panel} aria-label="版本化证据卡">
    <div className={styles.heading}><span className={styles.mark}><FileSearch size={19} aria-hidden /></span>
      <h4>检测证据卡</h4><span className={styles.count}>{report.cards.length} 张</span></div>
    <p className={styles.intro}>{report.reading}</p>
    <div className={styles.list}>{cards.map((c, i) => <details className={styles.card} key={c.id} open={i === 0}>
      <summary><span className={styles.id}>{c.id}</span><span>{c.observation}</span><ChevronDown size={16} aria-hidden /></summary>
      <dl className={styles.bounds}><div><dt>支持的判断</dt><dd>{c.support}</dd></div>
        <div><dt>不能据此判断</dt><dd>{c.limit}</dd></div></dl>
    </details>)}</div>
    {report.cards.length > 3 && <button className={styles.more} type="button" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "收起附加证据" : `查看其余 ${report.cards.length - 3} 张证据卡`}</button>}
    <div className={styles.advice}><ListChecks size={17} aria-hidden /><div><strong>复核建议</strong><p>{report.suggestion}</p></div></div>
    <details className={styles.version}><summary>解释版本 · SHA-256</summary><code>{report.sha256}</code></details>
  </section>;
}

export function LoadEvidenceCards({ path }: {path: string}) {
  const [report, setReport] = useState<Explanation>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function load() {
    setBusy(true); setError(false);
    try { setReport(await api<Explanation>(path)); } catch { setError(true); } finally { setBusy(false); }
  }
  return report ? <EvidenceCards report={report} /> : <><button className="button-secondary" disabled={busy} onClick={() => void load()}>
    {busy ? "正在校验原件…" : "查看指标、证据卡与判断边界"}</button>{error && <p role="alert">无法校验并读取解释，请检查检测记录后重试。</p>}</>;
}
