"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { BriefcaseBusiness, Scale } from "lucide-react";
import { WORKSPACE_MODES, WORKSPACE_MODE_KEY, isWorkspaceHome, isWorkspaceMode, workspaceModeFromPath, workspaceModeHome, type WorkspaceMode } from "@/lib/workspace-mode";

const ModeContext = createContext<{ mode: WorkspaceMode | null; selectMode: (mode: WorkspaceMode) => void } | null>(null);

export function WorkspaceModeProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [mode, setMode] = useState<WorkspaceMode | null>(() => workspaceModeFromPath(pathname));
  const selectMode = useCallback((next: WorkspaceMode) => {
    setMode(next);
    try { localStorage.setItem(WORKSPACE_MODE_KEY, next); } catch { /* Keep the current session usable without storage. */ }
  }, []);

  useEffect(() => {
    const explicit = workspaceModeFromPath(pathname);
    if (explicit) { selectMode(explicit); return; }
    try {
      const saved = localStorage.getItem(WORKSPACE_MODE_KEY);
      if (isWorkspaceMode(saved)) setMode(current => current ?? saved);
    } catch { /* The two explicit entry URLs remain available. */ }
  }, [pathname, selectMode]);

  return <ModeContext.Provider value={{ mode, selectMode }}>{children}</ModeContext.Provider>;
}

export function useWorkspaceMode() {
  const context = useContext(ModeContext);
  if (!context) throw new Error("Workspace mode requires its provider");
  return context;
}

export function WorkspaceModeSwitch({ compact = false, onSelect }: { compact?: boolean; onSelect?: () => void }) {
  const { mode, selectMode } = useWorkspaceMode();
  const pathname = usePathname();
  const router = useRouter();
  function choose(next: WorkspaceMode) {
    selectMode(next);
    // Changing the work view inside a case/tool must preserve its URL and mounted form/job state.
    if (isWorkspaceHome(pathname) && pathname !== workspaceModeHome(next)) router.push(workspaceModeHome(next));
    onSelect?.();
  }
  return <div className={`workspace-mode-switch ${compact ? "workspace-mode-switch-compact" : ""}`} role="group" aria-label="工作模式">
    {WORKSPACE_MODES.map(item => {
      const Icon = item.id === "corporate" ? BriefcaseBusiness : Scale;
      return <button type="button" key={item.id} aria-label={`切换为${item.label}模式`} title={item.label}
        aria-pressed={mode === item.id} onClick={() => choose(item.id)}><Icon size={15} />{!compact && <span>{item.label}</span>}</button>;
    })}
  </div>;
}
