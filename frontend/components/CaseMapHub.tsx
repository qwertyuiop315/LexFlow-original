"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Globe2,
  MapPinned,
  Radio,
  RefreshCw,
} from "lucide-react";
import { api, type AICaseMapCatalog, type AICaseMapLiveUpdates } from "@/lib/api";

const REGION_CARDS = [
  {
    key: "CN",
    route: "/ai-case-map/china",
    index: "01",
    title: "中国",
    english: "CHINA",
    description: "版权、人格权与平台责任。",
    regions: ["CN"],
    admin: "35 个省级行政区",
  },
  {
    key: "US",
    route: "/ai-case-map/united-states",
    index: "02",
    title: "美国",
    english: "UNITED STATES",
    description: "训练数据、新闻、图像与音乐。",
    regions: ["US"],
    admin: "50 州、特区与属地",
  },
  {
    key: "EUROPE",
    route: "/ai-case-map/europe",
    index: "03",
    title: "欧洲",
    english: "EUROPE",
    description: "裁判、监管与跨境训练。",
    regions: ["UK", "DE", "EU"],
    admin: "国家与欧盟双层视图",
  },
] as const;

export function CaseMapHub() {
  const [catalog, setCatalog] = useState<AICaseMapCatalog | null>(null);
  const [live, setLive] = useState<AICaseMapLiveUpdates | null>(null);
  const [error, setError] = useState("");

  async function load() {
    setError("");
    try {
      const [catalogPayload, livePayload] = await Promise.all([
        api<AICaseMapCatalog>("/flagship/ai-case-map"),
        api<AICaseMapLiveUpdates>("/flagship/ai-case-map/updates"),
      ]);
      setCatalog(catalogPayload);
      setLive(livePayload);
    } catch {
      setError("区域案例地图资料暂时无法读取。");
    }
  }

  useEffect(() => { void load(); }, []);

  const recentUpdates = useMemo(
    () => [...(live?.items.length ? live.items : catalog?.updates ?? [])].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5),
    [catalog, live],
  );

  return (
    <div className="case-map-hub">
      <header className="case-map-hub-hero">
        <div className="case-map-hub-hero-copy">
          <h1>AI 法律案例地图</h1>

        </div>
        <div className="case-map-hub-orbit" aria-hidden="true">
          <div className="hub-orbit-core">
            <Globe2 size={46} />
            <span><strong>{catalog?.summary.case_count ?? "—"}</strong> 案例</span>
          </div>
          <i /><i /><i />
        </div>
      </header>

      <section className="case-map-hub-status" aria-label="案例地图资料状态">
        <div className="hub-status-live" role="status"><Radio size={14} /><span><strong>{error ? "资料同步失败" : catalog ? "案例资料已载入" : "正在读取案例资料"}</strong></span></div>
        <div><CheckCircle2 size={14} /><span><strong>{catalog?.summary.case_count ?? 0} 个案例</strong><small>{catalog?.summary.source_count ?? 0} 项来源</small></span></div>
        <button type="button" onClick={() => void load()} aria-label="同步案例地图资料"><RefreshCw size={14} />同步资料</button>
      </section>

      {error && <div className="flagship-error"><span>{error}</span><button onClick={() => void load()}><RefreshCw size={14} />重试</button></div>}

      <div className="case-map-region-heading">
        <div>
          <h2>选择司法区域</h2>
        </div>

      </div>

      <section className="case-map-region-grid" aria-label="选择案例地图区域">
        {REGION_CARDS.map((card) => {
          const cases = catalog?.cases.filter((item) => card.regions.includes(item.region as never)) ?? [];
          const updates = (live?.items ?? []).filter((item) => cases.some((caseItem) => caseItem.id === item.case_id));
          return (
            <Link key={card.key} href={card.route} className={`case-map-region-card region-card-${card.key.toLowerCase()}`}>
              <div className="region-card-heading">
                <span>{card.index}</span>
              </div>
              <div className="region-card-map" aria-hidden="true">
                <i /><i /><i /><i />
                <MapPinned size={31} />
              </div>
              <div className="region-card-copy">
                <h2>{card.title}</h2>

              </div>
              <div className="region-card-metrics">
                <span><strong>{cases.length}</strong>案例</span>
                <span><strong>{new Set(cases.map((item) => item.admin_code)).size}</strong>行政区</span>
                <span><strong>{updates.length}</strong>更新</span>
              </div>
              <footer><span>{card.admin}</span><strong>进入区域地图<ArrowRight size={15} /></strong></footer>
            </Link>
          );
        })}
      </section>

      <section className="case-map-hub-updates">
        <div className="hub-update-heading">
          <h2>资料更新</h2>

        </div>
        <div className="hub-update-list">
          {recentUpdates.map((update, index) => {
            const linkedCase = catalog?.cases.find((item) => item.id === update.case_id);
            const regionCard = REGION_CARDS.find((item) => item.regions.includes(linkedCase?.region as never));
            return (
              <Link key={update.id} href={regionCard?.route ?? "/ai-case-map"}>
                <span>{String(index + 1).padStart(2, "0")}</span>
                <time>{update.date}</time>
                <div><strong>{update.title}</strong><small>{linkedCase?.short_title} · {linkedCase?.city}</small></div>
                <ArrowRight size={14} />
              </Link>
            );
          })}
          {!recentUpdates.length && (
            <div className="hub-update-empty">
              <RefreshCw size={15} />
              <span>暂无更新</span>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
