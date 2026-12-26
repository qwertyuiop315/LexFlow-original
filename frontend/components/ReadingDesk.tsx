"use client";

import { useRef, type ReactNode } from "react";
import { Count, Pip } from "@/components/ui/Display";
import type { Tone } from "@/lib/tone";
import "./reading-desk.css";

export type DeskItem = { id: string; title: string; sub?: string; foot?: string; mark: Tone | string };

/** 左边整块颜色的清单，右边白卡片阅读台。知识库和法律记忆共用。 */
export function ReadingDesk({ block, count, unit, groups, selected, onSelect, itemClass = "", label, children }: {
  block: "block-ok" | "block-near" | "block-miss" | "block-ink";
  count: number | null;
  unit: string;
  groups: Array<{ label?: string; items: DeskItem[] }>;
  selected: string;
  onSelect: (id: string) => void;
  itemClass?: string;
  label: string;
  children: ReactNode;
}) {
  const stage = useRef<HTMLElement>(null);
  function choose(id: string) {
    onSelect(id);
    // 小屏上清单和正文上下排，选完带到正文
    if (matchMedia("(max-width: 1080px)").matches) requestAnimationFrame(() => stage.current?.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));
  }
  return <div className="desk">
    <nav className={`desk-list ${block}`} aria-label={label}>
      <p className="desk-count"><b><Count value={count} /></b> {unit}</p>
      <div className="desk-scroll">
        {groups.filter((group) => group.items.length).map((group) => <section key={group.label || "all"}>
          {group.label && <p className="desk-group">{group.label}<small>{group.items.length}</small></p>}
          {group.items.map((item) => <article key={item.id} className={`desk-item ${itemClass}`} data-on={item.id === selected}>
            {["ok", "near", "miss", "draft", "none"].includes(item.mark) ? <Pip tone={item.mark as Tone} /> : <i aria-hidden="true">{item.mark}</i>}
            <div>{item.sub && <small>{item.sub}</small>}
              <h3><button type="button" aria-current={item.id === selected ? "true" : undefined} onClick={() => choose(item.id)}>{item.title}</button></h3>{item.foot && <small>{item.foot}</small>}</div>
          </article>)}
        </section>)}
      </div>
    </nav>
    <section className="desk-stage" ref={stage} aria-live="polite"><div key={selected} className="desk-sheet">{children}</div></section>
  </div>;
}
