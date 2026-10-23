import Link from "next/link";
import { ArrowLeft, FileQuestion, Scale } from "lucide-react";

export default function NotFound() {
  return (
    <main className="route-state">
      <div className="route-state-mark"><Scale size={20} /></div>
      <span className="route-state-code">404</span>
      <FileQuestion size={24} className="text-[var(--muted)]" />
      <div>
        <h1>未找到该工作区</h1>
      </div>
      <Link href="/" className="button-primary"><ArrowLeft size={16} />返回案件工作台</Link>
    </main>
  );
}
