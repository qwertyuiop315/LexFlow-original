"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpenCheck,
  FileSearch,
  Plus,
  Search,
  SearchCheck,
  ShieldCheck,
} from "lucide-react";
import { type CaseOverview } from "@/lib/api";
import { EntityCode, ErrorState, LoadingState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

export default function ResearchPage() {
  const [items, setItems] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setItems(await loadCaseOverviews());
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
      <header className="research-heading">
        <div>
          <h1>法律研究</h1>
        </div>
        <Link href="/cases/new" className="button-primary"><Plus size={16} />新建案件</Link>
      </header>

      <section className="research-assurance">
        <Link href="/redaction"><ShieldCheck size={18} /><span><strong>材料脱敏</strong></span><ArrowRight size={14} /></Link>
        <Link href="/research/laws"><BookOpenCheck size={18} /><span><strong>法律依据</strong></span><ArrowRight size={14} /></Link>
        <Link href="/research/cases"><SearchCheck size={18} /><span><strong>类案立场</strong></span><ArrowRight size={14} /></Link>
      </section>

      <section className="research-case-section">
        <div className="desk-section-heading">
          <div><h2>案件研究</h2><p>{items.length} 个案件</p></div>
          <label className="research-search"><Search size={14} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索案件" aria-label="搜索研究案件" /></label>
        </div>

        {loading && <LoadingState label="正在读取案件研究状态" />}
        {error && <ErrorState message={error} onRetry={() => void load()} />}

        {!loading && !error && !filtered.length && (
          <div className="desk-empty-state">
            <FileSearch size={20} />
            <div><strong>{items.length ? "没有匹配案件" : "暂无案件"}</strong></div>
          </div>
        )}

        {!loading && !error && filtered.length > 0 && (
          <div className="research-case-list">
            {filtered.map((item) => (
              <article key={item.case.id} className="research-case-row">
                <div className="research-case-main">
                  <EntityCode kind="case" id={item.case.id} />
                  <div>
                    <h3>{item.case.title}</h3>
                    <p>{item.case.case_type || "案件分析"} · 当前阶段 {item.stage_label} · F{item.case.fact_version}/I{item.case.issue_version}</p>
                  </div>
                </div>
                <ReasoningStatusBadge status={item.status} />
                <div className="research-case-actions">
                  <Link href={`/cases/${item.case.id}?step=materials`}><ShieldCheck size={14} />材料安全</Link>
                  {item.case.workflow_mode === "ai_case" ? (
                    <>
                      <Link href={`/cases/${item.case.id}?step=legal_research`}><BookOpenCheck size={14} />法律依据</Link>
                      <Link href={`/cases/${item.case.id}?step=case_retrieval`}><SearchCheck size={14} />类案参考</Link>
                    </>
                  ) : (
                    <>
                      <span title="标准案件不启用自动法律研究"><BookOpenCheck size={14} />标准流程</span>
                      <span title="标准案件不启用自动类案检索"><SearchCheck size={14} />未启用</span>
                    </>
                  )}
                  <Link href={`/cases/${item.case.id}?step=legal_analysis`} className="research-open" aria-label={`进入${item.case.title}分析意见`}><ArrowRight size={15} /></Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <footer className="research-boundary">
        <p>引用前请核验原文。</p>
      </footer>
    </div>
  );
}
