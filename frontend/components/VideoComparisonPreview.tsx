"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Pause, Play } from "lucide-react";
import { Seg } from "@/components/ui/Slide";

export type ComparisonSeek = { source: number; target: number; pair: number };
export function VideoComparisonPreview({ source, targets, selected, onSelected, seek, disabled, badge }: {
  source: File | null; targets: File[]; selected: number; onSelected: (index: number) => void; seek: ComparisonSeek | null; disabled: boolean; badge?: ReactNode;
}) {
  const [urls, setUrls] = useState<string[]>([]);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  const sourceRef = useRef<HTMLVideoElement>(null), targetRef = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const value = [source, ...targets].map(file => file ? URL.createObjectURL(file) : "");
    setUrls(value); setPlaying(false); setError("");
    return () => value.forEach(url => { if (url) URL.revokeObjectURL(url); });
  }, [source, targets]);
  function pause() { sourceRef.current?.pause(); targetRef.current?.pause(); setPlaying(false); }
  function locate() {
    if (!seek) return;
    pause();
    if (sourceRef.current && sourceRef.current.readyState >= 1) sourceRef.current.currentTime = Math.min(seek.source, sourceRef.current.duration);
    if (targetRef.current && targetRef.current.readyState >= 1) targetRef.current.currentTime = Math.min(seek.target, targetRef.current.duration);
  }
  useEffect(() => { locate(); }, [seek, selected]);
  async function play() {
    if (playing) { pause(); return; }
    setError("");
    try { await Promise.all([sourceRef.current?.play(), targetRef.current?.play()]); setPlaying(true); }
    catch { pause(); setError("此文件的浏览器预览暂不可用"); }
  }
  if (!source || !targets.length || !urls[0]) return null;
  const failed = () => setError("此文件的浏览器预览暂不可用");
  return <div className="rights-preview" aria-label="原片与对照片段预览">
    <div className="rights-preview-bar">
      <Seg small label="选择预览视频" value={String(selected)} onChange={(value) => { pause(); onSelected(Number(value)); }} options={targets.map((file, index) => ({ value: String(index), label: file.name, disabled }))} />
      <button type="button" className="button-secondary" onClick={() => void play()}>{playing ? <Pause /> : <Play />}{playing ? "暂停播放" : "并排播放"}</button>
    </div>
    <div className="rights-pair-view">
      <figure><video ref={sourceRef} src={urls[0]} controls muted playsInline preload="metadata" onLoadedMetadata={locate} onEnded={pause} onError={failed} /><figcaption><b>原片</b>{source.name}</figcaption></figure>
      <figure><video key={selected} ref={targetRef} src={urls[selected + 1]} controls muted playsInline preload="metadata" onLoadedMetadata={locate} onEnded={pause} onError={failed} /><figcaption><b>对照</b>{targets[selected]?.name}</figcaption></figure>
      {badge}
    </div>
    {error && <p role="alert" className="ban bad">{error}</p>}
  </div>;
}
