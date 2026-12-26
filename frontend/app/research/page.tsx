"use client";

import "./research.css";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, BookOpenCheck, Plus, Search, SearchCheck, ShieldCheck } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { caseTone } from "@/lib/case-stages";
import { formatEntityCode } from "@/lib/ui-config";
import { Nil, Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

const ENTRIES = [
  { href: "/redaction", title: "材料脱敏", detail: "先遮掉个人信息，再交给模型", icon: ShieldCheck, block: "block-ok" },
  { href: "/research/laws", title: "法律依据", detail: "法规来源、效力与版本", icon: BookOpenCheck, block: "block-near" },
  { href: "/research/cases", title: "类案参考", detail: "候选案例的立场与差异", icon: SearchCheck, block: "block-miss" },
] as const;

export default function ResearchPage() {
  const [items, setItems] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setItems((await loadCaseOverviews()).sort(recentFirst));
    } catch {
      setError("暂时无法读取案件研究工作区，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const filtered = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return items.filter((item) => `${item.case.title} ${item.case.case_type} ${item.case.case_no}`.toLowerCase().includes(normalized));
  }, [items, query]);

  return (
    <div className="research-desk">
      <header className="page-heading"><Title>法律研究</Title></header>
      <nav className="research-entries" aria-label="研究入口">
        {ENTRIES.map(({ href, title, detail, icon: Icon, block }, index) => <Link key={href} href={href} className={`rv ${block}`} style={{ "--i": index } as React.CSSProperties}>
          <h2>{title}</h2><p>{detail}</p><Icon strokeWidth={1.4} aria-hidden="true" />
        </Link>)}
      </nav>

      <section aria-labelledby="research-cases-title">
        <div className="section-header mt-8">
          <h2 id="research-cases-title">选择案件开始研究</h2>
          <label className="find"><Search /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索案件" aria-label="搜索研究案件" /></label>
        </div>
        {loading ? <LoadingState label="正在读取案件研究状态" />
          : error ? <ErrorState message={error} onRetry={() => void load()} />
          : !filtered.length ? <Nil title={items.length ? "没有匹配的案件" : "还没有案件"}>{!items.length && <Link href="/cases/new" className="button-primary"><Plus />新建案件</Link>}</Nil>
          : <div className="research-case-list card">
            {filtered.map((item) => (
              <article key={item.case.id} className="research-case-row">
                <Pip tone={caseTone(item)} />
                <div className="min-w-0">
                  <h3>{item.case.title}</h3>
                  <p>{formatEntityCode("case", item.case.id)} · {item.case.case_type || "案件分析"} · {item.stage_label} · F{item.case.fact_version}/I{item.case.issue_version}</p>
                </div>
                <ReasoningStatusBadge status={item.status} />
                <div className="research-case-actions">
                  <Link className="btn quiet sm" href={`/cases/${item.case.id}?step=materials`}><ShieldCheck />材料安全</Link>
                  {item.case.workflow_mode === "ai_case" ? <>
                    <Link className="btn quiet sm" href={`/cases/${item.case.id}?step=legal_research`}><BookOpenCheck />法律依据</Link>
                    <Link className="btn quiet sm" href={`/cases/${item.case.id}?step=case_retrieval`}><SearchCheck />类案参考</Link>
                  </> : <>
                    <span title="标准案件不启用自动法律研究"><BookOpenCheck />标准流程</span>
                    <span title="标准案件不启用自动类案检索"><SearchCheck />未启用</span>
                  </>}
                  <Link href={`/cases/${item.case.id}?step=legal_analysis`} className="icon-button" aria-label={`进入${item.case.title}分析意见`}><ArrowRight /></Link>
                </div>
              </article>
            ))}
          </div>}
      </section>
      <p className="mt-6 text-sm text-ink-3">引用前请核验原文。</p>
    </div>
  );
}
