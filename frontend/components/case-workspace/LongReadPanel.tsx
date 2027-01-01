"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpen, Pause, Play, RefreshCw } from "lucide-react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { api, apiErrorMessage } from "@/lib/api";
import styles from "./LongReadPanel.module.css";

export type ReadMode = "checking" | "short" | "long" | "active";
type Plan = {
  snapshot: string; characters: number; documents: number; segments: number;
  estimated_tokens: number; estimated_calls: number; limit: number; requires_reading: boolean;
};
const labels = {
  ready: "等待续读", running: "处理中", paused: "已暂停", budget: "已达预算",
  failed: "本段未完成", stale: "材料已变更", cancelled: "已取消",
  completed: "分段整理完成", partial: "需补充核验",
};
type Run = Plan & {
  id: number; status: keyof typeof labels; done: number; covered: number;
  calls: number; tokens: number; max_calls: number; max_tokens: number;
  fallback: number; facts: number; message: string;
};
type Props = {
  caseId: number; unitId: number; disabled: boolean; onMode: (mode: ReadMode) => void;
  onReload: (options?: { silent?: boolean }) => Promise<boolean>;
};

const initialLimit = 6000;
const fmt = (n: number) => n.toLocaleString("zh-CN");
const finished = (r: Run) => r.status === "completed" || r.status === "partial";
const active = (r: Run) => !finished(r) && r.status !== "cancelled" && r.status !== "stale";
const canStep = (r: Run) => r.status === "ready";
const post = (body?: unknown) => ({ method: "POST", body: JSON.stringify(body) });
const defaultBudget = (p: Plan) => ({ max_calls: p.estimated_calls, max_tokens: p.estimated_tokens });

