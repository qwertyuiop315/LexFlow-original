"use client";

import { useRef, useState } from "react";
import { LockKeyhole } from "lucide-react";
import { Pip } from "@/components/ui/Display";
import type { Advice, Draft, Review } from "@/lib/handoff-packet";
import { VERDICT } from "@/lib/inspection";
import type { LawBook } from "@/lib/pocket";
import { cite, LawPicker } from "./LawPicker";
import { Masked } from "./Masked";
import type { AdviceDraft } from "./useHandoff";

/** 右边一栏：写意见、引法条、列要补的材料，连同采纳的复核加密发回手机。可以发很多次。 */
export function AdviceForm({ draft, onDraft, book, edited, reviews, unexplained, cited, titles, sent, busy, error, onSend }: {
  draft: AdviceDraft;
  onDraft: (changes: Partial<AdviceDraft>) => void;
  book: LawBook | null;
  /** 改动过、会跟着这次意见一起发回的稿子。 */
  edited: Draft[];
  /** 勾选过证据卡、会一起发回的复核。 */
  reviews: Review[];
  /** 改了复核结论，还没写为什么的那一份。 */
  unexplained?: Review;
  cited: string[];
  /** 稿子和材料的名字，按编号查。 */
  titles: Map<string, string>;
  sent: Advice[];
  busy: boolean;
  error: string;
  onSend: () => void;
}) {
  const comment = useRef<HTMLTextAreaElement>(null);
  const [tried, setTried] = useState(false);
  const silent = !draft.comment.trim();
  const abrupt = edited.find(({ id }) => !draft.edits[id].reason.trim());
  const missing = silent ? "先写一两句想说的话，再发回去。"
    : abrupt ? `写一下「${abrupt.title}」为什么这样改。`
    : unexplained ? `写一下「${titles.get(unexplained.material)}」的复核结论为什么这样改。` : "";
  const enclosed = [
    ...reviews.map(({ material, verdict, cards }) => `「${titles.get(material)}」的复核（${VERDICT[verdict].label}，${cards.length} 张证据卡）`),
    ...edited.map(({ title }) => `改过的「${title}」`),
  ];

  function submit() {
    if (busy) return;
    setTried(!!missing);
    if (!missing) onSend();
    else if (silent) comment.current?.focus();
  }

  return <section id="hf-advice" tabIndex={-1} className="hf-advice card">
    <div>
      <h2>你的意见</h2>
      <label className="field">
        <span>想说的话</span>
        <textarea ref={comment} rows={5} value={draft.comment} onChange={(event) => onDraft({ comment: event.target.value })} placeholder="先说结论，再说为什么。像跟朋友说话那样写就行。" />
      </label>

      <h3>可以引用的法条</h3>
      {book ? <LawPicker key={sent.length} book={book} chosen={draft.laws} cited={cited} onChange={(laws) => onDraft({ laws })} />
        : <p className="hf-hint">正在读取法条</p>}

      <label className="field">
        <span>还要补的材料</span>
        <textarea rows={3} value={draft.requests.join("\n")} onChange={(event) => onDraft({ requests: event.target.value.split("\n") })} placeholder={"一行写一样，如：\n发布页面的录屏，拍到账号和日期"} />
      </label>

      {sent.length > 0 && <div className="hf-sent">
        <h3>发回去的</h3>
        {sent.map((advice, at) => <details key={at}><summary>第 {at + 1} 次</summary>
          <p><Masked>{advice.comment}</Masked></p>
          {advice.laws.length > 0 && <p>法条：{book?.articles.filter(({ id }) => advice.laws.includes(id)).map((article) => cite(book, article)).join("、")}</p>}
          {advice.reviews.map(({ material, verdict, cards }) => <p key={material}>复核：「{titles.get(material)}」{VERDICT[verdict].label}，{cards.length} 张证据卡</p>)}
          {advice.draft_edits.length > 0 && <p>改了：{advice.draft_edits.map(({ id }) => `「${titles.get(id)}」`).join("")}</p>}
          {advice.evidence_requests.length > 0 && <p>要补：{advice.evidence_requests.join("、")}</p>}
        </details>)}
      </div>}
    </div>

    {/* 提示都放在按钮上面：窄屏上按钮下面那一行会被底部轨道挡住。 */}
    <footer>
      {(tried && missing || error) && <p className="ban bad" role="alert">{tried && missing || error}</p>}
      <p role="status">{enclosed.length > 0
        ? `会一起发回：${enclosed.join("、")}`
        : sent.length > 0 && <><Pip tone="ok" />发回 {sent.length} 次了，手机上打开这件事就能看到。还可以接着发。</>}</p>
      <button type="button" className="button-primary" aria-disabled={busy} onClick={submit}><LockKeyhole />{busy ? "正在发" : "加密发回手机"}</button>
    </footer>
  </section>;
}
