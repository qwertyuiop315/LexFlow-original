"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown, Palette } from "lucide-react";
import { THEMES, setVisualTheme, useVisualTheme } from "@/lib/appearance";

export function ThemePicker({ compact = false }: { compact?: boolean }) {
  const theme = useVisualTheme();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const current = THEMES.find((item) => item.id === theme)!;

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus();
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    window.addEventListener("pointerdown", outside);
    return () => window.removeEventListener("pointerdown", outside);
  }, [open]);

  return <div ref={root} className="theme-picker" onBlur={(event) => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
  }} onKeyDown={(event) => {
    if (event.key === "Escape") { event.stopPropagation(); setOpen(false); trigger.current?.focus(); }
  }}>
    <button ref={trigger} type="button" className={`appearance-trigger ${compact ? "appearance-trigger-compact" : ""}`}
      aria-label={`选择外观，当前${current.label}`} aria-expanded={open} aria-controls={id} aria-haspopup="dialog"
      onClick={() => setOpen((value) => !value)}>
      <Palette size={16} /><span>{current.label}</span><ChevronDown size={12} />
    </button>
    {open && <div id={id} role="dialog" aria-label="外观设置" className="appearance-popover">
      <div className="appearance-heading"><strong>工作台外观</strong></div>
      <div role="radiogroup" aria-label="视觉主题" className="appearance-options" onKeyDown={(event) => {
        if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const step = event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1;
        const index = (THEMES.indexOf(current) + step + THEMES.length) % THEMES.length;
        const next = THEMES[event.key === "Home" ? 0 : event.key === "End" ? THEMES.length - 1 : index];
        setVisualTheme(next.id);
        root.current?.querySelector<HTMLButtonElement>(`[data-theme-option="${next.id}"]`)?.focus();
      }}>
        {THEMES.map((item) => <button key={item.id} type="button" role="radio" aria-checked={theme === item.id}
          tabIndex={theme === item.id ? 0 : -1} data-theme-option={item.id} className="appearance-option"
          onClick={() => { setVisualTheme(item.id); setOpen(false); trigger.current?.focus({ preventScroll: true }); }}>
          <span aria-hidden="true" className="appearance-preview" data-preview-theme={item.id}><i /><span><b /><b /><b /></span></span>
          <span className="appearance-copy"><strong>{item.label}</strong></span>
          <span className="appearance-check">{theme === item.id && <Check size={16} />}</span>
        </button>)}
      </div>
    </div>}
  </div>;
}
