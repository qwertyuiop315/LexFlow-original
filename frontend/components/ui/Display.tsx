"use client";

import { useEffect, useRef, useState, type ElementType, type ReactNode } from "react";
import type { Tone } from "@/lib/tone";

/** 状态点。纯装饰，旁边必须有文字；没有文字时传 label。 */
export function Pip({ tone, label, className = "" }: { tone: Tone; label?: string; className?: string }) {
  return <span className={`pip s-${tone} ${className}`} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} />;
}

/** 大标题：短标题逐字升起，长标题整行升起。读屏拿到的始终是完整文字。 */
export function Title({ children, as: Tag = "h1", className = "", id }: { children: string; as?: ElementType; className?: string; id?: string }) {
  if (children.length > 26) return <Tag id={id} className={`rv ${className}`}>{children}</Tag>;
  let index = 0;
  // 拉丁单词和数字不拆开换行
  const words = children.match(/[A-Za-z0-9.,/&'()-]+|\s+|[^\sA-Za-z0-9]/g) || [];
  return <Tag id={id} className={className} aria-label={children}>
    {words.map((word, key) => /^\s+$/.test(word) ? " " : <span key={`${key}-${word}`} aria-hidden="true" style={{ whiteSpace: "nowrap" }}>
      {Array.from(word).map((char, at) => <span className="ch" key={at}><i style={{ "--c": index++ } as React.CSSProperties}>{char}</i></span>)}
    </span>)}
  </Tag>;
}

/** 数字从旧值滚到新值；关闭动态效果时直接显示结果。 */
export function Count({ value, fallback = "—" }: { value: number | null | undefined; fallback?: string }) {
  const [shown, setShown] = useState(value ?? 0);
  const from = useRef(0);
  useEffect(() => {
    if (value == null) return;
    const start = from.current;
    from.current = value;
    if (start === value || matchMedia("(prefers-reduced-motion: reduce)").matches) { setShown(value); return; }
    let frame = 0;
    const begun = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - begun) / 700);
      setShown(Math.round(start + (value - start) * (1 - Math.pow(1 - t, 3))));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(frame); setShown(value); };
  }, [value]);
  return <>{value == null ? fallback : shown}</>;
}

/** 三个点：读取时跳动，空状态时静止。 */
export function Trio({ quiet, small }: { quiet?: boolean; small?: boolean }) {
  return <span className={`trio ${quiet ? "quiet" : ""} ${small ? "sm" : ""}`} aria-hidden="true"><i /><i /><i /></span>;
}

export function Nil({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="nil"><Trio quiet /><strong>{title}</strong>{children}</div>;
}
