"use client";

import { useState, type ReactNode } from "react";
import { ChevronDown, FileSearch } from "lucide-react";
import styles from "./EvidenceCards.module.css";
import { api } from "@/lib/api";

export type EvidenceCard = { id: string; observation: string; support: string; limit: string; details?: string[] };
export type Explanation = { original_sha256: string[]; reading: string; sha256: string; tip: string; suggestion: string; cards: EvidenceCard[] };

/** 一张证据卡：观测写在标题，能支持什么、不能说明什么分两栏。标题前面默认写编号，也可以写依据的种类。 */
export function EvidenceCardItem({ card, label = card.id, open }: { card: EvidenceCard; label?: string; open?: boolean }) {
  return <details className={styles.card} open={open}>
    <summary><b>{label}</b><span>{card.observation}</span><ChevronDown aria-hidden="true" /></summary>
    <dl><div><dt>支持的判断</dt><dd>{card.support}</dd></div><div><dt>不能据此判断</dt><dd>{card.limit}</dd></div></dl>
    {!!card.details?.length && <ul className={styles.details} aria-label="明细">{card.details.map((line, at) => <li key={at}>{line}</li>)}</ul>}
  </details>;
}

export function EvidenceCards({ report, action, children }: { report: Explanation; action?: ReactNode; children?: ReactNode }) {
  const [all, setAll] = useState(false);
  const cards = all ? report.cards : report.cards.slice(0, 3);
  return <section className={styles.panel} aria-label="版本化证据卡">
    <header><h3>检测证据卡</h3><small>{report.cards.length} 张</small></header>
    <p>{report.reading}</p>
    <div className={styles.list}>{cards.map((card, index) => <EvidenceCardItem key={card.id} card={card} open={index === 0} />)}</div>
    {report.cards.length > 3 && <button type="button" className="btn quiet sm" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "收起" : `查看其余 ${report.cards.length - 3} 张`}</button>}
    <div className={styles.advice}><strong>复核建议</strong><p>{report.suggestion}</p></div>
    {action && <div className={styles.action}>{action}</div>}
    {children}
    <details className={`ev-more ${styles.version}`}><summary>解释版本 SHA-256</summary><code>{report.sha256}</code></details>
  </section>;
}

export function LoadEvidenceCards({ path }: { path: string }) {
  const [report, setReport] = useState<Explanation>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function load() {
    setBusy(true); setError(false);
    try { setReport(await api<Explanation>(path)); } catch { setError(true); } finally { setBusy(false); }
  }
  if (report) return <EvidenceCards report={report} />;
  return <div className={styles.load}>
    <button type="button" className="button-secondary" disabled={busy} onClick={() => void load()}><FileSearch />{busy ? "正在校验原件" : "查看证据卡与判断边界"}</button>
    {error && <p className="ban bad" role="alert">无法校验并读取解释，请检查检测记录后重试。</p>}
  </div>;
}
