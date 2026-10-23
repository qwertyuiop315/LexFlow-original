"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, ChevronDown, Cpu, FileCheck2, FileText, Globe2, ScanFace, ScanSearch } from "lucide-react";
import { api, type AICaseMapCatalog, type CaseItem } from "@/lib/api";
import { OPEN_SOURCE_FORENSIC_SAMPLES } from "@/lib/open-source-forensic-samples";
import { TYPICAL_VIDEO_SAMPLES } from "@/lib/video-samples";
import { CaseProgressTracker, type ProgressStep } from "@/components/CaseProgressTracker";
import { CaseProgressDashboard, type PendingCaseRow } from "@/components/CaseProgressDashboard";

export function WorkspaceOverview({ cases, loading, steps, pending }: {
  cases: CaseItem[];
  loading: boolean;
  steps: ProgressStep[];
  pending: PendingCaseRow[];
}) {
  const [catalog, setCatalog] = useState<AICaseMapCatalog | null>(null);
  useEffect(() => {
    let active = true;
    api<AICaseMapCatalog>("/flagship/ai-case-map").then((data) => { if (active) setCatalog(data); }).catch(() => {});
    return () => { active = false; };
  }, []);
  const regions = [
    { title: "中国", keys: ["CN"], href: "/ai-case-map/china", color: "#427b65" },
    { title: "美国", keys: ["US"], href: "/ai-case-map/united-states", color: "#608da8" },
    { title: "欧洲", keys: ["UK", "DE", "EU"], href: "/ai-case-map/europe", color: "#b89451" },
  ].map((r) => ({ ...r, count: catalog?.cases.filter((item) => r.keys.includes(item.region)).length ?? 0 }));
  const max = Math.max(1, ...regions.map((r) => r.count));
  const count = new Set([...TYPICAL_VIDEO_SAMPLES, ...OPEN_SOURCE_FORENSIC_SAMPLES].map((item) => item.path)).size;
  const ai = cases.filter((item) => /AI|生成|模型|仿声|换脸/i.test(`${item.case_type} ${item.title}`)).length;
  return <>
    <CaseProgressTracker steps={steps} />
    <CaseProgressDashboard cases={cases} pending={pending} loading={loading} />
    <section className="workspace-overview" aria-label="证据与研究概览">
    <div className="workspace-tool-index">
      <Link href="/aigc" className="workspace-tool-row workspace-tool-vision">
        <ScanFace size={23} strokeWidth={1.5} />
        <span><small>01 / SYNTHETIC MEDIA ANALYSIS</small><strong>AI 成分分析</strong><span><Cpu size={11} />上传视频与图片 · 公开基准 · 本地模型</span></span>
        <ArrowUpRight size={18} />
      </Link>
      <Link href="/copyright/video-verification" className="workspace-tool-row">
        <ScanSearch size={23} strokeWidth={1.5} />
        <span><small>02 / CONTENT FORENSICS</small><strong>AI 内容核验</strong><span>{count} 个开源基准媒体文件 · 4 类核验</span></span>
        <ArrowUpRight size={18} />
      </Link>
      <Link href="/ai-case-map" className="workspace-tool-row">
        <Globe2 size={23} strokeWidth={1.5} />
        <span><small>03 / LEGAL INTELLIGENCE</small><strong>全球 AI 案例地图</strong><span>{catalog?.summary.case_count ?? "—"} 个司法与监管坐标</span></span>
        <ArrowUpRight size={18} />
      </Link>
      <Link href="/legal-docs" className="workspace-tool-row">
        <FileText size={23} strokeWidth={1.5} />
        <span><small>04 / LEGAL DOCUMENTS</small><strong>法律文书工作台</strong><span>法律意见书 · 证据保全 · 侵权分析 · 一键生成</span></span>
        <ArrowUpRight size={18} />
      </Link>
    </div>
    <details className="workspace-research-details">
      <summary aria-label="展开研究概览">
        <span className="workspace-research-summary-copy">
          <span className="workspace-research-summary-kicker">RESEARCH COVERAGE</span>
          <strong>研究概览</strong>

        </span>
        <ChevronDown size={16} className="workspace-research-chevron" />
      </summary>
      <div className="workspace-research-pulse">
        <header><span>RESEARCH COVERAGE</span><FileCheck2 size={16} /></header>
        <h2>司法区域覆盖</h2>
        <div className="workspace-region-bars" aria-label="各区域案例坐标数量">
          {regions.map((r) => <Link key={r.title} href={r.href} aria-label={`${r.title} ${r.count} 个案例坐标`}>
            <span>{r.title}</span><span><i style={{ width: `${r.count / max * 100}%`, background: r.color }} /></span><strong>{catalog ? r.count : "—"}</strong>
          </Link>)}
        </div>
        <div className="workspace-topic-stat"><span><strong>{loading ? "—" : ai}</strong>AI 相关案件</span><span><strong>{loading ? "—" : cases.length}</strong>案件工作区</span><span><strong>{catalog?.summary.source_count ?? "—"}</strong>研究来源</span></div>
      </div>
    </details>
  </section>
  </>;
}
