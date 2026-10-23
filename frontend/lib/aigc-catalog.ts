import baseline from "@/lib/aigc-benchmarks.json";
import frontier from "@/lib/aigc-frontier.json";
import media from "@/lib/aigc-media-index.json";
import showcase from "@/lib/aigc-showcase.json";
import screening from "@/lib/aigc-showcase-screening.json";
import type { Source } from "@/lib/aigc-analysis";

// Editorial scene tags describe visible subject matter, not a model's forgery finding.
const SCENES: Record<string, string> = {
  "gb-gen4-5-01": "剧情与人物", "gb-gen4-5-02": "剧情与人物",
  "gb-hailuo2-3-01": "城市与公共场景", "gb-hailuo2-3-02": "动作与运动",
  "gb-kling2-5-turbo-01": "剧情与人物", "gb-kling2-5-turbo-02": "剧情与人物",
  "gb-kling2-6-01": "剧情与人物", "gb-kling2-6-02": "城市与公共场景",
  "gb-pixverse-v5-01": "城市与公共场景", "gb-pixverse-v5-02": "剧情与人物",
  "gb-seedance1-5-pro-01": "剧情与人物", "gb-seedance1-5-pro-02": "职场与访谈",
  "gb-seedance2-0-01": "剧情与人物", "gb-seedance2-0-02": "动作与运动",
  "gb-sora2-01": "视觉创意", "gb-sora2-02": "商品与生活",
  "gb-veo3-1-01": "职场与访谈", "gb-veo3-1-02": "视觉创意",
  "gb-wan2-5-01": "自然与户外", "gb-wan2-5-02": "商品与生活",
  "gb-wan2-6-01": "动作与运动", "gb-wan2-6-02": "城市与公共场景",
  "gb-cogvideox-01": "职场与访谈", "gb-cogvideox-02": "商品与生活",
  "gb-easyanimate-01": "剧情与人物", "gb-easyanimate-02": "剧情与人物",
  "gb-hunyuanvideo-01": "商品与生活", "gb-hunyuanvideo-02": "商品与生活",
  "gb-ltxvideo-01": "自然与户外", "gb-ltxvideo-02": "商品与生活",
  "gb-real-01": "动作与运动", "gb-real-02": "商品与生活", "gb-real-03": "自然与户外",
  "gb-real-04": "职场与访谈", "gb-real-05": "城市与公共场景", "gb-real-06": "自然与户外",
  "stall-msvd-9671": "自然与户外", "stall-msvd-9930": "动作与运动",
  "gb-real-07": "职场与访谈", "gb-real-08": "自然与户外", "gb-real-09": "动作与运动",
  "gb-real-10": "自然与户外",
};
export type CatalogSource = Source & { scene: string; poster: string; width: number; height: number; duration: number; bytes: number };
const DEMO_TITLES: Record<string, string> = screening.curated_titles;
const BASE_CATALOG: CatalogSource[] = ([...frontier, ...baseline] as Source[]).map((source) => ({
  ...source,
  title: DEMO_TITLES[source.id] || source.title,
  scene: SCENES[source.id] || (source.kind === "image" ? "人脸编辑" : "研究基准"),
  collection: source.collection || "基础研究基准",
  ...media[source.id as keyof typeof media],
}));
export const CATALOG: CatalogSource[] = [...showcase as CatalogSource[], ...BASE_CATALOG];
export const SHOWCASE_COLLECTION = "官方新增案例";
export const DEMO_CURATED_IDS = screening.curated_ids;
export const DEMO_REAL_IDS = screening.real_curated_ids;
export const DEMO_SCREENING = screening;
export const CATALOG_BY_ID = new Map(CATALOG.map((item) => [item.id, item]));
export const GENERATED_FAMILIES = Array.from(new Set(CATALOG.filter((s) => s.label === "fake").map((s) => s.family))).filter(Boolean);
