"use client";

import { useState } from "react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import styles from "./DossierPanel.module.css";

const statuses = { candidate: "待晋级", active: "已晋级", failed: "未达标", invalid: "已失效", empty: "未训练" };
export type Transfer = {
  contribute: boolean; receive: boolean; version: number; status: keyof typeof statuses;
  donors: number[]; recipients: number[]; expires_at: string | null; expired: boolean;
  metrics: null | { cases: number; min_delta: number; train_pairs: number; test_pairs: number; baseline: number; candidate: number; passed: boolean; reason: string };
};
export type TransferAction = "consent" | "train" | "promote" | "clear";
const pct = (value: number) => value.toLocaleString("zh-CN", { style: "percent", maximumFractionDigits: 1 });

// Do not fetch a directory of cases, put IDs in a URL or save the selection locally.
function parseIds(text: string, caseId: number, minimum: 1 | 3) {
  if (!/^[1-9]\d*(?:(?:\s*[,，、]\s*|\s+)[1-9]\d*)*$/.test(text.trim())) return null;
  const ids = text.trim().split(/[\s,，、]+/).map(Number);
  return ids.length >= minimum && ids.length <= 8 && new Set(ids).size === ids.length &&
    !ids.includes(caseId) && ids.every(id => id <= 2147483647) ? ids : null;
}

