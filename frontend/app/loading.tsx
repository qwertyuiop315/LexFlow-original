import { Loader2, Scale } from "lucide-react";

export default function Loading() {
  return (
    <main className="route-state">
      <div className="route-state-mark"><Scale size={20} /></div>
      <Loader2 size={18} className="animate-spin text-[var(--court)]" />
      <div>
        <h1>加载中</h1>
      </div>
    </main>
  );
}
