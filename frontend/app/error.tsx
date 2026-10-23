"use client";

import { AlertTriangle, RefreshCw, Scale } from "lucide-react";

export default function ErrorPage({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="route-state">
      <div className="route-state-mark"><Scale size={20} /></div>
      <AlertTriangle size={24} className="text-[var(--danger)]" />
      <div>
        <h1>页面加载失败</h1>
      </div>
      <button type="button" className="button-primary" onClick={reset}><RefreshCw size={16} />重新加载</button>
    </main>
  );
}
