"use client";

import { loadCaseOverviews } from "@/lib/case-overviews";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { ArrowRight, BookOpenCheck, Search, SearchCheck, ShieldCheck } from "lucide-react";
import { type CaseOverview } from "@/lib/api";
import type { WorkflowStepCode } from "@/lib/workflow-config";
import { EntityCode, ErrorState, LoadingState, ReasoningStatusBadge } from "@/components/ui/ReasoningUI";

const modeMeta = {
  materials: {
    icon: ShieldCheck,
    action: "进入材料处理",
    detail: "材料、脱敏与外发边界",
  },
  legal_research: {
    icon: BookOpenCheck,
    action: "打开法律依据",
    detail: "法规来源、效力与版本核验",
  },
  case_retrieval: {
    icon: SearchCheck,
    action: "打开类案参考",
    detail: "候选案例、立场与差异比较",
  },
} as const;

export function CaseEntryDirectory({
  step,
  aiOnly = false,
}: {
  step: Extract<WorkflowStepCode, "materials" | "legal_research" | "case_retrieval">;
  aiOnly?: boolean;
}) {
  const [items, setItems] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const meta = modeMeta[step];
  const Icon = meta.icon;

  async function load() {
    setLoading(true);
    setError("");
    try {
      setItems(await loadCaseOverviews());
    } catch {
      setError("暂时无法读取案件目录，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const filtered = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return items.filter((item) => {
      if (aiOnly && item.case.workflow_mode !== "ai_case") return false;
      return `${item.case.title} ${item.case.case_no} ${item.case.case_type}`
        .toLowerCase()
        .includes(normalized);
    });
  }, [aiOnly, items, query]);

  return (
    <section className="entry-directory" aria-label={meta.action}>
      <header className="entry-directory-header">
        <div>
          <span><Icon size={15} />{meta.detail}</span>
          <strong>选择案件继续</strong>
        </div>
        <label className="entry-directory-search">
          <Search size={15} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索案件名称或编号"
            aria-label="搜索案件目录"
          />
        </label>
      </header>

      {loading && <LoadingState label="正在读取案件目录" />}
      {error && <ErrorState message={error} onRetry={() => void load()} />}

      {!loading && !error && !filtered.length && (
        <div className="entry-directory-empty">
          <Icon size={19} />
          <span>{items.length ? "当前筛选下没有匹配案件。" : "尚无可进入的案件工作区。"}</span>
        </div>
      )}

      {!loading && !error && filtered.length > 0 && (
        <div className="entry-directory-list">
          {filtered.map((item, index) => (
            <Link
              href={`/cases/${item.case.id}?step=${step}`}
              className="entry-directory-row"
              style={{ "--entry-index": index } as CSSProperties}
              key={item.case.id}
            >
              <EntityCode kind="case" id={item.case.id} />
              <span className="entry-directory-copy">
                <strong>{item.case.title}</strong>
                <small>{item.case.case_no || `C-${String(item.case.id).padStart(2, "0")}`} · {item.case.case_type} · F{item.case.fact_version}/I{item.case.issue_version}</small>
              </span>
              <ReasoningStatusBadge status={item.status} />
              <span className="entry-directory-action">{meta.action}<ArrowRight size={14} /></span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
