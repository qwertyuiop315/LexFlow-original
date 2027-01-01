"use client";

import { useEffect, useRef, useState } from "react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import styles from "./StudioTemplates.module.css";

type WordSummary = {
  sections: number;
  fields: number;
  images: number;
  tables: number;
  numbering: boolean;
  groups: { kind: "header" | "body" | "footer"; start: number; end: number }[];
};

function LayoutInfo({ info }: { info: WordSummary }) {
  const labels = { header: "页眉", body: "正文与表格", footer: "页脚" };
  return (
    <aside className={styles.layoutInfo} aria-label="Word 版式摘要">
      <strong>Word 版式</strong>
      <span>
        {info.sections || 1} 节 · {info.tables} 个表格 · {info.images} 处图片 ·{" "}
        {info.fields} 处页码或节号域{info.numbering ? " · 已保留编号定义" : ""}
      </span>
      <details>
        <summary>查看各部分的编辑行号</summary>
        <ol>
          {info.groups.map((part, i) => (
            <li key={i}>
              {labels[part.kind]} · 第 {part.start}
              {part.end !== part.start ? `–${part.end}` : ""} 行
            </li>
          ))}
        </ol>
        <small>
          相同的页眉或页脚只编辑一次。纯文字预览不显示图片、编号、制表位及页码域，请导出
          Word 核对分页和页码。
        </small>
      </details>
      {info.images > 0 && (
        <small>
          模板会保存内嵌图片。请确认图片及裁剪区域内均无敏感信息，谨慎共享含印章的模板。
        </small>
      )}
    </aside>
  );
}

type Template = {
  id: string;
  title: string;
  category: string;
  body: string;
  prompt: string;
  version: number;
  builtin: boolean;
  word: boolean;
  fields: string[];
  history?: Template[];
  layoutSummary?: WordSummary | null;
};
export type TemplateData = {
  items: Template[];
  default: string;
  prompts: Record<string, string>;
};
type Props = {
  data: TemplateData;
  spaceId: string;
  caseId: number | null;
  save: (payload: Record<string, unknown>) => Promise<void>;
  busy: boolean;
  source: string;
  onPick: (id: string) => void;
  selected: string;
};
const empty = {
  id: "",
  title: "",
  category: "我的模板",
  body: "{{正文}}",
  prompt: "",
  version: 0,
  word: false,
  copy_from: "",
};

function asBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("无法读取文件。"));
    reader.readAsDataURL(file);
  });
}

