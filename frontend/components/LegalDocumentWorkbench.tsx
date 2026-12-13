"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Archive, ArrowUpRight, FileText, Plus, Search, SquarePen } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { PageHeading } from "@/components/ui/ReasoningUI";
import { AILegalLibrary } from "@/components/AILegalLibrary";

function hasDocument(row: CaseOverview) {
  return row.case.report_version > 0 || row.legal_document_count > 0;
}

export function LegalDocumentWorkbench() {
  const [cases, setCases] = useState<CaseOverview[]>([]);
  const [query, setQuery] = useState("");
  const [archive, setArchive] = useState(false);
  const [savedOnly, setSavedOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(false);
    loadCaseOverviews(controller.signal)
      .then(data => { if (!controller.signal.aborted) setCases(data.sort(recentFirst)); })
      .catch(() => { if (!controller.signal.aborted) setError(true); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const tokens = query.trim().normalize("NFKC").toLowerCase().split(/\s+/).filter(Boolean);
  const rows = cases.filter(row => {
    if (savedOnly && !hasDocument(row)) return false;
    const item = row.case;
    const text = [item.title, item.case_no, `LF-${item.id}`, item.case_type, item.claimant, item.employer,
      ...(row.legal_documents?.map(doc => doc.filename) ?? [])].join(" ").normalize("NFKC").toLowerCase();
    return tokens.every(token => text.includes(token));
  });
  return <section className="legal-document-index">
    <PageHeading title="法律文书" action={<Link href="/cases/new" className="button-secondary"><Plus size={16}/>新建案件</Link>} />
    <div className="document-switch" role="group" aria-label="文书视图">
      <button type="button" aria-pressed={!archive} onClick={() => setArchive(false)}><SquarePen size={16}/>文书起草</button>
      <button type="button" aria-pressed={archive} onClick={() => setArchive(true)}><Archive size={16}/>案件文书</button>
    </div>
    {error && <div role="alert" className="document-message">案件列表读取失败<button className="button-secondary" onClick={() => setReload(n => n + 1)}>重试</button></div>}
    <div hidden={archive} className="document-editor">
      <AILegalLibrary variant="documents" matters={cases} onArchive={() => setReload(n => n + 1)} />
    </div>
    {archive && <>
      <div className="legal-document-filter">
        <label><Search size={17}/><input type="search" aria-label="搜索文书所属案件" placeholder="案名、案号、当事人或文件名" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <button type="button" aria-pressed={savedOnly} onClick={() => setSavedOnly(value => !value)}>已有文书</button>
        <span aria-live="polite">{loading ? "读取中…" : `${rows.length} 个案件`}</span>
      </div>
      <div className="legal-document-grid" aria-busy={loading}>
        {rows.map(({ case: item, legal_document_count: count, legal_documents: docs }) =>
          <article key={item.id} className="legal-document-card">
            <div className="legal-document-card-top"><span><FileText size={19}/></span>
              <span className="legal-document-state">{count ? `归档 ${count} 份` : item.report_version ? `意见书 V${item.report_version}` : "待起草"}</span>
            </div>
            <h2>{item.title}</h2>
            <p>{item.case_no || `LF-${item.id}`} · {item.case_type || "未分类"}</p>
            {docs?.map(doc => <Link className="document-ref" key={doc.report_id}
              href={`/legal-docs?report=${encodeURIComponent(doc.report_id)}&matter=${item.id}`} target="_blank" rel="noopener">
              <FileText size={15}/><span>{doc.filename}</span><time>{doc.uploaded_at?.slice(0,10)}</time><ArrowUpRight size={15}/>
            </Link>)}
            <div className="legal-document-card-action">
              <Link href={`/cases/${item.id}?step=redaction`}>{count > 0 ? "查看归档文书" : "案件材料"}</Link>
              <Link href={`/cases/${item.id}?step=report`}>{item.report_version ? `意见书 V${item.report_version}` : "准备意见书"}<ArrowUpRight size={15}/></Link>
            </div>
          </article>)}
      </div>
      {!loading && !error && !rows.length && <div className="document-message">{!cases.length ? "暂无案件" : <>没有匹配的案件<button className="button-secondary" onClick={() => { setQuery(""); setSavedOnly(false); }}>清空筛选</button></>}</div>}
    </>}
  </section>;
}
