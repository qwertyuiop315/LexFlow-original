"use client";

import { useSyncExternalStore } from "react";
import { THEME_KEY, type VisualTheme } from "./appearance-bootstrap";
export { THEMES } from "./appearance-bootstrap";
const THEME_EVENT = "lexflow:appearance-change";
let transitionTimer: ReturnType<typeof setTimeout> | undefined;

function applyTheme(theme: VisualTheme) {
  const root = document.documentElement;
  root.dataset.themeChanging = "true";
  root.dataset.visualTheme = theme;
  clearTimeout(transitionTimer);
  transitionTimer = setTimeout(() => { delete root.dataset.themeChanging; }, 400);
}

function snapshot(): VisualTheme {
  return document.documentElement.dataset.visualTheme === "classic" ? "classic" : "signal";
}

function subscribe(listener: () => void) {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== THEME_KEY && event.key !== null) return;
    applyTheme(event.newValue === "classic" ? "classic" : "signal");
    listener();
  };
  window.addEventListener(THEME_EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(THEME_EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function useVisualTheme() {
  return useSyncExternalStore(subscribe, snapshot, (): VisualTheme => "signal");
}

export function setVisualTheme(theme: VisualTheme) {
  if (snapshot() === theme) return;
  applyTheme(theme);
  try { window.localStorage.setItem(THEME_KEY, theme); } catch { /* Session-only appearance still works. */ }
  window.dispatchEvent(new Event(THEME_EVENT));
}