export default function StudioTemplates({
  data,
  spaceId,
  caseId,
  save,
  busy,
  source,
  onPick,
  selected,
}: Props) {
  const confirm = useConfirmation();
  const [draft, setDraft] = useState<typeof empty | null>(null);
  const [changes, setChanges] = useState<Record<string, string>>({});
  const [file, setFile] = useState<File | null>(null);
  const [filter, setFilter] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  const previous = useRef<string[] | null>(null);
  const locked = busy || reading;
  useEffect(() => {
    const added =
      previous.current &&
      data?.items.find((t) => !previous.current!.includes(t.id));
    if (added) {
      previous.current = null;
      onPick(added.id);
    }
  }, [data, onPick]);
  if (!data) return null;
  const current = data.items.find((t) => t.id === selected) ?? data.items[0];
  const sourceTemplate = data.items.find(
    (t) => t.id === (draft?.id || draft?.copy_from),
  );
  const layoutConflict = Boolean(
    draft?.word &&
      sourceTemplate &&
      draft.body.split("\n").length !== sourceTemplate.body.split("\n").length,
  );
  const layers = [
    ["personal", "个人提示词"],
    ["style", "写作风格"],
  ];
  if (spaceId) layers.push([`space:${spaceId}`, "本工作区提示词"]);
  if (caseId) layers.push([`case:${caseId}`, `案件 #${caseId} 提示词`]);
  const options = data.items.filter(
    (t) =>
      t.id === current.id ||
      `${t.category} ${t.title}`
        .toLowerCase()
        .includes(filter.trim().toLowerCase()),
  );
  async function run(payload: Record<string, unknown>, notice: string) {
    setError("");
    setMessage("");
    try {
      await save(payload);
      setMessage(notice);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败，请重试。");
      return false;
    }
  }
  function edit(t?: Template, copy = false) {
    setMessage("");
    setError("");
    setFile(null);
    setDraft(
      !t
        ? empty
        : {
            id: copy ? "" : t.id,
            title: copy ? `${t.title.slice(0, 75)} 副本` : t.title,
            category: t.category,
            body: t.body,
            prompt: t.prompt,
            version: t.version,
            word: t.word,
            copy_from: copy ? t.id : "",
          },
    );
  }
  async function submit() {
    if (!draft) return;
    setReading(true);
    try {
      const upload = file ? { docx: await asBase64(file) } : {};
      if (!draft.id) previous.current = data.items.map((t) => t.id);
      if (await run({ action: "save", ...draft, ...upload }, "已保存模板。")) {
        if (draft.id) onPick(draft.id);
        setDraft(null);
        setFile(null);
        setFilter("");
      } else previous.current = null;
    } catch {
      setError("无法读取文件，请重新选择。");
    } finally {
      setReading(false);
    }
  }
  async function remove() {
    if (
      await confirm({
        title: `删除「${current.title}」？`,
        description:
          "模板及全部版本会一并删除。若它是默认模板，将恢复自由起草。",
        tone: "destructive",
        confirmLabel: "删除模板",
      })
    ) {
      if (
        await run(
          { action: "delete", id: current.id, version: current.version },
          "已删除模板。",
        )
      )
        onPick(current.id === data.default ? "plain" : data.default);
    }
  }
  async function savePrompts() {
    const keys = layers.map(([key]) => key).filter((key) => key in changes);
    const values = Object.fromEntries(keys.map((k) => [k, changes[k]]));
    if (await run({ action: "prompts", values }, "已保存提示词。"))
      setChanges((old) =>
        Object.fromEntries(
          Object.entries(old).filter(([key]) => !keys.includes(key)),
        ),
      );
  }
  async function learnStyle() {
    if (
      await confirm({
        title: "提取并应用写作风格？",
        description:
          "将所选文本交给本地服务分析分段、语气和引用习惯，覆盖个人风格提示词。仅保存规则摘要，对所有工作区生效。",
        confirmLabel: "提取并应用",
      })
    ) {
      if (await run({ action: "style", source }, "已更新风格，可继续修改。"))
        setChanges((old) => {
          const next = { ...old };
          delete next.style;
          return next;
        });
    }
  }
  return (
    <section aria-label="模板与提示词" className={styles.panel}>
      <details open>
        <summary>分层提示词与写作风格</summary>
        <div className={styles.panel}>
          <small>
            个人和风格设置对本工作台全部案件生效。起草时还会合并当前工作区、案件及模板要求。清空后保存可取消。请勿写入敏感信息。
          </small>
          <div className={styles.grid}>
            {layers.map(([key, label]) => (
              <label className="field" key={key}>
                {label}
                <textarea
                  rows={3}
                  maxLength={1200}
                  disabled={locked}
                  placeholder={
                    key === "personal"
                      ? "如，先列待核事实，再按争点逐项回应"
                      : "未设置"
                  }
                  value={changes[key] ?? data.prompts[key] ?? ""}
                  onChange={(e) =>
                    setChanges({ ...changes, [key]: e.target.value })
                  }
                />
              </label>
            ))}
          </div>
          <div className="row">
            <button
              type="button"
              className="btn sm primary"
              disabled={locked || !layers.some(([key]) => key in changes)}
              onClick={savePrompts}
            >
              保存提示词
            </button>
            <button
              type="button"
              className="btn sm"
              disabled={locked || !source.trim()}
              onClick={learnStyle}
            >
              从所选文本提取风格
            </button>
          </div>
        </div>
      </details>
      {!draft ? (
        <>
          <div className={styles.grid}>
            <label className="field">
              查找模板
              <input
                value={filter}
                placeholder="名称或类别"
                onChange={(e) => setFilter(e.target.value)}
              />
            </label>
            <label className="field">
              当前模板
              <select
                disabled={locked}
                value={current.id}
                onChange={(e) => {
                  setMessage("");
                  setError("");
                  onPick(e.target.value);
                }}
              >
                {options.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.id === data.default ? "★ " : ""}
                    {t.category} · {t.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="row">
            <button
              type="button"
              className="btn sm primary"
              disabled={locked}
              onClick={() => edit()}
            >
              新建或导入模板
            </button>
            <button
              type="button"
              className="btn sm"
              disabled={locked}
              onClick={() => edit(current, true)}
            >
              复制并编辑
            </button>
            {!current.builtin && (
              <button
                type="button"
                className="btn sm"
                disabled={locked}
                onClick={() => edit(current)}
              >
                编辑模板
              </button>
            )}
            <button
              type="button"
              className="btn sm"
              disabled={locked || data.default === current.id}
              onClick={() =>
                run({ action: "default", id: current.id }, "已设为默认模板。")
              }
            >
              {current.id === data.default ? "已是默认" : "设为默认"}
            </button>
            {!current.builtin && (
              <button
                type="button"
                className="btn sm"
                disabled={locked}
                onClick={remove}
              >
                删除模板
              </button>
            )}
          </div>
          {current.layoutSummary && <LayoutInfo info={current.layoutSummary} />}
          <details>
            <summary>
              {current.builtin ? "内置模板" : `我的模板 V${current.version}`}
              {current.word ? " · Word 排版" : ""} · 查看正文与起草要求
            </summary>
            <pre>{current.body}</pre>
            <small>{current.prompt || "未设置模板提示词"}</small>
          </details>
          {!!current.history?.length && (
            <details>
              <summary>历史版本 · 最近 12 版含当前版本</summary>
              {current.history
                .slice()
                .reverse()
                .map((t) => (
                  <details key={t.version}>
                    <summary>
                      V{t.version} · {t.title}
                    </summary>
                    <pre>{t.body}</pre>
                    <p>{t.prompt}</p>
                    <button
                      type="button"
                      className="btn sm"
                      disabled={locked}
                      onClick={async () => {
                        if (
                          await run(
                            {
                              action: "rollback",
                              id: current.id,
                              version: current.version,
                              target: t.version,
                            },
                            "已另存为最新版本。",
                          )
                        )
                          onPick(current.id);
                      }}
                    >
                      恢复为新版本
                    </button>
                  </details>
                ))}
            </details>
          )}
          {!current.body.includes("{{正文}}") && (
            <small role="status">
              此模板没有正文占位符，导出时仅填入字段，生成稿不会写入。
            </small>
          )}
        </>
      ) : (
        <fieldset disabled={locked} className={styles.panel}>
          <legend>
            {draft.id ? `编辑模板 V${draft.version}` : "新建模板"}
          </legend>
          {!draft.id && (
            <label className="field">
              导入模板（Word 最多 2 MB，UTF-8 文本最多 32,000 字）
              <input
                type="file"
                accept=".docx,.txt,.md"
                onChange={async (e) => {
                  const input = e.target;
                  const f = input.files?.[0];
                  setFile(null);
                  setError("");
                  if (!f) return;
                  if (/\.(txt|md)$/i.test(f.name) && f.size <= 128003) {
                    setReading(true);
                    try {
                      const body = new TextDecoder("utf-8", {
                        fatal: true,
                      }).decode(await f.arrayBuffer());
                      if (body.length > 32000 || !body.trim())
                        throw new Error();
                      setDraft({
                        ...draft,
                        title: f.name.replace(/\.[^.]+$/, "").slice(0, 80),
                        body,
                        word: false,
                      });
                    } catch {
                      setError("请使用非空 UTF-8 文本，长度不超过 32,000 字。");
                    } finally {
                      setReading(false);
                      input.value = "";
                    }
                    return;
                  }
                  if (!/\.docx$/i.test(f.name) || f.size > 2000000) {
                    input.value = "";
                    setError(
                      "请选择 2 MB 以内的 .docx 或 32,000 字以内的 .txt、.md 文件。",
                    );
                    return;
                  }
                  setFile(f);
                  setDraft({
                    ...draft,
                    title: f.name.slice(0, -5).slice(0, 80),
                  });
                }}
              />
            </label>
          )}
          <div className={styles.grid}>
            <label className="field">
              模板名称
              <input
                value={draft.title}
                maxLength={80}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </label>
            <label className="field">
              类别
              <input
                value={draft.category}
                maxLength={32}
                onChange={(e) =>
                  setDraft({ ...draft, category: e.target.value })
                }
              />
            </label>
          </div>
          <label className="field">
            模板提示词
            <textarea
              rows={3}
              value={draft.prompt}
              maxLength={1200}
              placeholder="如，按请求、事实与理由、待核材料分段"
              onChange={(e) => setDraft({ ...draft, prompt: e.target.value })}
            />
          </label>
          <small>
            {
              "用 {{正文}} 放置生成稿，用 {{委托人}} 等自定义字段留出填空。模板及历史版本在本工作台共享，请先替换真实案情和身份信息。"
            }
          </small>
          {file ? (
            <small>
              保留常用样式、表格、自动编号、多节页眉页脚、内嵌 PNG 或 JPEG
              图片以及页码和节号类域。请先移除外链、修订、其他域和敏感图片。
            </small>
          ) : (
            <>
              <label className="field">
                模板正文
                <textarea
                  rows={9}
                  maxLength={32000}
                  value={draft.body}
                  onChange={(e) => setDraft({ ...draft, body: e.target.value })}
                />
              </label>
              {data.items.find((t) => t.id === (draft.id || draft.copy_from))
                ?.word && (
                <label>
                  <input
                    type="checkbox"
                    checked={draft.word}
                    onChange={(e) =>
                      setDraft({ ...draft, word: e.target.checked })
                    }
                  />{" "}
                  保留 Word 排版，按页眉、正文及表格、页脚逐段编辑，请勿增删行
                </label>
              )}
              {draft.word && sourceTemplate?.layoutSummary && (
                <LayoutInfo info={sourceTemplate.layoutSummary} />
              )}
              {layoutConflict && (
                <small role="alert">
                  当前 {draft.body.split("\n").length} 行，原模板{" "}
                  {sourceTemplate?.body.split("\n").length} 行。保留 Word
                  排版时，请恢复原行数或重新导入 Word。
                </small>
              )}
              {!draft.body.includes("{{正文}}") && (
                <small>未放置正文，导出时将仅填入字段。</small>
              )}
            </>
          )}
          <div className="row">
            <button
              type="button"
              className="btn sm primary"
              disabled={
                !draft.title.trim() ||
                !draft.category.trim() ||
                (!file && (layoutConflict || !draft.body.trim()))
              }
              onClick={submit}
            >
              {file ? "保存并导入" : "保存模板"}
            </button>
            <button
              type="button"
              className="btn sm"
              onClick={() => {
                setDraft(null);
                setFile(null);
                setError("");
              }}
            >
              取消
            </button>
          </div>
        </fieldset>
      )}
      {error && <span role="alert">{error}</span>}
      {message && <small role="status">{message}</small>}
    </section>
  );
}
