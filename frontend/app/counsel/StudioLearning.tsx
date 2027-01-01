"use client";

import { useState } from "react";
import css from "./studio/studio.module.css";
import { useConfirmation } from "@/components/ConfirmationProvider";

type Version = {
  id: number;
  trained: number;
  tips: string[];
  eligible: boolean;
  wins: number;
};
type Sample = { id: string; at: string; split: "dev" | "train" };
type Props = {
  data: {
    samples: Sample[];
    versions: Version[];
    train: number;
    dev: number;
    active: number | null;
  };
  save: (payload: Record<string, unknown>) => Promise<void>;
  busy: boolean;
  before: string;
  after: string;
};

const offline = String.raw`$batch = @('--batch','D:\review\approved','--corpus','D:\holdout\p14','--p15-corpus','D:\holdout\p15')
$run = @('--model','D:\models\base','--out','D:\runs\style01')
python scripts/p20_lora.py audit @batch
if ($LASTEXITCODE -ne 0) { throw '签批核对失败' }
python scripts/p20_lora.py train @batch @run --confirm-offline-training
if ($LASTEXITCODE -ne 0) { throw '训练失败' }
python scripts/p20_lora.py verify @batch @run`;

export default function StudioLearning({
  data,
  save,
  busy,
  before,
  after,
}: Props) {
  const confirm = useConfirmation();
  const [draft, setDraft] = useState("");
  const [edit, setEdit] = useState("");
  const [split, setSplit] = useState("train");
  const [authorized, setAuthorized] = useState(false);
  const [redacted, setRedacted] = useState(false);
  const [error, setError] = useState("");
  function change(a: string, b: string) {
    setDraft(a);
    setEdit(b);
    setAuthorized(false);
    setRedacted(false);
    setError("");
  }
  async function run(action: string, fields: Record<string, unknown> = {}) {
    setError("");
    try {
      await save({ action, ...fields });
      if (action === "add") change("", "");
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败，请重新核对。");
    }
  }
  async function remove(action: "delete" | "revoke", id: string | number) {
    const sample = action === "revoke";
    if (
      await confirm({
        title: sample ? "撤销这对样本？" : `删除版本 V${id}？`,
        description: sample
          ? "依赖该训练样本的版本将删除。撤销验证样本会重新评估所有版本，未通过的版本将停用。"
          : "若版本正在使用，会立即停用。已保存的样本会保留。",
        tone: "destructive",
        confirmLabel: sample ? "确认撤销" : "确认删除",
      })
    )
      await run(action, { id });
  }
  if (!data) return null;
  return (
    <div
      role="region"
      aria-label="写作偏好学习"
      style={{ display: "grid", gap: 12, minWidth: 0 }}
    >
      <div className={css.bar} aria-live="polite">
        <strong>
          {data.active ? `已启用 V${data.active}` : "写作偏好未启用"}
        </strong>
        <span>
          训练 {data.train} 对 · 验证 {data.dev} 对
        </span>
        {data.active && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void run("disable")}
          >
            停用偏好
          </button>
        )}
      </div>
      <small>
        启用后，本工作台后续起草会参考写作偏好，跨案件生效。仅保存风格差值、去重指纹和授权记录。模型权重微调另走离线签批。
      </small>
      <div className={css.bar}>
        <button
          type="button"
          disabled={busy || !before || !after || before === after}
          onClick={() => change(before, after)}
        >
          带入本次原稿和修改稿
        </button>
        <button
          type="button"
          disabled={busy || (!draft && !edit)}
          onClick={() => change("", "")}
        >
          清空输入
        </button>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit,minmax(min(100%,230px),1fr))",
          gap: 10,
        }}
      >
        <label>
          脱敏原稿
          <textarea
            rows={5}
            value={draft}
            maxLength={8192}
            disabled={busy}
            placeholder="请先删除姓名、案号等可识别内容"
            onChange={(e) => change(e.target.value, edit)}
          />
        </label>
        <label>
          脱敏修改稿
          <textarea
            rows={5}
            value={edit}
            maxLength={8192}
            disabled={busy}
            placeholder="保留事实与依据，只调整分段、句式或措辞"
            onChange={(e) => change(draft, e.target.value)}
          />
        </label>
      </div>
      <label>
        样本用途
        <select
          value={split}
          disabled={busy}
          onChange={(e) => {
            setSplit(e.target.value);
            setAuthorized(false);
          }}
        >
          <option value="train">训练写作偏好</option>
          <option value="dev">仅验证 · 请选择与训练无关的独立材料</option>
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          disabled={busy}
          checked={authorized}
          onChange={(e) => setAuthorized(e.target.checked)}
        />{" "}
        已获授权将这对文本用于本工作台跨案件风格
        {split === "train" ? "学习" : "验证"}
      </label>
      <label>
        <input
          type="checkbox"
          disabled={busy}
          checked={redacted}
          onChange={(e) => setRedacted(e.target.checked)}
        />{" "}
        已逐字核对脱敏，确认不含当事人身份、商业秘密及其他敏感信息
      </label>
      <div className={css.bar}>
        <button
          type="button"
          disabled={
            busy ||
            !authorized ||
            !redacted ||
            !draft.trim() ||
            !edit.trim() ||
            draft === edit ||
            draft.length > 8192 ||
            edit.length > 8192
          }
          onClick={() =>
            void run("add", {
              before: draft,
              after: edit,
              split,
              authorized,
              redacted,
            })
          }
        >
          添加{split === "train" ? "训练" : "验证"}样本
        </button>
        <button
          type="button"
          className={css.primary}
          disabled={busy || data.train < 2 || data.dev < 1}
          onClick={() => void run("train")}
        >
          训练新版本
        </button>
      </div>
      {(draft.length > 8192 || edit.length > 8192) && (
        <small>请将每份文本精简至 8192 字以内。</small>
      )}
      {error && <div role="alert">{error}</div>}
      <small>
        至少 2 对训练、1
        对验证。验证统计模型选中修改稿的次数，平局计为未命中。超过一半才可手动启用。小样本结果仅供参考，无法衡量法律准确性。
      </small>
      {data.versions
        .slice()
        .reverse()
        .map((v) => (
          <div
            key={v.id}
            style={{ borderTop: "1px solid #d9e2de", paddingTop: 8 }}
          >
            <div className={css.bar}>
              <strong>V{v.id}</strong> 训练 {v.trained} 对 · 验证命中 {v.wins}/
              {data.dev}
              {data.active === v.id ? (
                <strong>使用中</strong>
              ) : v.eligible ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void run("activate", { id: v.id })}
                >
                  {data.active && data.active > v.id ? "回滚至" : "启用"} V
                  {v.id}
                </button>
              ) : (
                <span>验证未通过</span>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => void remove("delete", v.id)}
              >
                删除版本
              </button>
            </div>
            <small>{v.tips.join(" · ")}</small>
          </div>
        ))}
      {!!data.samples.length && (
        <details>
          <summary>管理样本（{data.samples.length}）</summary>
          <div style={{ overflowY: "auto", maxHeight: 240 }}>
            {data.samples
              .slice()
              .reverse()
              .map((s) => (
                <div key={s.id} className={css.bar}>
                  <small>
                    {s.split === "train" ? "训练" : "验证"} · {s.id.slice(0, 6)}{" "}
                    · {new Date(s.at).toLocaleString("zh-CN")}
                  </small>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void remove("revoke", s.id)}
                  >
                    撤销样本
                  </button>
                </div>
              ))}
          </div>
        </details>
      )}
      <details>
        <summary>离线 LoRA 微调 · 仅限已签批的独立数据</summary>
        <p>
          本页样本无法导出到权重。请参照 docs/learning-evaluation.md
          准备双人复核数据、完成签批并固定信任指纹。
          配置离线环境后，在 backend 目录替换示例路径运行 PowerShell 命令。
        </p>
        <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {offline}
        </pre>
        <small>
          适配器仅保存在指定输出目录。核验结果供离线复审，工作台不会自动加载。
        </small>
      </details>
    </div>
  );
}
