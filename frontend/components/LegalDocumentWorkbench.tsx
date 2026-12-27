"use client";

import "./legal-documents.css";
import Link from "next/link";
import { useEffect, useState, type CSSProperties } from "react";
import { Archive, ArrowRight, ArrowUpRight, FileText, Plus, Search, SquarePen } from "lucide-react";
import type { CaseOverview } from "@/lib/api";
import { loadCaseOverviews, recentFirst } from "@/lib/case-overviews";
import { hasDocuments } from "@/lib/case-stages";
import { AILegalLibrary } from "@/components/AILegalLibrary";
import { Nil, Pip, Title } from "@/components/ui/Display";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Seg } from "@/components/ui/Slide";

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
    if (savedOnly && !hasDocuments(row)) return false;
    const item = row.case;
    const text = [item.title, item.case_no, `LF-${item.id}`, item.case_type, item.claimant, item.employer,
      ...(row.legal_documents?.map(doc => doc.filename) ?? [])].join(" ").normalize("NFKC").toLowerCase();
    return tokens.every(token => text.includes(token));
  });
  const ready = rows.filter(hasDocuments);
  const waiting = rows.filter(row => !hasDocuments(row));
  const clear = () => { setQuery(""); setSavedOnly(false); };
  return <div className="legal-documents">
    <header className="page-heading">
      <Title>法律文书</Title>
      <Seg label="文书视图" value={archive ? "archive" : "draft"} onChange={value => setArchive(value === "archive")}
        options={[{ value: "draft", label: <><SquarePen aria-hidden="true" />文书起草</> }, { value: "archive", label: <><Archive aria-hidden="true" />案件文书</> }]} />
    </header>
    {error && <div className="mb-4"><ErrorState message="案件列表读取失败" onRetry={() => setReload(n => n + 1)} /></div>}
    <div hidden={archive}>
      <AILegalLibrary variant="documents" matters={cases} onArchive={() => setReload(n => n + 1)} />
    </div>
    {archive && <section aria-label="案件文书" aria-busy={loading}>
      <div className="document-filter">
        <label className="find"><Search /><input type="search" aria-label="搜索文书所属案件" placeholder="案名、案号、当事人或文件名" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <label className="document-saved"><input type="checkbox" className="sw" checked={savedOnly} onChange={event => setSavedOnly(event.target.checked)} />只看已有文书的</label>
        {!loading && <span aria-live="polite">{rows.length} 件案件</span>}
      </div>
      {loading && !cases.length ? <LoadingState label="正在读取案件" />
        : !error && !rows.length ? <Nil title={cases.length ? "没有匹配的案件" : "还没有案件"}>{cases.length ? <button type="button" className="button-secondary" onClick={clear}>清空筛选</button> : <Link href="/cases/new" className="button-primary"><Plus />新建案件</Link>}</Nil>
        : <div className="document-columns">
          <ul className="document-wall">{ready.map(({ case: item, legal_document_count: count, legal_documents: docs }, index) => <li key={item.id} className="document-card card rv" style={{ "--i": Math.min(index, 12) } as CSSProperties}>
            <p><Pip tone="ok" />{count ? `归档 ${count} 份` : `意见书 V${item.report_version}`}</p>
            <h2>{item.title}</h2>
            <small>{item.case_no || `LF-${item.id}`} · {item.case_type || "未分类"}</small>
            {docs?.map(doc => <Link className="document-ref" key={doc.report_id} href={`/legal-docs?report=${encodeURIComponent(doc.report_id)}&matter=${item.id}`} target="_blank" rel="noopener">
              <FileText /><span>{doc.filename}</span><time>{doc.uploaded_at?.slice(5, 10)}</time><ArrowUpRight />
            </Link>)}
            <footer>
              <Link className="btn quiet sm" href={`/cases/${item.id}?step=redaction`}>{count > 0 ? "查看归档文书" : "案件材料"}</Link>
              <Link className="btn sm" href={`/cases/${item.id}?step=report`}>{item.report_version ? `意见书 V${item.report_version}` : "准备意见书"}<ArrowRight /></Link>
            </footer>
          </li>)}
            {!ready.length && <li className="nil card"><strong>还没有成稿的文书</strong><button type="button" className="button-primary" onClick={() => setArchive(false)}><SquarePen />去起草</button></li>}
          </ul>
          {waiting.length > 0 && <section className="document-waiting card">
            <h2>待起草<small>{waiting.length}</small></h2>
            <ul>{waiting.map(({ case: item, stage_label }) => <li key={item.id}>
              <Pip tone="none" /><div><strong>{item.title}</strong><small>{item.case_no || `LF-${item.id}`} · {stage_label}</small></div>
              <Link className="btn quiet sm" href={`/cases/${item.id}?step=redaction`} aria-label={`案件材料：${item.title}`}>案件材料</Link>
              <Link className="btn sm" href={`/cases/${item.id}?step=report`} aria-label={`准备意见书：${item.title}`}>准备意见书<ArrowRight /></Link>
            </li>)}</ul>
          </section>}
        </div>}
    </section>}
  </div>;
}