export function TransferPanel({ transfer, caseId, pending, localEnabled, localActive, stale, onTransfer }: {
  transfer: Transfer; caseId: number; pending: boolean; localEnabled: boolean; localActive: boolean;
  stale: boolean; onTransfer: (action: TransferAction, values?: object) => void;
}) {
  const [input, setInput] = useState("");
  const ids = parseIds(input, caseId, 3);
  const [editing, setEditing] = useState(false);
  const [targets, setTargets] = useState(transfer.recipients?.join("，") ?? "");
  const [days, setDays] = useState("30");
  const recipients = parseIds(targets, caseId, 1);
  const validDays = /^[1-9]\d{0,2}$/.test(days) && Number(days) <= 365;
  const confirm = useConfirmation();
  const { contribute, receive, version, status, metrics, donors } = transfer;
  const { expired, expires_at: until } = transfer;
  async function consent(outgoing: boolean, incoming: boolean, description: string, scope?: { recipients: number[]; days: number }) {
    const revoke = (!outgoing && (contribute || (expired && incoming === receive))) || (!incoming && receive);
    if (await confirm({ title: `确认更改案件 #${caseId} 的跨案授权？`, description,
      tone: revoke ? "destructive" : "default", confirmLabel: revoke ? "确认撤销" : "确认授权" })) {
      onTransfer("consent", { contribute: outgoing, receive: incoming, confirmed: true, ...scope });
    }
  }
  async function authorize() {
    if (!recipients || !validDays || !localEnabled || pending) return;
    const reset = contribute ? "本次将替换整个原授权范围，依赖原授权的版本将失效。" : "";
    await consent(true, receive, `仅允许案件 ${recipients.join("、")} 使用本案当前及后续标注的排序特征，自确认起 ${days} 天有效。${reset}请确认授权范围与脱敏副本已核对。`,
      { recipients, days: Number(days) });
  }
  async function train() {
    if (ids && await confirm({ title: `为案件 #${caseId} 训练跨案排序？`, confirmLabel: "确认训练",
      description: `仅在本机使用来源案件 ${ids.join("、")} 已授权的排序特征。请核对编号、使用目的与授权范围。评测通过后仍需手动晋级。` })) {
      onTransfer("train", { donors: ids });
    }
  }
  async function switchModel(promote: boolean) {
    if (await confirm(promote ? {
      title: `晋级跨案 V${version}？`, confirmLabel: "确认晋级",
      description: "仅对本案后续本地审查中的引文组排序。请先核对来源及评测结果。已生成报告保持原序。",
    } : {
      title: "清除本案的跨案版本？", tone: "destructive", confirmLabel: "确认清除版本",
      description: "后续审查使用本案排序或基线。保留跨案授权和历史报告，重新训练时需再次选择来源。",
    })) onTransfer(promote ? "promote" : "clear", promote ? { version } : {});
  }
  if (!Array.isArray(transfer.recipients)) return <p className={styles.warn}>请同步更新后端，以使用限定范围的跨案授权。</p>;
  if (stale && !receive && !contribute && !expired) return null;
  return <section aria-label="跨案件排序学习" className={styles.card}>
    <div className={styles.toolbar}>
      <strong>跨案件排序学习 · 本案 #{caseId}</strong>
      <span className={styles.muted}>提供特征 {contribute ? "已授权" : expired ? "已失效" : "关闭"} · 接收学习 {receive ? "已授权" : "关闭"}</span>
    </div>
    {stale ? <div className={styles.line}>
      <p className={styles.warn}>材料已变更，跨案学习已停用。</p>
      <button type="button" className="btn quiet sm" disabled={pending}
        onClick={() => consent(false, false, "撤销本案全部跨案授权并清除跨案版本。依赖本案的其他版本将失效。")}>撤销全部跨案授权</button>
    </div> : <>
      <p className={styles.muted}>提供与接收需分别授权。仅在本机使用脱敏后的排序特征，不传递问题、引文或案名。请先核对授权范围。跨案排序仅用于本地审查，模型复核始终使用本案排序或基线。</p>
      <div className={styles.entry}>
        <div className={styles.toolbar}>
          <strong>向指定案件提供特征</strong>
          <div className={styles.line}>
            {!editing && <button type="button" className="btn quiet sm" disabled={pending || !localEnabled}
              onClick={() => setEditing(true)}>{contribute ? "变更范围或续期" : "允许提供特征"}</button>}
            {(contribute || expired) && <button type="button" className="btn quiet sm" disabled={pending}
              onClick={() => consent(false, receive, "清除本案提供授权，依赖该授权的版本将失效。本案标注和接收设置保持不变。")}>{expired ? "清除失效授权" : "停止提供特征"}</button>}
          </div>
        </div>
        {!localEnabled && <span className={styles.muted}>提供特征前须开启本案学习。</span>}
        {expired && <p role="status" className={styles.warn}>授权已过期或原授权未限定接收范围，已停止提供。请重新指定接收案件和期限。</p>}
        {contribute && <div className={styles.line}>
          <span>仅限案件 {transfer.recipients.join("、")}</span>
          {until && <span>有效至 <time dateTime={until}>{new Date(until).toLocaleString("zh-CN", { timeZoneName: "short" })}</time></span>}
        </div>}
        {editing && <div className={styles.stack}>
          <p className={styles.muted}>仅填 1 至 8 个已存在的其他案件编号，以逗号或空格分隔。授权涵盖有效期内本案已有和新增的标注。</p>
          <div className={styles.pair}>
            <label className={styles.stack}>接收案件编号
              <input autoComplete="off" spellCheck={false} value={targets} maxLength={100} disabled={pending}
                aria-invalid={!!targets && !recipients} placeholder="例如 12，34" onChange={e => setTargets(e.target.value)} />
            </label>
            <label className={styles.stack}>有效天数（1 至 365 天）
              <input autoComplete="off" value={days} inputMode="numeric" disabled={pending}
                aria-invalid={!validDays} onChange={e => setDays(e.target.value)} />
            </label>
          </div>
          {targets && !recipients && <p className={styles.warn} role="alert">请核对接收编号数量和格式，不能重复或包含本案。</p>}
          {!validDays && <p className={styles.warn} role="alert">有效天数须为 1 至 365 的整数。</p>}
          <div className={styles.line}>
            <button type="button" className="btn sm" disabled={pending || !recipients || !validDays} onClick={authorize}>核对授权范围</button>
            <button type="button" className="btn quiet sm" disabled={pending}
              onClick={() => { setEditing(false); setTargets(transfer.recipients.join("，")); setDays("30"); }}>取消编辑</button>
          </div>
        </div>}
        {contribute && <p className={styles.muted}>到期、续期、变更范围或增删修改本案标注，均会使依赖该授权的版本失效。</p>}
      </div>
      <div className={styles.review}>
        <strong>从其他案件学习</strong>
        <button type="button" className="btn quiet sm" disabled={pending}
          onClick={() => consent(contribute, !receive, receive ? "清除本案跨案版本，保留历史报告。向其他案件提供特征的有效授权不变。" :
            "允许本案从指定且已授权给本案的来源学习引文排序。此操作不会授权本案提供特征。")}>{receive ? "停止接收学习" : "允许接收学习"}</button>
      </div>
      {receive && <div className={styles.entry}>
        {localActive && <p className={styles.warn}>本案排序版本优先。请先回滚至基线，再使用跨案排序。</p>}
        {status === "empty" ? <>
          <p>输入 3 至 8 个已授权来源的案件编号，以逗号或空格分隔。每案至少一对正负标注，引文不能跨案重复。请勿输入案名。</p>
          <div className={styles.ask}>
            <input aria-label="来源案件编号" autoComplete="off" spellCheck={false} value={input} maxLength={180}
              aria-invalid={!!input && !ids} disabled={pending} placeholder="例如 12，34，56" onChange={e => setInput(e.target.value)} />
            <button type="button" className="btn sm" disabled={!ids || pending || localActive} onClick={train}>跨案训练并评测</button>
          </div>
          {input && !ids && <p className={styles.warn} role="alert">请核对编号数量和格式，不能重复或包含本案。</p>}
        </> : <>
          <div className={styles.toolbar}>
            <strong>跨案 V{version} · {statuses[status]}</strong>
            {donors.length > 0 && <span>来源案件 {donors.join("、")}</span>}
          </div>
          {status === "invalid" ? <p className={styles.warn}>来源授权已到期、范围改变或来源材料及标注已变化。已停用跨案排序，请清除版本后重新选择来源。</p> : metrics && <>
            <div className={styles.line}>
              <span>{metrics.cases} 个来源案 · 总计 {metrics.train_pairs} 对 · 逐案留出共评测 {metrics.test_pairs} 对</span>
              <span>基线 {pct(metrics.baseline)}</span><strong>跨案 {pct(metrics.candidate)}</strong>
            </div>
            <p className={metrics.min_delta < 0 ? styles.warn : styles.muted}>各案相对基线的最小变化为 {(100 * metrics.min_delta).toLocaleString("zh-CN", { maximumFractionDigits: 2, signDisplay: "exceptZero" })} 个百分点。</p>
            <p className={styles.muted}>{metrics.reason} 结果仅反映引文排序偏好。</p>
          </>}
          <div className={styles.line}>
            {status === "candidate" && metrics?.passed && <button type="button" className="btn sm" disabled={pending || localActive}
              onClick={() => switchModel(true)}>晋级跨案 V{version}</button>}
            <button type="button" className="btn quiet sm" disabled={pending} onClick={() => switchModel(false)}>清除跨案版本</button>
          </div>
        </>}
      </div>}
    </>}
  </section>;
}
