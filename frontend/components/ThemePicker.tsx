"use client";

import { Seg } from "@/components/ui/Slide";
import { THEMES, setVisualTheme, useVisualTheme } from "@/lib/appearance";

export function ThemePicker() {
  const theme = useVisualTheme();
  return <p className="theme-picker">外观<Seg small label="选择外观" value={theme} onChange={setVisualTheme}
    options={THEMES.map((item) => ({ value: item.id, label: item.label }))} /></p>;
}
