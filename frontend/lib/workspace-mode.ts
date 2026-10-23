export type WorkspaceMode = "corporate" | "lawyer";

export const WORKSPACE_MODE_KEY = "lexflow:workspace-mode";
export const WORKSPACE_MODES = [
  { id: "corporate", label: "企业法务", href: "/corporate" },
  { id: "lawyer", label: "执业律师", href: "/lawyer" },
] as const;

export function isWorkspaceMode(value: unknown): value is WorkspaceMode {
  return value === "corporate" || value === "lawyer";
}

export function workspaceModeFromPath(path: string): WorkspaceMode | null {
  return path === "/corporate" ? "corporate" : path === "/lawyer" ? "lawyer" : null;
}

export function isWorkspaceHome(path: string) {
  return path === "/" || workspaceModeFromPath(path) !== null;
}

export function workspaceModeHome(mode: WorkspaceMode) {
  return mode === "corporate" ? "/corporate" : "/lawyer";
}
