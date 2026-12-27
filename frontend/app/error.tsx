"use client";

import { RefreshCw } from "lucide-react";
import { Trio } from "@/components/ui/Display";

export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <div className="route-state" role="alert">
    <Trio quiet />
    <h1>页面加载失败</h1>
    <button type="button" className="button-primary" onClick={reset}><RefreshCw />重新加载</button>
  </div>;
}
