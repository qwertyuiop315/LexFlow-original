import { useState, useEffect } from "react";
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
      cards: {
        id: string;
        observation: string;
        support: string;
        limit: string;
      }[];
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
  return (
    <section className={`${styles.panel} ${styles.review}`}>
      <div className={styles.row}>
        <h2>案件归档与人工复核</h2>
        {report && (
          <div className={styles.row}>
            <button
              className="button-secondary"
              disabled={busy}
              onClick={() => archive(1)}
            >
              归档本地版 V1
            </button>
            {combined?.job === report.run_id && (
              <button
                className="button-primary"
                disabled={busy}
                onClick={() => archive(2)}
              >
                归档联合版 V2
              </button>
            )}
          </div>
        )}
      </div>
      <p>
        归档保存报告和摘要，请另行保管原件。只有最新复核为采纳的记录可供律师工作台引用。
      </p>
      {error && <p role="alert">{error}</p>}
      {items.length > 0 && (
        <label className={styles.scope}>
          本案来源报告
          <select
            disabled={busy}
            value={entry?.id || ""}
            onChange={(e) => {
              const id = Number(e.target.value);
              if (id) void action(() => load(id));
              else setEntry(undefined);
            }}
          >
            <option value="">选择归档记录（{items.length}）</option>
            {items.map((a) => (
              <option key={a.id} value={a.id}>
                #{a.id}　{a.title}　
                {a.status === "confirmed" ? "已采纳" : "待复核"}
              </option>
            ))}
          </select>
        </label>
      )}
      {entry && v && (
        <>
          <div className={styles.row}>
            <b>
              证据 #{entry.id} · {entry.title}
            </b>
            <button
              className="button-secondary"
              disabled={busy}
              onClick={() =>
                action(async () => {
                  const r = await fetch(
                    `${API_BASE}${url}/${entry.id}/report${scope}`,
                    { headers: apiAccessHeaders(), cache: "no-store" },
                  );
                  if (!r.ok) throw Error();
                  downloadBlob(await r.blob(), `origin-case-${entry.id}.html`);
                })
              }
            >
              下载归档报告
            </button>
          </div>
          <small>结果 SHA-256　{v.result_sha256}</small>
          <div className={styles.cardList}>
            {v.cards.map((c) => (
              <article key={c.id}>
                <b>
                  {c.id}　{c.observation}
                </b>
                <p>支持范围　{c.support}</p>
                <small>判断边界　{c.limit}</small>
              </article>
            ))}
          </div>
          <p>其他解释　{v.reading}</p>
          <div className={styles.row}>
            <label className={styles.scope}>
              修订复核重点
              <select
                disabled={busy}
                value={tip}
                onChange={(e) => setTip(e.target.value as Tip)}
              >
                {Object.entries(tips).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <small>解释版本　{v.sha256.slice(0, 16)}</small>
          </div>
          <p className={styles.summary}>{v.suggestion}</p>
          <label className={styles.scope}>
            复核人
            <input
              disabled={busy}
              maxLength={100}
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
            />
          </label>
          <label className={styles.scope}>
            复核意见或修订理由
            <textarea
              rows={3}
              disabled={busy}
              placeholder="保留在复核历史中，不自动写入文书"
              value={note}
              maxLength={1500}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          <div className={styles.row}>
            {(["needs_more", "rejected", "confirmed"] as const).map((d) => (
              <button
                key={d}
                className={
                  d === "confirmed" ? "button-primary" : "button-secondary"
                }
                disabled={busy || !note.trim() || !reviewer.trim()}
                onClick={() => review(d)}
              >
                {d === "needs_more"
                  ? "保存修订"
                  : d === "confirmed"
                    ? "采纳当前版本"
                    : "驳回"}
              </button>
            ))}
          </div>
          <small>
            保存修订或驳回后，旧版立即停止供新文书引用。复核历史保留。
          </small>
          {entry.status === "confirmed" && (
            <p>
              <a href={`/counsel?case=${caseId}`}>
                已采纳 · 前往律师建议与初稿 →
              </a>
            </p>
          )}
          {latest && (
            <details open>
              <summary>复核历史 · {entry.history.length} 次</summary>
              {entry.history.map((h) => (
                <article key={h.id}>
                  <b>
                    #{h.id}　{labels[h.decision]} · {h.reviewer}
                  </b>
                  　
                  {new Date(
                    h.at + (/Z|[+-]\d\d:\d\d$/.test(h.at) ? "" : "Z"),
                  ).toLocaleString()}
                  <p>{h.note}</p>
                  <small>
                    {tips[h.tip]} · {h.sha256}
                  </small>
                </article>
              ))}
            </details>
          )}
        </>
      )}
    </section>
  );
}
