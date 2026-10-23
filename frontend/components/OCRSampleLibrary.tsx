"use client";

import { ChevronLeft, ChevronRight, ScanText, Check } from "lucide-react";
import { useState } from "react";
import { OCR_EXAMPLES, type OCRExample } from "@/lib/ocr-examples";

export function OCRSampleLibrary({ active, disabled, onRecognize }: { active?: string; disabled: boolean; onRecognize: (sample: OCRExample) => void }) {
  const [category, setCategory] = useState("全部");
  const [page, setPage] = useState(0);
  const filtered = OCR_EXAMPLES.filter(sample => category === "全部" || sample.category === category);
  const pages = Math.ceil(filtered.length / 3);
  return <section className="demo-shelf ocr-sample-library" aria-label="OCR 公开材料">
    <header className="demo-shelf-heading"><h2>公开材料 <small>{OCR_EXAMPLES.length}</small></h2>
      <div className="demo-shelf-filters" role="group" aria-label="文字识别案例分类">{["全部", "采购合同", "行政文书", "合同文本", "诉讼表格"].map(name => <button key={name} aria-pressed={category === name} onClick={() => { setCategory(name); setPage(0); }}>{name}</button>)}</div>
      <div className="demo-shelf-pager"><button aria-label="上一组文字识别案例" disabled={!page} onClick={() => setPage(page - 1)}><ChevronLeft size={15} /></button><span>{page + 1} / {pages}</span><button aria-label="下一组文字识别案例" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}><ChevronRight size={15} /></button></div>
    </header>
    <div className="demo-shelf-grid">{filtered.slice(page * 3, page * 3 + 3).map(sample => <button key={sample.id} className="demo-shelf-card ocr-sample-card" disabled={disabled} data-selected={active === sample.id} onClick={() => onRecognize(sample)} aria-label={`识别公开材料 ${sample.title} 第${sample.page}页`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={sample.poster} alt="" loading="lazy" />
      <span><strong>{sample.title}</strong><small>第 {sample.page} 页 · {sample.document_kind}</small><em><ScanText size={12} />识别</em></span>
      <i>{active === sample.id ? <Check size={16} /> : <ScanText size={16} />}</i>
    </button>)}</div>
  </section>;
}
