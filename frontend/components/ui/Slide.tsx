"use client";

import { useLayoutEffect, useState, type ReactNode } from "react";

const CURRENT = '[aria-current]:not([aria-current="false"]),[aria-pressed="true"],[aria-selected="true"],[aria-checked="true"]';

/** 让容器里的滑块跟到当前项：写入 --sx / --sy（位置）、--sw / --sl（宽、高）、--so（是否显示）。 */
export function useSlide<T extends HTMLElement>() {
  // 用回调 ref：容器晚于组件出现时（底部轨道走 portal）也能接上
  const [root, setRoot] = useState<T | null>(null);
  useLayoutEffect(() => {
    if (!root) return;
    const place = () => {
      const on = root.querySelector<HTMLElement>(CURRENT);
      root.style.setProperty("--so", on ? "1" : "0");
      if (!on) return;
      root.style.setProperty("--sx", `${on.offsetLeft}px`);
      root.style.setProperty("--sw", `${on.offsetWidth}px`);
      root.style.setProperty("--sy", `${on.offsetTop}px`);
      root.style.setProperty("--sl", `${on.offsetHeight}px`);
    };
    place();
    const resize = new ResizeObserver(place);
    resize.observe(root);
    if (root.firstElementChild) resize.observe(root.firstElementChild);
    const change = new MutationObserver(place);
    change.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["aria-current", "aria-pressed", "aria-selected", "aria-checked"] });
    void document.fonts?.ready.then(place);
    return () => { resize.disconnect(); change.disconnect(); };
  }, [root]);
  return setRoot;
}

export type SegOption<T extends string> = { value: T; label: ReactNode; ariaLabel?: string; disabled?: boolean };

/** 分段切换。role 默认是一组按钮；需要标签页语义时传 as="tabs"。 */
export function Seg<T extends string>({ label, options, value, onChange, small, as = "buttons", className = "" }: {
  label: string;
  options: readonly SegOption<T>[];
  value: T | null;
  onChange: (value: T) => void;
  small?: boolean;
  as?: "buttons" | "tabs";
  className?: string;
}) {
  const host = useSlide<HTMLDivElement>();
  const tabs = as === "tabs";
  return <div ref={host} className={`seg ${small ? "sm" : ""} ${className}`} role={tabs ? "tablist" : "group"} aria-label={label}>
    {options.map((item) => {
      const on = item.value === value;
      return <button key={item.value} type="button" role={tabs ? "tab" : undefined} disabled={item.disabled} aria-label={item.ariaLabel}
        aria-selected={tabs ? on : undefined} aria-pressed={tabs ? undefined : on} onClick={() => onChange(item.value)}>{item.label}</button>;
    })}
  </div>;
}
