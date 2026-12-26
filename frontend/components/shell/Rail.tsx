"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { useSlide } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";

/** 底部轨道：同一层级的入口排成一条，当前项是黑色胶囊；每项下面的短条是它的状态分布。 */
export type RailItem = {
  key: string;
  label: string;
  href?: string;
  onSelect?: () => void;
  current?: boolean;
  disabled?: boolean;
  title?: string;
  /** 分布条：每段的数量；只有一种状态时传 tone。 */
  mix?: Partial<Record<Tone, number>>;
  tone?: Tone;
};
export type RailStep = { label: string; ariaLabel?: string; href?: string; onSelect?: () => void; disabled?: boolean };

export const RailSlot = createContext<HTMLElement | null>(null);

const ORDER: Tone[] = ["ok", "draft", "near", "miss", "none"];

function Bars({ mix, tone }: Pick<RailItem, "mix" | "tone">) {
  const parts = tone ? [[tone, 1] as const] : ORDER.map((key) => [key, mix?.[key] || 0] as const).filter(([, count]) => count > 0);
  return <em aria-hidden="true">{(parts.length ? parts : [["none", 1] as const]).map(([key, count]) => <i key={key} className={key} style={{ flexGrow: count }} />)}</em>;
}

function Action({ step, className, children }: { step: RailStep; className: string; children: ReactNode }) {
  if (step.href && !step.disabled) return <Link className={className} href={step.href} aria-label={step.ariaLabel}>{children}</Link>;
  return <button type="button" className={className} aria-label={step.ariaLabel} disabled={step.disabled} onClick={step.onSelect}>{children}</button>;
}

export function Rail({ label, items, lead, prev, next }: { label: string; items: RailItem[]; lead?: ReactNode; prev?: RailStep | null; next?: RailStep | null }) {
  const slot = useContext(RailSlot);
  const track = useSlide<HTMLDivElement>();
  const scroller = useRef<HTMLElement>(null);
  const current = items.find((item) => item.current)?.key;
  useEffect(() => {
    // 窄屏时把当前项带进可视范围，只滚动轨道自己
    const box = scroller.current;
    const on = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && on) box.scrollTo({ left: on.offsetLeft - (box.clientWidth - on.offsetWidth) / 2 });
  }, [current, slot]);
  if (!slot) return null;
  return createPortal(<>
    {lead}
    <nav ref={scroller} className="rail-nav" aria-label={label}>
      <div ref={track} className="stops">
        {items.map((item) => {
          const inner = <><span>{item.label}</span><Bars mix={item.mix} tone={item.tone} /></>;
          const shared = { className: "stop", title: item.title, "aria-current": item.current ? "page" as const : undefined };
          return item.href && !item.disabled
            ? <Link key={item.key} href={item.href} {...shared}>{inner}</Link>
            : <button key={item.key} type="button" disabled={item.disabled} onClick={item.onSelect} {...shared}>{inner}</button>;
        })}
        {current && <b className="puck" aria-hidden="true">{items.find((item) => item.current)?.label}</b>}
      </div>
    </nav>
    {(prev || next) && <div className="turns">
      {prev && <Action step={{ ...prev, ariaLabel: prev.ariaLabel || prev.label }} className="turn-prev"><ArrowLeft /></Action>}
      {next && <Action step={next} className="turn-next"><b>{next.label}</b><ArrowRight /></Action>}
    </div>}
  </>, slot);
}
