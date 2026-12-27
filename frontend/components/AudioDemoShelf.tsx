"use client";

import { Check, Play } from "lucide-react";
import { useState } from "react";
import { EvidenceShelf, SampleCard } from "@/components/EvidenceWorkspaceUI";
import { Seg } from "@/components/ui/Slide";
import examples from "@/lib/audio-examples.json";

export type AudioExample = typeof examples[number];
const GROUPS = [{ value: "synthetic", label: "合成语音" }, { value: "real", label: "真实录音" }];

/** 卡片插图：每条录音一段固定的起伏，只作辨认，不代表真实波形。 */
function Ripple({ seed }: { seed: string }) {
  const base = Array.from(seed).reduce((sum, char) => sum * 31 + char.charCodeAt(0) & 0xffff, 7);
  return <span className="ripple">{Array.from({ length: 26 }, (_, index) => {
    const swell = Math.sin((index + base % 9) / 26 * Math.PI * 2.4) * .5 + .5;
    return <i key={index} style={{ "--h": .12 + swell * .5 + ((base >> index % 12) % 7) / 18, "--i": index } as React.CSSProperties} />;
  })}</span>;
}

export function AudioDemoShelf({ active, disabled, onAnalyze }: { active?: string; disabled: boolean; onAnalyze: (sample: AudioExample) => void }) {
  const [group, setGroup] = useState("synthetic");
  return <EvidenceShelf label="音频公开样本" title="公开录音" count={examples.length}
    filter={<Seg small label="音频案例分组" options={GROUPS} value={group} onChange={setGroup} />}>
    {examples.filter(sample => sample.label === group).map(sample => <SampleCard key={sample.id} label={`检测公开录音 ${sample.title}`} title={sample.title}
      note={`${sample.duration.toFixed(1)} 秒 · ${sample.publisher}`} selected={sample.id === active} disabled={disabled} onOpen={() => onAnalyze(sample)}
      art={<Ripple seed={sample.id} />} icon={active === sample.id ? <Check /> : <Play />} />)}
  </EvidenceShelf>;
}
