"use client";

import { AudioLines, Check, Play } from "lucide-react";
import { useState } from "react";
import examples from "@/lib/audio-examples.json";

export type AudioExample = typeof examples[number];
export function AudioDemoShelf({ active, disabled, onAnalyze }: { active?: string; disabled: boolean; onAnalyze: (sample: AudioExample) => void }) {
  const [group, setGroup] = useState("synthetic");
  return <section className="demo-shelf" aria-label="音频公开样本">
    <header className="demo-shelf-heading"><h2>公开录音 <small>{examples.length}</small></h2><div className="demo-shelf-filters" role="group" aria-label="音频案例分组"><button aria-pressed={group === "synthetic"} onClick={() => setGroup("synthetic")}>合成语音</button><button aria-pressed={group === "real"} onClick={() => setGroup("real")}>真实录音</button></div><span className="demo-shelf-method">AASIST</span></header>
    <div className="demo-shelf-grid">{examples.filter(sample => sample.label === group).map(sample => <button key={sample.id} className="demo-shelf-card audio-sample-card" data-selected={sample.id === active} disabled={disabled} onClick={() => onAnalyze(sample)} aria-label={`检测公开录音 ${sample.title}`}><span className="audio-sample-symbol"><AudioLines size={25} /></span><span><strong>{sample.title}</strong><small>{sample.duration.toFixed(1)} 秒 · {sample.publisher}</small></span><i>{active === sample.id ? <Check size={16} /> : <Play size={16} />}</i></button>)}</div>
  </section>;
}