export default function LongReadPanel({ caseId, unitId, disabled, onMode, onReload }: Props) {
  const root = `/cases/${caseId}/work-units/${unitId}/reading`;
  const [plan, setPlan] = useState<Plan | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [limit, setLimit] = useState(String(initialLimit));
  const [budget, setBudget] = useState({ max_calls: 0, max_tokens: 0 });
  const [loading, setLoading] = useState(true);
  const [driving, setDriving] = useState(false);
  const [error, setError] = useState("");
  const [stopping, setStopping] = useState(false);
  const confirm = useConfirmation();
  const generation = useRef(0);
  const stop = useRef(false);
  const [manual, setManual] = useState(false);
  const short = plan && !plan.requires_reading && !manual;
  const ongoing = run && active(run) ? run : null;
  const mode = ongoing || driving ? "active" : !plan ? "checking" : short ? "short" : "long";
  useEffect(() => { onMode(mode); }, [mode, onMode]);

  function fail(e: unknown) {
    setError(apiErrorMessage(e, "没有拿到进度。请先刷新进度，再决定是否续读。"));
  }

  async function check(size: number) {
    const current = ++generation.current;
    setLoading(true);
    setError("");
    try {
      const { run: last } = await api<{ run: Run | null }>(root);
      if (current !== generation.current) return;
      setRun(last);
      if (last && active(last)) {
        setLimit(String(last.limit));
        setBudget({ max_calls: last.max_calls, max_tokens: last.max_tokens });
        setPlan(last);
      } else {
        const next = await api<Plan>(root + "/plan", post({ limit: size }));
        if (current !== generation.current) return;
        setPlan(next);
        setLimit(String(next.limit));
        setBudget(defaultBudget(next));
      }
    } catch (e) {
      if (current === generation.current) { setPlan(null); fail(e); }
    } finally {
      if (current === generation.current) setLoading(false);
    }
  }

  useEffect(() => {
    void check(initialLimit);
    // A started request can commit after navigation. Never start the next
    // segment from a page that no longer owns this case.
    return () => { generation.current++; };
  }, [root]);

  async function drive(action: "start" | "resume" | "cancel" | "step") {
    if (!plan || loading || driving || disabled) return;
    if (action === "cancel" && !await confirm({
      title: "取消本次分段整理？", description: "取消后本任务无法续读。需要保留进度时，请选择暂停。",
      confirmLabel: "确认取消任务", cancelLabel: "保留进度", tone: "destructive",
    })) return;
    const current = ++generation.current;
    stop.current = false;
    setDriving(true);
    setError("");
    try {
      let next = run;
      if (action === "start") {
        next = await api<Run>(root + "/start", post({ ...budget, limit: plan.limit, snapshot: plan.snapshot }));
      } else if (action !== "step" && run) {
        next = await api<Run>(`${root}/${run.id}/${action}`, post(action === "resume" ? budget : undefined));
      }
      while (current === generation.current && next) {
        setRun(next);
        if (!canStep(next) || action === "cancel") break;
        // Finish the in-flight request before pausing. The server persists
        // each accepted range, including the final one before a pause.
        const pause = stop.current;
        next = await api<Run>(`${root}/${next.id}/${pause ? "pause" : "step"}`, post());
        if (pause) {
          if (current === generation.current) setRun(next);
          break;
        }
      }
      if (current !== generation.current || !next) return;
      if (!active(next)) {
        await check(plan.limit);
        if (generation.current !== current + 1) return;
        setDriving(false);
        setStopping(false);
        const refreshed = await onReload({ silent: true });
        if (!refreshed && current + 1 === generation.current) setError("任务状态已保存，请刷新页面同步案件。");
      }
    } catch (e) {
      if (current === generation.current) fail(e);
    } finally {
      if (current === generation.current) {
        setDriving(false);
        setStopping(false);
      }
    }
  }

  if (loading) return <p role="status">正在核对脱敏材料与上次进度…</p>;
  if (short && !ongoing && !error) {
    return <details className="fold">
      <summary>查看材料预检</summary>
      {run && <p>{labels[run.status]} · {run.message}</p>}
      <p>{plan.documents} 份材料，共 {fmt(plan.characters)} 字符。可单次整理，关键事实最多 12 条。</p>
      <button className="btn quiet sm" type="button" disabled={disabled} onClick={() => setManual(true)}>
        事实较多，改用分段整理
      </button>
    </details>;
  }
  const dirty = Boolean(plan && Number(limit) !== plan.limit);
  const invalid = !Number.isInteger(Number(limit)) || Number(limit) < 512 || Number(limit) > 10000;
  const validBudget = Number.isSafeInteger(budget.max_calls) && budget.max_calls > (ongoing?.calls ?? 0) && budget.max_calls <= 100000
    && Number.isSafeInteger(budget.max_tokens) && budget.max_tokens > (ongoing?.tokens ?? 0) && budget.max_tokens <= 2000000000;
  const resumable = ongoing && !canStep(ongoing) && ongoing.status !== "running";
  const progress = run && run.characters > 0 ? Math.min(100, Math.floor(100 * run.covered / run.characters)) : 0;
  const showSettings = plan && !driving && ((!short && !ongoing) || resumable);

  return <section className={styles.panel} aria-label="分段整理">
    <header>
      <h3><BookOpen size={19} />分段整理</h3>
      {manual && !ongoing && !driving && <button className="btn quiet sm" type="button"
        onClick={() => setManual(false)}>返回单次整理</button>}
      {!driving && <button className="btn quiet sm" type="button" onClick={() => void check(initialLimit)}>
        <RefreshCw />刷新进度
      </button>}
    </header>
    {run && <div className={styles.progress}>
      <div role="status"><strong>{driving && canStep(run) ? "正在整理" : labels[run.status]}</strong> · 已处理 {run.done} / {run.segments} 段</div>
      <progress aria-label="已处理字符占比" value={run.covered} max={run.characters || 1} />
      <p>{run.status === "stale" ? "旧版覆盖" : "覆盖"} {fmt(run.covered)} / {fmt(run.characters)} 字符（{progress}%） · {fmt(run.facts)} 条候选事实</p>
      <p>调用 {run.calls} / {run.max_calls} 次 · 预算用量 {fmt(run.tokens)} / {fmt(run.max_tokens)} Token</p>
      {run.message && <p>{run.message}</p>}
      {run.fallback > 0 && <strong className={styles.warning}>
        备用解析仅提供摘录。请逐段对照原文，不能视为完整模型审阅。
      </strong>}
    </div>}
    {error && <p role="alert" className={styles.warning}>{error}</p>}
    {showSettings && <div className={styles.settings}>
      <p>{plan.documents} 份脱敏材料 · {fmt(plan.characters)} 字符 · 预计 {plan.segments} 段</p>
      <p>初始预计调用 {plan.estimated_calls} 次，预留 {fmt(plan.estimated_tokens)} Token。补读另计，实际费用以服务商为准。</p>
      <div className={styles.fields}>
        {!ongoing && <label>每段字符上限<input type="number" min={512} max={10000} value={limit}
          onChange={event => setLimit(event.target.value)} /></label>}
        <label>总调用上限<input type="number" min={1} max={100000} value={budget.max_calls || ""}
          onChange={event => setBudget({ ...budget, max_calls: Number(event.target.value) })} /></label>
        <label>总 Token 上限<input type="number" min={1} max={2000000000} value={budget.max_tokens || ""}
          onChange={event => setBudget({ ...budget, max_tokens: Number(event.target.value) })} /></label>
      </div>
      {invalid && <p>每段上限须为 512 至 10,000 的整数。</p>}
      {!validBudget && <p>总上限须为大于已用量的整数，最多 10 万次调用、20 亿 Token。</p>}
      <p>仅处理已确认脱敏副本。达到预算后暂停，可调整总上限续读。离开页面后需返回续读。</p>
    </div>}
    <div className={styles.actions}>
      {driving && <button className="btn" type="button" disabled={stopping} onClick={() => {
        stop.current = true;
        setStopping(true);
      }}><Pause />{stopping ? "本段结束后暂停" : "暂停整理"}</button>}
      {!driving && plan && !ongoing && !short && (dirty
        ? <button className="btn" type="button" disabled={invalid} onClick={() => void check(Number(limit))}>重新估算</button>
        : <button className="button-primary" type="button" disabled={invalid || !validBudget || disabled} onClick={() => void drive("start")}>
          <Play />{run && finished(run) ? "重新分段整理" : "开始分段整理"}
        </button>)}
      {!driving && plan && ongoing && <>
        {ongoing.status === "running" ? <p>本段仍在执行，请稍后刷新进度。</p> :
          <button className="button-primary" type="button" disabled={disabled || Boolean(resumable && !validBudget)}
            onClick={() => void drive(resumable ? "resume" : "step")}><Play />继续整理</button>}
        <button className="btn quiet" type="button" disabled={disabled} onClick={() => void drive("cancel")}>取消任务</button>
      </>}
    </div>
  </section>;
}
