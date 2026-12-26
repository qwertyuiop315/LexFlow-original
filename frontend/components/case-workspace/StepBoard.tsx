"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { ArrowLeft, ArrowRight, Check, ChevronRight, Play, RefreshCw } from "lucide-react";
import { useSlide } from "@/components/ui/Slide";
import type { Tone } from "@/lib/tone";
import "./step-board.css";

/** 每个办理步骤的统一版式：左边一整块状态色（大数字、清单、本步操作），右边白卡片放当前一条。 */
export type StepItem = {
  key: string | number;
  tone: Tone;
  title: ReactNode;
  kicker?: ReactNode;
  value?: ReactNode;
};

const BLOCK: Record<Tone, string> = { ok: "block-ok", near: "block-near", miss: "block-miss", draft: "block-ink", none: "block-ink" };

export function StepBoard({ tone, count, unit, listLabel, items = [], activeKey, onSelect, top, foot, contents, children }: {
  tone: Tone;
  /** 左上角的大数字；没有可数的东西时不传，只显示标题。 */
  count?: ReactNode;
  unit: string;
  listLabel?: string;
  items?: StepItem[];
  activeKey?: string | number | null;
  onSelect?: (key: string | number) => void;
  /** 数字和清单之间的补充，例如进度小格。 */
  top?: ReactNode;
  foot?: ReactNode;
  /** 清单是右边正文的目录，不是一条条翻的卡片。 */
  contents?: boolean;
  children: ReactNode;
}) {
  const list = useSlide<HTMLOListElement>();
  const deck = useRef<HTMLDivElement>(null);
  const last = useRef(activeKey);
  // 翻到另一条时，卡片已经滚过头就回到它的开头
  useEffect(() => {
    const turned = last.current != null && last.current !== activeKey;
    last.current = activeKey;
    if (turned && !contents && deck.current && deck.current.getBoundingClientRect().top < 0) deck.current.scrollIntoView({ block: "start" });
  }, [activeKey, contents]);
  function pick(key: string | number) {
    onSelect?.(key);
    // 窄屏清单在上、卡片在下，点完直接看到卡片
    if (window.innerWidth <= 1080 && !contents) requestAnimationFrame(() => deck.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }
  return <section className="step-board">
    <aside className={`step-block ${BLOCK[tone]}`}>
      <h2 className="step-count">{count !== undefined && <b>{count}</b>}<span>{unit}</span></h2>
      {top}
      {items.length > 0 && <ol ref={list} className="step-list" aria-label={listLabel}>
        {items.map((item, index) => <li key={item.key}>
          <button type="button" aria-current={item.key === activeKey ? "true" : undefined} onClick={() => pick(item.key)}>
            <span className={`mark s-${item.tone}`}><i>{index + 1}</i></span>
            <span className="step-list-copy">{item.kicker && <small>{item.kicker}</small>}<strong>{item.title}</strong></span>
            {item.value && <em>{item.value}</em>}
          </button>
        </li>)}
      </ol>}
      {foot && <div className="step-foot">{foot}</div>}
    </aside>
    <div ref={deck} className="step-deck" data-layered={!contents && items.length > 1}><div className="step-stage">{children}</div></div>
  </section>;
}

/** 一条记录的卡片头：编号和类别在上，标题在下，状态靠右。 */
export function StageHead({ kicker, title, side }: { kicker?: ReactNode; title?: ReactNode; side?: ReactNode }) {
  return <header className="stage-head">
    <div>{kicker && <p>{kicker}</p>}{title && <h3>{title}</h3>}</div>
    {side && <div className="acts">{side}</div>}
  </header>;
}

/** 底部操作行：左边是对这一条的操作，右边翻到上一条或下一条。 */
export function StageFoot({ children, index, total, onTurn }: { children?: ReactNode; index?: number; total?: number; onTurn?: (index: number) => void }) {
  return <footer className="stage-foot">
    <div className="acts">{children}</div>
    {onTurn && index !== undefined && total !== undefined && total > 1 && <div className="stage-turns">
      <button type="button" className="icon-button" aria-label="上一条" disabled={index <= 0} onClick={() => onTurn(index - 1)}><ArrowLeft /></button>
      <span>{index + 1} / {total}</span>
      <button type="button" className="icon-button" aria-label="下一条" disabled={index >= total - 1} onClick={() => onTurn(index + 1)}><ArrowRight /></button>
    </div>}
  </footer>;
}

/**
 * 每个审阅步骤共用的一组操作：先运行或重新运行，再确认并进入下一步。
 * 放在同一个组件里，各步骤的按钮含义才不会走样。
 */
export function StepActions({ busy, runLabel, runDisabled, onRun, confirmLabel, confirmedLabel = "已确认", confirmDisabled, confirmed, confirmedAction, onConfirm }: {
  busy?: boolean;
  runLabel?: string;
  runDisabled?: boolean;
  onRun?: () => void;
  confirmLabel?: string;
  confirmedLabel?: string;
  confirmDisabled?: boolean;
  confirmed?: boolean;
  confirmedAction?: boolean;
  onConfirm?: () => void;
}) {
  return <>
    {confirmLabel && <button className="btn step-go" type="button" disabled={Boolean(busy) || confirmDisabled || (confirmed && !confirmedAction)} onClick={onConfirm}>
      <Check />{confirmed ? confirmedLabel : confirmLabel}{(!confirmed || confirmedAction) && <ChevronRight />}
    </button>}
    {onRun && runLabel && <button className="btn glass" type="button" disabled={Boolean(busy) || runDisabled} onClick={onRun}>
      {busy ? <RefreshCw className="animate-spin" /> : <Play />}{busy ? "处理中" : runLabel}
    </button>}
  </>;
}

/** 一格一项的进度。 */
export function Cells({ done, total, label }: { done: number; total: number; label: string }) {
  if (!total) return null;
  return <div className="step-cells" role="img" aria-label={`${label} ${done}/${total}`}>
    {Array.from({ length: Math.min(total, 24) }, (_, index) => <i key={index} data-on={index < done} />)}
  </div>;
}

/** 名称和值成对排列。 */
export function Facts({ items, columns }: { items: Array<[string, ReactNode]>; columns?: number }) {
  return <dl className="stage-facts" style={columns ? { "--cols": columns } as React.CSSProperties : undefined}>
    {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || "未填写"}</dd></div>)}
  </dl>;
}
