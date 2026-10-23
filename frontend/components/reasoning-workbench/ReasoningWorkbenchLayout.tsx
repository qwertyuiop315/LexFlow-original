"use client";

import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { PanelLeftOpen, PanelRightOpen, X } from "lucide-react";

type RailRenderProps = {
  collapsed: boolean;
  onToggle: () => void;
};

export function ReasoningWorkbenchLayout({
  header,
  reasoningRail,
  contextRail,
  children,
  compactRails = false,
  focusMode = false,
}: {
  header: ReactNode;
  reasoningRail: (props: RailRenderProps) => ReactNode;
  contextRail: (props: RailRenderProps) => ReactNode;
  children: ReactNode;
  compactRails?: boolean;
  focusMode?: boolean;
}) {
  const [workflowCollapsed, setWorkflowCollapsed] = useState(compactRails);
  const [contextCollapsed, setContextCollapsed] = useState(true);
  const [workflowDrawerOpen, setWorkflowDrawerOpen] = useState(false);
  const [contextDrawerOpen, setContextDrawerOpen] = useState(false);

  useEffect(() => {
    const workflowStored = window.localStorage.getItem("lexflow:workflow-rail-collapsed");
    const contextStored = window.localStorage.getItem("lexflow:context-rail-collapsed");
    if (workflowStored !== null) setWorkflowCollapsed(workflowStored === "true");
    if (contextStored !== null) setContextCollapsed(contextStored === "true");
    else setContextCollapsed(true);
  }, []);

  useEffect(() => {
    if (compactRails) {
      setWorkflowCollapsed(true);
      setContextCollapsed(true);
    }
  }, [compactRails]);

  function toggleWorkflow() {
    setWorkflowCollapsed((value) => {
      const next = !value;
      window.localStorage.setItem("lexflow:workflow-rail-collapsed", String(next));
      return next;
    });
  }

  function toggleContext() {
    setContextCollapsed((value) => {
      const next = !value;
      window.localStorage.setItem("lexflow:context-rail-collapsed", String(next));
      return next;
    });
  }

  const effectiveWorkflowCollapsed = focusMode || workflowCollapsed;
  const effectiveContextCollapsed = focusMode || contextCollapsed;
  const gridStyle = {
    "--workflow-rail-width": effectiveWorkflowCollapsed ? "54px" : "218px",
    "--context-rail-width": effectiveContextCollapsed ? "46px" : "310px",
  } as CSSProperties;

  return (
    <div className="workbench-frame">
      <div className="workbench-header">{header}</div>

      <div className="workbench-mobile-tools">
        <button type="button" className="button-secondary" onClick={() => setWorkflowDrawerOpen(true)}>
          <PanelLeftOpen size={16} />流程
        </button>
        <button type="button" className="button-secondary" onClick={() => setContextDrawerOpen(true)}>
          <PanelRightOpen size={16} />案件依据
        </button>
      </div>

      <div className="workbench-grid" style={gridStyle}>
        <aside className="workbench-rail workbench-rail-workflow">
          {reasoningRail({ collapsed: effectiveWorkflowCollapsed, onToggle: focusMode ? () => undefined : toggleWorkflow })}
        </aside>
        <main className="workbench-main">{children}</main>
        <aside className="workbench-rail workbench-rail-context">
          {contextRail({ collapsed: effectiveContextCollapsed, onToggle: focusMode ? () => undefined : toggleContext })}
        </aside>
      </div>

      {workflowDrawerOpen && (
        <div className="workbench-drawer-layer" role="dialog" aria-modal="true" aria-label="案件流程">
          <button className="absolute inset-0 bg-slate-950/30" aria-label="关闭案件流程" onClick={() => setWorkflowDrawerOpen(false)} />
          <aside className="workbench-drawer workbench-drawer-left">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold text-ink">案件流程</h2>
              <button type="button" className="button-secondary h-9 w-9 p-0" aria-label="关闭案件流程" onClick={() => setWorkflowDrawerOpen(false)}><X size={17} /></button>
            </div>
            {reasoningRail({ collapsed: false, onToggle: () => setWorkflowDrawerOpen(false) })}
          </aside>
        </div>
      )}

      {contextDrawerOpen && (
        <div className="workbench-drawer-layer" role="dialog" aria-modal="true" aria-label="案件依据">
          <button className="absolute inset-0 bg-slate-950/30" aria-label="关闭案件依据" onClick={() => setContextDrawerOpen(false)} />
          <aside className="workbench-drawer workbench-drawer-right">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold text-ink">案件依据</h2>
              <button type="button" className="button-secondary h-9 w-9 p-0" aria-label="关闭案件依据" onClick={() => setContextDrawerOpen(false)}><X size={17} /></button>
            </div>
            {contextRail({ collapsed: false, onToggle: () => setContextDrawerOpen(false) })}
          </aside>
        </div>
      )}
    </div>
  );
}
