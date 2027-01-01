"use client";
import { useMemo, useState } from "react";
import css from "./StudioRetrieval.module.css";

export type RetrievalMode = "hybrid" | "head" | "full";
type Source = { title: string; purpose: string; text: string };
type Hit = {
  ref: string;
  start: number;
  end: number;
  reasons: string[];
  matched: boolean;
};
export type Coverage = {
  mode: RetrievalMode;
  budget: number;
  scanned: number;
  included: number;
  documents: {
    source: number;
    length: number;
    included: number;
    passages: number;
    hits: Hit[];
  }[];
};
type Props = {
  mode: RetrievalMode;
  budget: number;
  onChange: (mode: RetrievalMode, budget: number) => void;
  coverage?: Coverage;
  selected: (Source | undefined)[];
};

const PAGE = 2200;
function Reader({
  doc,
  item,
}: {
  doc: Source;
  item?: Coverage["documents"][number];
}) {
  const [page, setPage] = useState(1);
  const [match, setMatch] = useState<[number, number] | null>(null);
  const [term, setTerm] = useState("");
  const [note, setNote] = useState("");
  const [visible, setVisible] = useState(false);
  const chars = useMemo(
    () => (visible ? Array.from(doc.text) : []),
    [doc.text, visible],
  );
  const pages = Math.max(1, Math.ceil(chars.length / PAGE));
  function navigate(n: number) {
    setPage(Math.min(pages, Math.max(1, Math.trunc(n))));
    setMatch(null);
    setNote("");
  }
  function locate(a: number, b: number) {
    setPage(Math.floor(a / PAGE) + 1);
    setMatch([a, b]);
    setNote("");
  }
  function find() {
    const value = term.trim();
    if (!value) return;
    const start = match ? match[1] : (page - 1) * PAGE;
    const offset = chars.slice(0, start).join("").length;
    const next = doc.text.indexOf(value, offset);
    const index = next < 0 ? doc.text.indexOf(value) : next;
    if (index < 0) {
      setNote("原文中未找到此文字。");
      return;
    }
    const a = Array.from(doc.text.slice(0, index)).length;
    locate(a, a + Array.from(value).length);
    if (next < 0) setNote("已从开头继续查找。");
  }
  const a = match ? Math.max(0, match[0] - 130) : (page - 1) * PAGE;
  const b = Math.min(chars.length, match ? match[1] + 130 : a + PAGE);
  const style = doc.purpose === "写作风格";
  return (
    <details
      className={css.reader}
      onToggle={(e) => setVisible(e.currentTarget.open)}
    >
      <summary>
        {doc.title} ·{" "}
        {item
          ? `纳入 ${item.included.toLocaleString()} / ${item.length.toLocaleString()} 字${style ? "（风格摘要）" : ""}`
          : "分段阅读"}
      </summary>
      {visible && (
        <>
          {item && (
            <>
              {style ? (
                <p>起草仅使用风格摘要，下面的原文仅供本地阅读。</p>
              ) : (
                <p>
                  {item.passages
                    ? `全文检索 ${item.passages} 个重叠窗口。`
                    : ""}
                  点击片段定位，黄色为该段原文。
                </p>
              )}
              <div className={css.hits}>
                {item.hits.map((h) => (
                  <button
                    type="button"
                    key={h.ref}
                    disabled={style || chars.length !== item.length}
                    onClick={() => locate(h.start, h.end)}
                  >
                    [{h.ref}] 第 {h.start + 1}–{h.end} 字 ·{" "}
                    {h.reasons.join("、")}
                  </button>
                ))}
              </div>
              {!style && chars.length !== item.length && (
                <p role="alert">原文长度已变化，请刷新资料后重新预览。</p>
              )}
            </>
          )}
          <div className={css.nav}>
            <input
              aria-label="在本份原文中查找"
              placeholder="输入要查找的原文"
              value={term}
              maxLength={180}
              onChange={(e) => {
                setTerm(e.target.value);
                setMatch(null);
                setNote("");
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  find();
                }
              }}
            />
            <button type="button" disabled={!term.trim()} onClick={find}>
              下一处
            </button>
          </div>
          <div className={css.nav}>
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => navigate(page - 1)}
            >
              上一段
            </button>
            <label>
              第{" "}
              <input
                aria-label="跳转原文段落"
                type="number"
                min={1}
                max={pages}
                value={page}
                onChange={(e) => navigate(Number(e.target.value))}
              />{" "}
              / {pages} 段
            </label>
            <button
              type="button"
              disabled={page >= pages}
              onClick={() => navigate(page + 1)}
            >
              下一段
            </button>
            {match && (
              <button type="button" onClick={() => navigate(page)}>
                显示整段
              </button>
            )}
          </div>
          <small aria-live="polite">
            {note} 原文第 {a + 1}–{b} 字 / 共 {chars.length} 字
          </small>
          <div className={css.excerpt}>
            {match ? (
              <>
                {chars.slice(a, match[0]).join("")}
                <mark>{chars.slice(match[0], match[1]).join("")}</mark>
                {chars.slice(match[1], b).join("")}
              </>
            ) : (
              chars.slice(a, b).join("")
            )}
          </div>
        </>
      )}
    </details>
  );
}

export default function StudioRetrieval({
  mode,
  budget,
  onChange,
  coverage,
  selected,
}: Props) {
  if (!selected.length) return null;
  return (
    <div className={css.panel}>
      <div className={css.nav}>
        <label>
          取材方式{" "}
          <select
            aria-label="取材方式"
            value={mode}
            onChange={(e) => {
              const m = e.target.value as RetrievalMode;
              onChange(m, m === "head" ? 18000 : budget);
            }}
          >
            <option value="hybrid">全卷检索</option>
            <option value="full">完整纳入</option>
            <option value="head">篇首截取</option>
          </select>
        </label>
        <label>
          资料预算{" "}
          <select
            aria-label="资料预算"
            disabled={mode === "head"}
            value={budget}
            onChange={(e) => onChange(mode, +e.target.value)}
          >
            {[12000, 18000, 24000].map((n) => (
              <option key={n} value={n}>
                {n.toLocaleString()} 字
              </option>
            ))}
          </select>
        </label>
      </div>
      <p>
        {mode === "hybrid"
          ? "按本次任务查找相关段落，兼顾变更与异议，短文剩余额度分给长文。未命中时标明抽样。"
          : mode === "full"
            ? "仅在所选资料完全装入预算时生成。超限请分批选择或切换全卷检索。"
            : "每份最多取前 6,000 字。后文内容可能遗漏。"}{" "}
        字数不等于模型令牌数。
      </p>
      {coverage && (
        <div aria-live="polite">
          <strong>
            纳入 {coverage.included.toLocaleString()} /{" "}
            {coverage.scanned.toLocaleString()} 字
          </strong>
          <progress
            max={Math.max(1, coverage.scanned)}
            value={coverage.included}
          />
          {coverage.included < coverage.scanned && (
            <p>仅纳入部分原文，请复核遗漏风险。检索线索不代表事实认定。</p>
          )}
        </div>
      )}
      <small>
        展开可逐段通读或查找已加载的全文。阅读与定位不改变发送范围，以预览消息为准。
      </small>
      {selected.map(
        (doc, i) =>
          doc && (
            <Reader
              key={`${i}-${doc.title}-${doc.text.length}`}
              doc={doc}
              item={coverage?.documents[i]}
            />
          ),
      )}
    </div>
  );
}
