"use client";

import "./entry-directory.css";
import Link from "next/link";
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { Plus, Search } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { CaseTile } from "@/components/CaseTile";
import { Nil, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";

type EntryStep = Extract<WorkflowStepCode, "materials" | "legal_research" | "case_retrieval">;

const MODES: Record<EntryStep, { title: string; action: string; detail: string }> = {
  materials: { title: "材料脱敏", action: "进入材料处理", detail: "先脱敏，再让材料离开本机" },
  legal_research: { title: "法律依据", action: "打开法律依据", detail: "核对法规来源、效力与版本" },
  case_retrieval: { title: "类案参考", action: "打开类案参考", detail: "比较候选案例的立场与差异" },
};

/** 研究入口：选一件案件，直接进到对应步骤。 */
export function CaseEntryDirectory({ step, aiOnly = false }: { step: EntryStep; aiOnly?: boolean }) {
  const [items, setItems] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const meta = MODES[step];

  async function load() {
    setLoading(true);
    setError("");
    try {
      setItems((await loadCaseOverviews()).sort(recentFirst));
    } catch {
      setError("暂时无法读取案件目录，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const usable = useMemo(() => items.filter((item) => !aiOnly || item.case.workflow_mode === "ai_case"), [aiOnly, items]);
  const filtered = useMemo(() => {
    const text = query.trim().toLowerCase();
    return usable.filter((item) => `${item.case.title} ${item.case.case_no} ${item.case.case_type}`.toLowerCase().includes(text));
  }, [query, usable]);

  return <>
    <header className="page-heading">
      <Title>{meta.title}</Title>
      <div className="acts">
        <label className="find entry-search"><Search /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索案件名称或编号" aria-label="搜索案件目录" /></label>
      </div>
    </header>
    <section className="entry-directory" aria-label={meta.action}>
      <aside className="block-ok entry-lead">
        <b className="n">{loading || error ? "—" : filtered.length}</b>
        <h2>件案件可以处理</h2>
        <p>{meta.detail}</p>
      </aside>
      <div className="min-w-0">
        {loading ? <LoadingState label="正在读取案件目录" />
          : error ? <ErrorState message={error} onRetry={() => void load()} />
          : !filtered.length ? <Nil title={usable.length ? "没有匹配的案件" : "还没有可以处理的案件"}>{!usable.length && <Link className="button-primary" href="/cases/new"><Plus />新建案件</Link>}</Nil>
          : <ul className="tiles">{filtered.map((item, index) => <li key={item.case.id} style={{ "--i": Math.min(index, 20) } as CSSProperties}>
            <CaseTile row={item} href={`/cases/${item.case.id}?step=${step}`} label={`${meta.action}：${item.case.title}`} />
          </li>)}</ul>}
      </div>
    </section>
  </>;
}
