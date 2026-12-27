"use client";

import { useEffect, useState } from "react";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { checkUp, readiness, type Readiness } from "@/lib/deep-review";
import type { Material, Review } from "@/lib/handoff-packet";
import { addRun } from "@/lib/handoff-store";
import { conclude } from "@/lib/review-rules";
import { MaterialCard } from "./MaterialCard";
import type { ReviewDraft, Working } from "./useHandoff";

/** 材料和鉴别结果。带了原文件的可以在这里深度复核，同一时间只复核一份。 */
export function Materials({ working, reviews, returned, requests, onReview, onRequest }: {
  working: Working;
  reviews: Record<string, ReviewDraft>;
  /** 已经发回手机的复核结论，按材料的编号。 */
  returned: Map<string, Review>;
  requests: string[];
  onReview: (material: string, review: ReviewDraft) => void;
  onRequest: (title: string) => void;
}) {
  const confirmAction = useConfirmation();
  const [ready, setReady] = useState<Readiness | null>(null);
  const [running, setRunning] = useState<{ id: string; now: string } | null>(null);
  const { materials } = working.packet;
  const originals = materials.filter(({ attachment }) => attachment).length;
  useEffect(() => { void readiness().then(setReady); }, []);

  async function review({ id, title, media, sha256 }: Material, file: File) {
    if (!ready || !media || !sha256 || !await confirmAction({
      title: `用工作台复核「${title}」？`,
      description: "原文件会解密后存进这台工作台，交给本机的模型分析，不会发到别的地方。结束移交时，原文件和检测记录会跟着删掉；转成案件的，留在案件里。先问过求助人再点。",
      confirmLabel: "存进来，开始复核",
    })) return;
    const report = (now: string) => setRunning({ id, now });
    report("正在准备");
    const checkup = await checkUp(media, file, ready, { onProgress: report, onSaved: (run) => void addRun(working.handoff.session, run) });
    const verdict = conclude(checkup.findings.flatMap(({ reading }) => reading ?? []));
    onReview(id, { ...checkup, sha256, suggested: verdict, verdict, note: "", chosen: [] });
    setRunning(null);
  }

  return <section id="hf-materials" tabIndex={-1} className="hf-card card">
    <header><h2>材料和鉴别结果</h2><p>{materials.length ? `${materials.length} 份，${originals ? `${originals} 份带了原文件` : "都没带原文件"}` : "一份也没有"}</p></header>
    {materials.map((material) => <MaterialCard key={material.id} material={material} working={working} ready={ready}
      review={reviews[material.id]} returned={returned.get(material.id)}
      running={running?.id === material.id ? running.now : null} busy={!!running}
      onRun={(file) => void review(material, file)} onReview={(next) => onReview(material.id, next)}
      asked={requests.includes(originalOf(material))} onAsk={() => onRequest(originalOf(material))} />)}
  </section>;
}

const originalOf = ({ title }: Material) => `「${title}」的原文件`;
