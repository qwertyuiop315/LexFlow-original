"use client";

import { useState } from "react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import styles from "./DossierPanel.module.css";

const statuses = { candidate: "候选", active: "使用中", retired: "曾启用", rejected: "未达标" };
const labels = { accept: "采纳", reject: "驳回", correct: "纠正" };
export type LearningLabel = keyof typeof labels | null;
type Version = {
  id: number; created_at: string; status: keyof typeof statuses;
  metrics: { train_pairs: number; test_pairs: number; baseline: number; current: number;
    candidate: number; passed: boolean; reason: string };
};
export type Learning = {
  enabled: boolean; positive: number; negative: number; hard: number; pairs: number;
  archive: { id: string; label: keyof typeof labels; created_at: string }[];
  topics: number; active: number; versions: Version[];
};
export type LearningAction = "consent" | "forget" | "label" | "train" | "promote" | "rollback";
export type LearningControls = {
  learning: Learning; pending: boolean;
  onLearn: (action: LearningAction, body?: object) => void;
};
export const rankName = (id: number) => id ? `V${id}` : "基线";
const pct = (value: number) => value.toLocaleString("zh-CN", { style: "percent", maximumFractionDigits: 1 });

export function LearningPanel({ learning, pending, onLearn, stale }: LearningControls & { stale?: boolean }) {
  const [consent, setConsent] = useState(false);
  const confirm = useConfirmation();
  const { enabled, positive, negative, hard, pairs, topics, active, versions } = learning;
  const enough = topics >= 3 && pairs >= 3;
  async function revoke() {
    if (await confirm({ title: "撤回本案学习授权？", tone: "destructive", confirmLabel: "确认撤回",
      description: "清除本案的排序标签、样本和本案训练版本。独立的跨案接收设置和已接收版本保留。如本案曾提供跨案特征，依赖本案的版本将失效。原始材料和独立的事实纠错反馈不受影响。" })) {
      onLearn("consent", { enabled: false, confirmed: true });
    }
  }
  async function forget(id: string) {
    if (await confirm({ title: "删除历史标签？", tone: "destructive", confirmLabel: "确认删除",
      description: "删除该条历史标签并清除本案训练版本。跨案接收设置和已接收版本保留。" })) onLearn("forget", { id });
  }
  async function switchVersion(action: "rollback" | "promote", version: number) {
    const name = rankName(version);
    if (await confirm({ title: `${action === "promote" ? "晋级" : "回滚至"}${name}？`, confirmLabel: "确认切换",
      description: `后续审查使用${name}对本案引文分组排序。请先核对评测样本和指标，启用本案版本将清除跨案版本，历史报告的引文顺序不变。` })) {
      onLearn(action, { version });
    }
  }
  return <section className={styles.card} aria-label="本案排序学习">
    <div className={styles.toolbar}>
      <strong>本案排序学习</strong>
      {enabled && <button type="button" className="btn quiet sm" disabled={pending} onClick={revoke}>撤回授权并清除学习记录</button>}
    </div>
    {stale ? <p className={styles.warn}>学习已停用，旧材料的标签和版本不能继续用于审查。可在此撤回授权。</p> :
      !enabled ? <div className={styles.stack}>
        <p className={styles.muted}>默认关闭。单独授权后可标注引文组，手动训练本案的本地排序模型。学习过程不外发数据，不使用事实纠错反馈，不改变案件事实。撤回会清除样本和版本，保留报告生成时的顺序。</p>
        <div className={styles.line}>
          <label className={styles.line}><input type="checkbox" checked={consent} disabled={pending}
            onChange={e => setConsent(e.target.checked)} />同意仅在本案保存标注、训练和评测排序模型</label>
          <button type="button" className="btn sm" disabled={!consent || pending}
            onClick={() => onLearn("consent", { enabled: true, confirmed: true })}>开启本案学习</button>
        </div>
      </div> : <div className={styles.stack}>
        <div className={styles.line}>
          <strong>本案模型当前排序 · {rankName(active)}</strong>
          <span>正例 {positive} · 负例 {negative} · 困难样本 {hard}</span>
          <span>已配对问题 {topics} · 偏好对 {pairs}</span>
        </div>
        <p className={styles.muted}>请优先核对有分歧的引文组。采纳记为正例，驳回记为负例，纠正表示引文匹配错误，记为困难负例。修改或删除原标签会清除训练版本。新增标签需重新评测候选。</p>
        <div className={styles.line}>
          <button type="button" className="btn sm" disabled={pending || !enough} onClick={() => onLearn("train")}>本地训练并评测</button>
          {!!active && <button type="button" className="btn quiet sm" disabled={pending} onClick={() => switchVersion("rollback", 0)}>回滚至基线</button>}
          <span className={styles.muted}>至少 3 个独立问题，每题各有正例和负例。请避免跨题重复引文，留出未参与历史训练的问题用于评测。</span>
        </div>
        {learning.archive.length > 0 && <details className={styles.card}>
          <summary>已移出报告列表的标签（{learning.archive.length}）</summary>
          {learning.archive.map(item => <div key={item.id} className={styles.toolbar}>
            <span>{labels[item.label]} · {item.id.slice(0, 10)} · {new Date(item.created_at).toLocaleString("zh-CN")}</span>
            <button type="button" className="btn quiet sm" disabled={pending} onClick={() => forget(item.id)}>删除历史标签</button>
          </div>)}
        </details>}
        {versions.length > 0 && <p className={styles.muted}>以下为训练时预留样本的偏好对排序准确率。样本较少时结果可能波动，达标后须手动晋级。</p>}
        {[...versions].sort((a, b) => b.id - a.id).map(({id, created_at, status, metrics: m}) => <div className={styles.entry} key={id}>
          <div className={styles.toolbar}>
            <div className={styles.line}>
              <strong>{rankName(id)} · {statuses[status]}</strong>
              <time className={styles.muted} dateTime={created_at}>{new Date(created_at).toLocaleString("zh-CN")}</time>
              <span>训练 {m.train_pairs} 对 · 评测 {m.test_pairs} 对</span>
            </div>
            {status === "candidate" && m.passed && <button type="button" className="btn sm" disabled={pending}
              onClick={() => switchVersion("promote", id)}>晋级 {rankName(id)}</button>}
            {status === "retired" && <button type="button" className="btn quiet sm" disabled={pending}
              onClick={() => switchVersion("rollback", id)}>回滚至 {rankName(id)}</button>}
          </div>
          <div className={styles.line}>
            <span>基线 {pct(m.baseline)}</span><span>当时启用 {pct(m.current)}</span><strong>候选 {pct(m.candidate)}</strong>
            <span className={m.passed ? styles.muted : styles.badge}>{m.reason}</span>
          </div>
        </div>)}
      </div>}
  </section>;
}

export function LabelControls({ learning, pending, onLearn, label, reportIndex, findingIndex }: LearningControls & {
  label: LearningLabel; reportIndex: number; findingIndex: number;
}) {
  const confirm = useConfirmation();
  async function change(next: LearningLabel) {
    if (label && learning.versions.length && !await confirm({
      title: "清除排序版本并更新标签？", tone: "destructive", confirmLabel: "确认更新",
      description: "更改已有标签会清除本案训练版本。跨案接收设置和已接收版本保留。请用更新后的标注重新训练。",
    })) return;
    onLearn("label", { label: next, report_index: reportIndex, finding_index: findingIndex });
  }
  return <div className={styles.line} role="group" aria-label={`第 ${findingIndex + 1} 组排序反馈`}>
    <span className={styles.muted}>排序反馈</span>
    <div className={styles.tabs}>
      {(Object.keys(labels) as (keyof typeof labels)[]).map(value => <button type="button" key={value}
        aria-pressed={label === value} disabled={pending || label === value} onClick={() => change(value)}>{labels[value]}</button>)}
      {label && <button type="button" disabled={pending} onClick={() => change(null)}>删除标签</button>}
    </div>
  </div>;
}
