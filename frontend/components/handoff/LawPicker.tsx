"use client";

import { useState } from "react";
import { Search } from "lucide-react";
import type { Article, LawBook } from "@/lib/pocket";

const SHOWN = 6;

/** 《民法典》第五百七十七条。 */
export function cite(book: LawBook | null, article: Article) {
  const title = book?.laws.find(({ id }) => id === article.law)?.title ?? "";
  return `《${title.replace(/^中华人民共和国/, "")}》${article.label}`;
}

/** 从手机也有的法规库里挑法条。先列稿子里用到的，搜了再列别的；勾选的一直留在最上面。 */
export function LawPicker({ book, chosen, cited, onChange }: { book: LawBook; chosen: string[]; cited: string[]; onChange: (chosen: string[]) => void }) {
  const [query, setQuery] = useState("");
  if (!book.articles.length) return <p className="hf-hint">法条没有读到，刷新页面再试。写好的意见不会丢。</p>;
  const words = query.trim().split(/\s+/).filter(Boolean);
  const found = book.articles.filter((article) => words.length
    ? words.every((word) => `${cite(book, article)}${article.plain}${article.text}${article.asked?.join("") ?? ""}`.includes(word))
    : cited.includes(article.id));
  const shown = [
    ...book.articles.filter(({ id }) => chosen.includes(id)),
    ...found.filter(({ id }) => !chosen.includes(id)).slice(0, SHOWN),
  ];
  return <div className="hf-laws">
    <label className="find"><Search /><input type="search" aria-label="搜法条" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜法条，如：肖像、欺诈" /></label>
    <p className="hf-hint" role="status">{words.length ? found.length ? `找到 ${found.length} 条${found.length > SHOWN ? "，再写具体一点" : ""}` : "没有找到，换个词试试" : found.length ? "稿子里用到的" : ""}</p>
    <ul>{shown.map((article) => <li key={article.id}>
      <label>
        <input type="checkbox" checked={chosen.includes(article.id)}
          onChange={({ target }) => onChange(target.checked ? [...chosen, article.id] : chosen.filter((id) => id !== article.id))} />
        <span><strong>{cite(book, article)}</strong>{article.plain}</span>
      </label>
      <details><summary>看原文</summary><p>{article.text}</p></details>
    </li>)}</ul>
  </div>;
}
