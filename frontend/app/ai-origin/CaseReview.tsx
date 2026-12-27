import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Download } from "lucide-react";
import { EvidenceCardItem, type EvidenceCard } from "@/components/EvidenceCards";
import { Pip } from "@/components/ui/Display";
import { ErrorState } from "@/components/ui/ReasoningUI";
import { api, apiErrorMessage, API_BASE, apiAccessHeaders } from "@/lib/api";
import { downloadBlob } from "@/lib/local-vision";
import type { Report } from "./Findings";
import styles from "./origin.module.css";
const root = "/v1/ai-origin";
const labels = {
  confirmed: "采纳",
  rejected: "驳回",
  needs_more: "修订待复核",
};
const tips = {
  locate: "原件定位",
  source: "来源与时间线",
  limits: "分歧与缺口",
};
type Tip = keyof typeof tips;
type Decision = keyof typeof labels;
type Item = { id: number; title: string; status: string };
type Entry = Item & {
  versions: Record<
    Tip,
    {
      sha256: string;
      suggestion: string;
      reading: string;
      result_sha256: string;
      cards: EvidenceCard[];
    }
  >;
  history: {
    id: number;
    decision: Decision;
    reviewer: string;
    at: string;
    note: string;
    sha256: string;
    tip: Tip;
  }[];
};
export default function CaseReview({
  caseId,
  report,
  combined,
}: {
  caseId: string;
  report?: Report;
  combined?: { job: string; sha: string };
}) {
  const [items, setItems] = useState<Item[]>([]),
    [entry, setEntry] = useState<Entry>(),
    [tip, setTip] = useState<Tip>("locate"),
    [reviewer, setReviewer] = useState(""),
    [note, setNote] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const scope = "?case_id=" + caseId;
  const url = root + "/archives";
  const v = entry?.versions[tip];
  const latest = entry?.history[0];
  useEffect(() => {
    const c = new AbortController();
    api<Item[]>(url + scope, { signal: c.signal })
      .then(setItems)
      .catch((e) => {
        if (!c.signal.aborted) setError(apiErrorMessage(e, "归档暂不可用"));
      });
    return () => c.abort();
  }, [url, scope]);
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(apiErrorMessage(e, "操作未完成，请刷新后重试"));
    } finally {
      setBusy(false);
    }
  }
  function show(item: Entry) {
    setEntry(item);
    setTip(item.history[0]?.tip || "locate");
    setNote("");
    setItems((rows) => [item, ...rows.filter((r) => r.id !== item.id)]);
  }
  async function load(id: number) {
    show(await api<Entry>(`${url}/${id}${scope}`));
  }
  function archive(revision: number) {
    if (!report) return;
    void action(async () => {
      const { id } = await api<{ id: number }>(
        `${root}/runs/${report.run_id}/archive${scope}`,
        {
          method: "POST",
          body: JSON.stringify({
            revision,
            result_sha256:
              revision === 1 ? report.result_sha256 : combined?.sha,
          }),
        },
      );
      await load(id);
    });
  }
  function review(decision: Decision) {
    if (!entry || !v) return;
    void action(async () =>
      show(
        await api<Entry>(`${url}/${entry.id}/reviews${scope}`, {
          method: "POST",
          body: JSON.stringify({
            reviewer,
            note,
            decision,
            tip,
            version: v.sha256,
            previous: latest?.id || 0,
          }),
        }),
      ),
    );
  }
  return <section className="ev-records" aria-label="案件归档与人工复核">
    <header>
      <h2>案件归档与人工复核</h2>
      {report && <div className="ev-tools">
        <button type="button" className="button-secondary" disabled={busy} onClick={() => archive(1)}>归档本地版 V1</button>
        {combined?.job === report.run_id && <button type="button" className="button-primary" disabled={busy} onClick={() => archive(2)}>归档联合版 V2</button>}
      </div>}
    </header>
    <p className={styles.quiet}>归档只保存报告和摘要，请另行保管原件。最新复核为采纳的记录，才能在律师建议与初稿里引用。</p>
    {error && <ErrorState message={error} />}
    {items.length > 0 && <div className="ev-record-list" role="group" aria-label="本案来源报告">{items.map((a) => <button type="button" className="ev-record" key={a.id} disabled={busy} aria-pressed={entry?.id === a.id}
      onClick={() => { if (entry?.id === a.id) setEntry(undefined); else void action(() => load(a.id)); }}>
      <Pip tone={a.status === "confirmed" ? "ok" : "near"} /><strong>{a.title}</strong><em>{a.status === "confirmed" ? "已采纳" : "待复核"}</em><small>证据 #{a.id}</small>
    </button>)}</div>}
    {entry && v && <div className={styles.review}>
      <div className={styles.evidence}>
        <header><h3>{entry.title}</h3><button type="button" className="btn sm" disabled={busy} onClick={() => action(async () => {
          const r = await fetch(`${API_BASE}${url}/${entry.id}/report${scope}`, { headers: apiAccessHeaders(), cache: "no-store" });
          if (!r.ok) throw Error();
          downloadBlob(await r.blob(), `origin-case-${entry.id}.html`);
        })}><Download />归档报告</button></header>
        {v.cards.map((card, index) => <EvidenceCardItem key={card.id} card={card} open={index === 0} />)}
        <p>{v.reading}</p>
        <dl className="ev-dl"><div><dt>结果 SHA-256</dt><dd><code>{v.result_sha256}</code></dd></div><div><dt>解释版本</dt><dd><code>{v.sha256.slice(0, 16)}</code></dd></div></dl>
      </div>
      <div className={styles.form}>
        <label className="field"><span>复核重点</span><select disabled={busy} value={tip} onChange={(e) => setTip(e.target.value as Tip)}>
          {Object.entries(tips).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select><small>{v.suggestion}</small></label>
        <label className="field"><span>复核人</span><input disabled={busy} maxLength={100} value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></label>
        <label className="field"><span>复核意见或修订理由</span><textarea rows={3} disabled={busy} placeholder="保留在复核历史里，不自动写入文书" value={note} maxLength={1500} onChange={(e) => setNote(e.target.value)} /></label>
        <div className="ev-side-acts">{(["confirmed", "needs_more", "rejected"] as const).map((d) => <button type="button" key={d} className={d === "confirmed" ? "button-primary" : "button-secondary"}
          disabled={busy || !note.trim() || !reviewer.trim()} onClick={() => review(d)}>{d === "needs_more" ? "保存修订" : d === "confirmed" ? "采纳当前版本" : "驳回"}</button>)}</div>
        <small className={styles.quiet}>保存修订或驳回后，新文书不能再引用旧版。复核历史会保留。</small>
        {entry.status === "confirmed" && <Link className="btn" href={`/counsel?case=${caseId}&evidence=${entry.id}`}>已采纳，去写律师建议<ArrowRight /></Link>}
      </div>
      {latest && <ol className="ev-log" aria-label="复核历史">{entry.history.map((h) => <li key={h.id}>
        <Pip tone={h.decision === "confirmed" ? "ok" : h.decision === "rejected" ? "none" : "near"} /><strong>{h.reviewer} · {labels[h.decision]}</strong>
        <time>{new Date(h.at + (/Z|[+-]\d\d:\d\d$/.test(h.at) ? "" : "Z")).toLocaleString("zh-CN")}</time>
        <p>{h.note}<br /><small>{tips[h.tip]} · {h.sha256}</small></p>
      </li>)}</ol>}
    </div>}
  </section>;
}
