"use client";

import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";

export type ComparisonSeek = { source: number; target: number; pair: number };
export function VideoComparisonPreview({ source, targets, selected, onSelected, seek, disabled }: {
  source: File | null; targets: File[]; selected: number; onSelected: (index: number) => void; seek: ComparisonSeek | null; disabled: boolean;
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
  return <div className="rights-media-preview" aria-label="原片与对照片段预览">
    <div className="rights-media-toolbar"><div className="rights-media-tabs" role="group" aria-label="选择预览视频">{targets.map((file, index) => <button key={index} disabled={disabled} aria-pressed={selected === index} onClick={() => { pause(); onSelected(index); }}>{file.name}</button>)}</div><button className="button-secondary" onClick={() => void play()}>{playing ? <Pause size={15} /> : <Play size={15} />}{playing ? "暂停播放" : "并排播放"}</button></div>
    <div className="rights-video-pair"><figure><div><span>原片</span><video ref={sourceRef} src={urls[0]} controls muted playsInline preload="metadata" onLoadedMetadata={locate} onEnded={pause} onError={() => setError("此文件的浏览器预览暂不可用")} /></div><figcaption>{source.name}</figcaption></figure><figure><div><span>对照片段</span><video key={selected} ref={targetRef} src={urls[selected + 1]} controls muted playsInline preload="metadata" onLoadedMetadata={locate} onEnded={pause} onError={() => setError("此文件的浏览器预览暂不可用")} /></div><figcaption>{targets[selected]?.name}</figcaption></figure></div>
    {error && <p role="alert" className="ai-law-error">{error}</p>}
  </div>;
}
