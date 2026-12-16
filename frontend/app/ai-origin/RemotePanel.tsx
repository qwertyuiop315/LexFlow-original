import { useEffect, useState } from "react";
import { api, apiErrorMessage } from "@/lib/api";
import styles from "./origin.module.css";
const base = "/v1/ai-origin";
type Target = {
  provider: string;
  recipient: string;
  endpoint: string;
  retention: string;
};
export type Plan = {
  id: string;
  material_id: string;
  target: Target;
  text: string;
  first: number;
  last: number;
  characters: number;
  expires: number;
  purpose: string;
  excerpt_sha256: string;
};
type Receipt = {
  job: string;
  state: string;
  dispatched?: number;
  result?: { score: number; model?: string; low_confidence: boolean };
};
const labels: Record<string, string> = {
  preview: "尚未授权",
  queued: "已授权，等待发送",
  sending: "请求已提交，等待响应",
  completed: "片段复核已完成",
  expired: "授权已过期",
  uncertain: "发送结果未知，已停止重试",
  invalid: "响应不可用",
  blocked: "材料或配置变化，已阻止发送",
  rejected: "接收方拒绝请求",
  limited: "额度或频率受限",
  revoked: "已撤回授权",
};
export default function RemotePanel({
  file,
  scope,
  busy,
  run,
  approve,
  save,
  lock,
  onCombined,
}: {
  file: File;
  scope: string;
  busy: boolean;
  run?: string;
  approve: (p: Plan) => Promise<boolean>;
  save: (format: "combined" | "combined-report") => void;
  onCombined: (v: { job: string; sha: string }) => void;
  lock: (value: boolean) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [targets, setTargets] = useState<Target[]>([]),
    [provider, setProvider] = useState(""),
    [first, setFirst] = useState("1"),
    [last, setLast] = useState("1");
  const [plan, setPlan] = useState<Plan>(),
    [receipt, setReceipt] = useState<Receipt>(),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(false),
    [watch, setWatch] = useState(false);
  useEffect(() => {
    if (!opened) return;
    api<Target[]>(base + "/providers" + scope)
      .then(setTargets)
      .catch(() => setError("无法读取接收方配置"));
  }, [scope, opened]);
  const path = base + "/previews/" + plan?.id;
  useEffect(() => {
    if (!watch) return;
    let failures = 0;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const r = await api<Receipt>(path + scope, { cache: "no-store" });
        if (stopped) return;
        failures = 0;
        setReceipt(r);
        setError("");
        if (!["sending", "queued"].includes(r.state)) {
          setWatch(false);
          lock(false);
          return;
        }
      } catch {
        if (stopped) return;
        setError("暂时无法确认发送状态，请勿重复提交。");
        if (++failures >= 5) {
          setWatch(false);
          lock(false);
          setReceipt({ job: "", state: "uncertain" });
          return;
        }
      }
      timer = setTimeout(poll, 900);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [watch, path, scope, lock]);
  useEffect(() => {
    if (!run || receipt?.job !== run || receipt.state !== "completed") return;
    const ctrl = new AbortController();
    api<{ result_sha256: string }>(`${base}/runs/${run}/combined${scope}`, {
      signal: ctrl.signal,
    })
      .then((r) => {
        if (!ctrl.signal.aborted)
          onCombined({ job: run, sha: r.result_sha256 });
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError("联合报告核验未完成");
      });
    return () => ctrl.abort();
  }, [run, receipt, scope, onCombined]);
  async function preview() {
    setError("");
    setLoading(true);
    lock(true);
    try {
      const m = await api<{ id: string }>(
        base + "/materials" + scope + (scope ? "&" : "?") + "document=1",
        { method: "POST", body: file },
      );
      setPlan(
        await api<Plan>(base + "/previews" + scope, {
          method: "POST",
          body: JSON.stringify({
            material_id: m.id,
            filename: file.name,
            provider,
            first: Number(first),
            last: Number(last),
          }),
        }),
      );
    } catch (e) {
      setError(apiErrorMessage(e, "无法生成预览"));
    } finally {
      setLoading(false);
      lock(false);
    }
  }
  async function withdraw() {
    try {
      const r = await api<Receipt>(path + "/revoke" + scope, {
        method: "POST",
      });
      setWatch(false);
      lock(false);
      setReceipt(r);
      setError("");
    } catch {
      setError("撤回未确认，请重新查询。");
    }
  }
  function reset() {
    setPlan(undefined);
    setReceipt(undefined);
    setError("");
  }
  return (
    <details
      onToggle={(e) => setOpened(e.currentTarget.open)}
      className={styles.remote}
      open={plan ? true : undefined}
    >
      <summary>可选 · 授权片段复核{watch ? "（进行中）" : ""}</summary>
      {!plan ? (
        <>
          <p>
            默认仅在本地核验。选择中文自然行，含空行计数，至少 80 个汉字，最多
            5000 字符。
          </p>
          {targets.length === 0 ? (
            <small>未配置可用接收方。可继续本地核验。</small>
          ) : (
            <fieldset disabled={busy || loading}>
              <label>
                接收方
                <select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value)}
                >
                  <option value="">请选择服务</option>
                  {targets.map((t) => (
                    <option key={t.provider} value={t.provider}>
                      {t.recipient}
                    </option>
                  ))}
                </select>
              </label>
              <div>
                <label>
                  起始行
                  <input
                    type="number"
                    min="1"
                    value={first}
                    onChange={(e) => setFirst(e.target.value)}
                  />
                </label>
                <label>
                  结束行
                  <input
                    type="number"
                    min="1"
                    value={last}
                    onChange={(e) => setLast(e.target.value)}
                  />
                </label>
              </div>
              <button
                className="button-secondary"
                disabled={!provider}
                onClick={preview}
              >
                本地预览外发片段
              </button>
            </fieldset>
          )}
        </>
      ) : (
        <>
          <p>
            <b>{plan.target.recipient}</b> · {plan.purpose}
            <br />
            {plan.target.endpoint}
          </p>
          <small>
            第 {plan.first}–{plan.last} 行 · {plan.characters} 字符 · 1
            次请求，费用以服务协议为准。
            <br />
            保留说明　{plan.target.retention}
          </small>
          {!watch && !receipt && (
            <>
              <pre>{plan.text}</pre>
              <small>
                只发送以上片段。授权截至{" "}
                {new Date(plan.expires * 1000).toLocaleTimeString()}
                。发送后无法保证召回。
                {plan.characters < 300 ? " 短文本结果需谨慎解读。" : ""}
              </small>
              <div className={styles.row}>
                <button
                  className="button-primary"
                  disabled={busy}
                  onClick={async () => {
                    lock(true);
                    const ok = await approve(plan);
                    if (!ok) setError("授权提交未确认，请核查状态。");
                    setWatch(true);
                  }}
                >
                  授权一次并行核验
                </button>
                <button
                  className="button-secondary"
                  disabled={busy}
                  onClick={withdraw}
                >
                  拒绝发送
                </button>
              </div>
            </>
          )}
          <p role="status">
            {receipt ? labels[receipt.state] : watch ? "查询发送记录…" : ""}
            {receipt?.dispatched && receipt.state === "revoked"
              ? " · 请求已提交，无法召回，后续结果将丢弃。"
              : ""}
          </p>
          {receipt?.state === "uncertain" && !receipt.dispatched && !watch && (
            <button
              className="button-secondary"
              onClick={() => {
                lock(true);
                setWatch(true);
              }}
            >
              重新查询
            </button>
          )}
          {(watch ||
            (receipt?.state === "uncertain" && !receipt.dispatched)) && (
            <button className="button-secondary" onClick={withdraw}>
              撤回授权
            </button>
          )}
          {receipt?.result && (
            <>
              <strong>片段原始分数　{receipt.result.score}</strong>
              <p>
                仅反映所选片段的生成特征，不代表全文 AI
                占比。同模型重复测量不构成独立佐证。
                {receipt.result.low_confidence ? "服务商提示置信度较低。" : ""}
              </p>
              <small>{receipt.result.model}</small>
              {run === receipt.job && (
                <div className={styles.row}>
                  <button
                    className="button-secondary"
                    onClick={() => save("combined-report")}
                  >
                    版本 2 报告
                  </button>
                  <button
                    className="button-secondary"
                    onClick={() => save("combined")}
                  >
                    版本 2 JSON
                  </button>
                </div>
              )}
            </>
          )}
          {receipt && !watch && (
            <button
              className="button-secondary"
              disabled={busy}
              onClick={reset}
            >
              重新选择片段
            </button>
          )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
