"use client";

import { Check, ScanText } from "lucide-react";
import { useState } from "react";
import { EvidenceShelf, SampleCard, ShelfPager } from "@/components/EvidenceWorkspaceUI";
import { Seg } from "@/components/ui/Slide";
import { OCR_EXAMPLES, type OCRExample } from "@/lib/ocr-examples";

const CATEGORIES = ["全部", "采购合同", "行政文书", "合同文本", "诉讼表格"].map((value) => ({ value, label: value }));

export function OCRSampleLibrary({ active, disabled, onRecognize }: { active?: string; disabled: boolean; onRecognize: (sample: OCRExample) => void }) {
  const [category, setCategory] = useState("全部");
  const [page, setPage] = useState(0);
  const filtered = OCR_EXAMPLES.filter(sample => category === "全部" || sample.category === category);
  return <EvidenceShelf label="OCR 公开材料" title="公开材料" count={OCR_EXAMPLES.length}
    filter={<Seg small label="文字识别案例分类" options={CATEGORIES} value={category} onChange={(name) => { setCategory(name); setPage(0); }} />}
    pager={<ShelfPager name="文字识别案例" page={page} pages={Math.ceil(filtered.length / 3)} onPage={setPage} />}>
    {filtered.slice(page * 3, page * 3 + 3).map(sample => <SampleCard key={sample.id} label={`识别公开材料 ${sample.title} 第${sample.page}页`} title={sample.title}
      note={`第 ${sample.page} 页 · ${sample.document_kind}`} selected={active === sample.id} disabled={disabled} onOpen={() => onRecognize(sample)}
      // eslint-disable-next-line @next/next/no-img-element
      art={<img src={sample.poster} alt="" loading="lazy" />} icon={active === sample.id ? <Check /> : <ScanText />} />)}
  </EvidenceShelf>;
}
