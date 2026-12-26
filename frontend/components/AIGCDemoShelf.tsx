"use client";

import { Check, LoaderCircle, Play } from "lucide-react";
import { useState } from "react";
import { EvidenceShelf, SampleCard, ShelfPager } from "@/components/EvidenceWorkspaceUI";
import { Seg } from "@/components/ui/Slide";
import { CATALOG_BY_ID, DEMO_CURATED_IDS, DEMO_REAL_IDS } from "@/lib/aigc-catalog";
import type { Source } from "@/lib/aigc-analysis";

const GROUPS = [{ value: "generated", label: "AI 生成" }, { value: "real", label: "真实对照" }] as const;

export function AIGCDemoShelf({ active, running, completed, disabled, onAnalyze }: {
  active: string; running: boolean; completed: boolean; disabled: boolean; onAnalyze: (source: Source) => void;
}) {
  const [group, setGroup] = useState<"generated" | "real">("generated");
  const [page, setPage] = useState(0);
  const ids = group === "generated" ? DEMO_CURATED_IDS : DEMO_REAL_IDS;
  return <EvidenceShelf label="公开样本" title="公开样本" count={DEMO_CURATED_IDS.length + DEMO_REAL_IDS.length}
    filter={<Seg small label="公开样本分组" options={GROUPS} value={group} onChange={(value) => { setGroup(value); setPage(0); }} />}
    pager={<ShelfPager name="公开样本" page={page} pages={Math.ceil(ids.length / 3)} onPage={setPage} />}>
    {ids.slice(page * 3, page * 3 + 3).map(id => {
      const source = CATALOG_BY_ID.get(id);
      if (!source) return null;
      return <SampleCard key={id} label={`检测公开样本 ${source.title}`} title={source.title} note={`${source.scene} · ${group === "generated" ? source.family : "真实来源"}`}
        selected={active === id} disabled={disabled} onOpen={() => onAnalyze(source)}
        // eslint-disable-next-line @next/next/no-img-element
        art={<img src={source.poster} alt="" loading="lazy" />}
        icon={active === id && running ? <LoaderCircle className="animate-spin" /> : active === id && completed ? <Check /> : <Play />} />;
    })}
  </EvidenceShelf>;
}
