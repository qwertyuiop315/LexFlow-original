"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, FileText, Plus, Search } from "lucide-react";
import { api, type CaseOverview } from "@/lib/api";
import { PageHeading } from "@/components/ui/ReasoningUI";
import { AILegalLibrary } from "@/components/AILegalLibrary";

export function LegalDocumentWorkbench() {
  const [cases, setCases] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<CaseOverview[]>("/cases/overview").then((rows) => { if (active) setCases(rows); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "案件列表加载失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  const rows = cases.filter(({ case: item }) => `${item.title} ${item.case_no}`.includes(query));
  return <section className="legal-document-index">
    <PageHeading  title="法律文书" 
      action={<Link href="/cases/new" className="button-primary"><Plus size={16} />新建案件</Link>} />
    <AILegalLibrary variant="documents" />
    <div className="legal-document-filter"><label><Search size={16} /><input aria-label="搜索文书所属案件" placeholder="搜索案件名称或案号" value={query} onChange={(event) => setQuery(event.target.value)} /></label><span>{loading ? "读取中…" : `${rows.length} 个案件`}</span></div>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {loading ? <p className="text-sm text-slate-500">正在加载案件…</p> : <div className="legal-document-grid">{rows.map(({ case: item, legal_document_count: count }) => <Link key={item.id} href={count > 0 ? `/cases/${item.id}?step=redaction` : `/cases/${item.id}?step=report`} className="legal-document-card"><div className="legal-document-card-top"><span><FileText size={21} /></span><span className="legal-document-state">{item.report_version > 0 ? `文书 V${item.report_version}` : count > 0 ? `已归档 ${count} 份文书` : "待起草"}</span></div><h2>{item.title}</h2><p>{item.case_no || "未登记案号"} · {item.case_type || "案件"}</p><div className="legal-document-card-action">{count > 0 ? "查看归档文书" : "准备文书"}<ArrowUpRight size={16} /></div></Link>)}</div>}
    {!loading && !error && !rows.length && <div className="rounded-lg border border-line bg-white p-6 text-sm text-slate-500">暂无匹配案件。<Link className="ml-2 underline" href="/cases/new">新建案件</Link></div>}
  </section>;
}
