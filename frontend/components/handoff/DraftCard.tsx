"use client";

import { useDeferredValue, useId, useMemo } from "react";
import { PencilLine } from "lucide-react";
import { aliasChanges, type Draft } from "@/lib/handoff-packet";
import type { LawBook } from "@/lib/pocket";
import { textDiff } from "@/lib/text-diff";
import { cite } from "./LawPicker";
import { Masked } from "./Masked";

export type Edit = { text: string; reason: string };

/** 一份稿子：先看，点一下就能改，改了哪里随时看得到。latest 是上次发回去的改法，接着它往下改。 */
export function DraftCard({ draft, latest, edit, known, book, onEdit }: {
  draft: Draft;
  latest?: string;
  edit?: Edit;
  known: Set<string>;
  book: LawBook | null;
  onEdit: (edit: Edit | null) => void;
}) {
  const text = edit?.text ?? latest ?? draft.text;
  const note = useId();
  const laws = book?.articles.filter(({ id }) => draft.laws?.includes(id)) ?? [];
  return <article className="hf-draft">
    <header>
      <h3>{draft.title}</h3>
      {edit ? <span className="chip near">正在改</span> : latest !== undefined && <span className="chip ok">改过，已发回</span>}
      {edit
        ? <button type="button" className="btn sm quiet" onClick={() => onEdit(null)}>不改了</button>
        : <button type="button" className="btn sm" onClick={() => onEdit({ text, reason: "" })}><PencilLine />改这份</button>}
    </header>
    {edit ? <>
      <textarea className="hf-paper" autoFocus aria-label={`改「${draft.title}」`} aria-describedby={note} value={edit.text} onChange={(event) => onEdit({ ...edit, text: event.target.value })} />
      <p id={note} className="hf-hint">【】里的是代号，发回手机会自动换成真名，请原样留着。</p>
      <Changes draft={draft} text={edit.text} known={known} />
      <label className="field"><span>为什么改</span>
        <input value={edit.reason} onChange={(event) => onEdit({ ...edit, reason: event.target.value })} placeholder="如：把日期写具体，对方不好推脱" /></label>
    </> : <p className="hf-paper"><Masked>{text}</Masked></p>}
    {laws.length > 0 && <div className="hf-cited"><span>用到的法条</span>{laws.map((article) => <details key={article.id}><summary>{cite(book, article)}</summary><p>{article.text}</p></details>)}</div>}
  </article>;
}

/** 和原稿比，删了什么、添了什么；代号少了或者写错了也在这里提醒。 */
function Changes({ draft, text, known }: { draft: Draft; text: string; known: Set<string> }) {
  const shown = useDeferredValue(text);
  const pieces = useMemo(() => textDiff(draft.text, shown), [draft.text, shown]);
  const { lost, unknown } = aliasChanges(draft.text, text, known);
  return <>
    {unknown.length > 0 && <p className="ban bad" role="alert">手机认不出{unknown.join("、")}，换不回真名。请改成原稿里有的代号。</p>}
    {lost.length > 0 && <p className="ban" role="status">少了{lost.join("、")}。要是有意删的，就不用管。</p>}
    {shown !== draft.text && <div className="hf-diff"><h4>和原稿比</h4>
      <p>{pieces.map(({ kind, text: piece }, at) => kind === "gone" ? <del key={at}>{piece}</del> : kind === "new" ? <ins key={at}>{piece}</ins> : piece)}</p>
    </div>}
  </>;
}
