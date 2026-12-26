import type { AICaseMapCase, AICaseMapRelation } from "@/lib/api";
import type { Tone } from "@/lib/tone";

/** 案例地图的投影和排点。画布固定 1000×620，省界、圆点、连线共用同一套坐标。 */
export type CaseMapRegionScope = "CN" | "US" | "EUROPE";
export type CaseMapDisplayMode = "geography" | "relations";
export type Position = [number, number];
export type Point = { x: number; y: number };
export type GeoFeature = {
  type: "Feature";
  properties: Record<string, unknown>;
  geometry: { type: "Polygon"; coordinates: Position[][] } | { type: "MultiPolygon"; coordinates: Position[][][] };
};

export const VIEW = { width: 1000, height: 620 };

const rad = Math.PI / 180;
type Box = [left: number, top: number, right: number, bottom: number];

/** 等积圆锥投影，再按给定的几个最外点缩放到盒子里。 */
function conic(lon0: number, p1: number, p2: number, edge: Position[], [left, top, right, bottom]: Box) {
  const n = (Math.sin(p1 * rad) + Math.sin(p2 * rad)) / 2;
  const c = Math.cos(p1 * rad) ** 2 + 2 * n * Math.sin(p1 * rad);
  const raw = ([lon, lat]: Position): Position => {
    const rho = Math.sqrt(Math.max(0, c - 2 * n * Math.sin(lat * rad))) / n;
    const theta = n * (lon - lon0) * rad;
    return [rho * Math.sin(theta), rho * Math.cos(theta)];
  };
  const points = edge.map(raw);
  const xs = points.map(([x]) => x), ys = points.map(([, y]) => y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const scale = Math.min((right - left) / (x1 - x0), (bottom - top) / (y1 - y0));
  const dx = (left + right - (x0 + x1) * scale) / 2, dy = (top + bottom - (y0 + y1) * scale) / 2;
  return (position: Position): Point => { const [x, y] = raw(position); return { x: x * scale + dx, y: y * scale + dy }; };
}

const china = conic(105, 25, 47, [[73.5, 39.3], [135.1, 48.3], [123.3, 53.6], [109.5, 18.1]], [90, 26, 910, 604]);
const mainland = conic(-96, 29.5, 45.5, [[-124.7, 48.4], [-124.4, 40.4], [-95.2, 49.4], [-67, 44.8], [-81, 25.1], [-97.4, 25.9]], [44, 92, 956, 596]);
const alaska = conic(-154, 55, 65, [[-179, 51.5], [-130, 55], [-156, 71.4], [-141, 69.6], [-166, 53.8]], [36, 468, 232, 604]);
const hawaii = conic(-157, 8, 18, [[-160.3, 22.2], [-154.8, 19.5], [-155.7, 18.9]], [250, 528, 360, 600]);
const puertoRico = conic(-66, 17, 19, [[-67.3, 18.5], [-65.2, 18], [-66, 18.6]], [392, 566, 470, 596]);
const europe = conic(13, 43, 62, [[-24.5, 65.5], [-10.4, 51.8], [-9.5, 37], [25.8, 71.2], [40.2, 48.5], [34, 34.6], [24.5, 34.7]], [60, 70, 940, 604]);

export function project(scope: CaseMapRegionScope, position: Position, feature = ""): Point {
  if (scope === "CN") return china(position);
  if (scope === "EUROPE") return europe(position);
  if (feature === "Alaska") return alaska(position[0] > 0 ? [position[0] - 360, position[1]] : position);
  if (feature === "Hawaii") return hawaii(position);
  if (feature === "Puerto Rico") return puertoRico(position);
  return mainland(position);
}

export function polygons(feature: GeoFeature): Position[][][] {
  return feature.geometry.type === "Polygon" ? [feature.geometry.coordinates] : feature.geometry.coordinates;
}

export function ringPath(ring: Position[], scope: CaseMapRegionScope, feature = "", close = true) {
  return ring.map((position, index) => {
    const point = project(scope, position, feature);
    return `${index ? "L" : "M"}${point.x.toFixed(1)} ${point.y.toFixed(1)}`;
  }).join("") + (close ? "Z" : "");
}

/** 把叠在一起的点推开到至少 gap 远，同时尽量留在原位。结果只由输入决定，不带随机。 */
export function settle(anchors: Point[], gap: number, [left, top, right, bottom]: Box): Point[] {
  const seen = new Map<string, number>();
  const points = anchors.map(({ x, y }) => {
    const key = `${Math.round(x / 6)},${Math.round(y / 6)}`;
    const order = seen.get(key) || 0;
    seen.set(key, order + 1);
    const radius = gap * .55 * Math.sqrt(order), angle = order * 2.39996;
    return { x: x + radius * Math.cos(angle), y: y + radius * Math.sin(angle) };
  });
  for (let round = 0; round < 180; round += 1) {
    for (let i = 0; i < points.length; i += 1) {
      for (let j = i + 1; j < points.length; j += 1) {
        const dx = points[j].x - points[i].x, dy = points[j].y - points[i].y;
        const distance = Math.hypot(dx, dy) || .01;
        if (distance >= gap) continue;
        const push = (gap - distance) / 2 / distance;
        points[i].x -= dx * push; points[i].y -= dy * push;
        points[j].x += dx * push; points[j].y += dy * push;
      }
    }
    points.forEach((point, index) => {
      if (round < 150) { point.x += (anchors[index].x - point.x) * .03; point.y += (anchors[index].y - point.y) * .03; }
      point.x = Math.min(right, Math.max(left, point.x));
      point.y = Math.min(bottom, Math.max(top, point.y));
    });
  }
  return points;
}

export function geographyLayout(scope: CaseMapRegionScope, cases: AICaseMapCase[]) {
  const anchors = cases.map((item) => project(scope, item.coordinates, item.admin_name));
  return { anchors, points: settle(anchors, 23, [14, 14, VIEW.width - 14, VIEW.height - 14]) };
}

/** 粗略估字宽：汉字按一个字号，其余按半个多一点。 */
export function textWidth(text: string, size: number) {
  return Array.from(text).reduce((sum, char) => sum + (char.charCodeAt(0) > 255 ? size : size * .56), 0);
}

/** 标签放圆点的哪一边：先保证不出画布，再选挡住别的圆点最少的一边。 */
export function tipSide(point: Point, width: number, dots: Point[]): "r" | "l" | "t" | "b" {
  const { x, y } = point;
  const sides: Array<["r" | "l" | "t" | "b", Box]> = [
    ["r", [x + 24, y - 20, x + 24 + width, y + 20]], ["l", [x - 24 - width, y - 20, x - 24, y + 20]],
    ["t", [x - width / 2, y - 62, x + width / 2, y - 22]], ["b", [x - width / 2, y + 22, x + width / 2, y + 62]],
  ];
  const cost = ([left, top, right, bottom]: Box) => (left < 0 || right > VIEW.width || top < 0 || bottom > VIEW.height ? 100 : 0)
    + dots.filter((dot) => dot.x > left - 10 && dot.x < right + 10 && dot.y > top - 10 && dot.y < bottom + 10).length;
  return sides.reduce((best, item) => cost(item[1]) < cost(best[1]) ? item : best)[0];
}

type AreaLabel = { code: string; label: string; center: Point; points: Point[] };

/** 有案例的地名贴着自己的圆点放；没案例的地名被圆点或别的地名压住时就不写。 */
export function placeLabels(areas: AreaLabel[], dots: Point[]) {
  const boxes: Box[] = dots.map(({ x, y }) => [x - 12, y - 12, x + 12, y + 12]);
  const free = (box: Box) => !boxes.some(([left, top, right, bottom]) => box[0] < right && box[2] > left && box[1] < bottom && box[3] > top);
  const placed: Array<{ code: string; label: string; hasCase: boolean; x: number; y: number }> = [];
  [...areas].sort((a, b) => b.points.length - a.points.length).forEach(({ code, label, center, points }) => {
    const hasCase = points.length > 0, width = textWidth(label, hasCase ? 12 : 10.5) + 4;
    const xs = points.map((point) => point.x), ys = points.map((point) => point.y);
    const middle = { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: (Math.min(...ys) + Math.max(...ys)) / 2 };
    const top = Math.min(...ys) - 20, bottom = Math.max(...ys) + 20, left = Math.min(...xs) - 15 - width / 2, right = Math.max(...xs) + 15 + width / 2;
    const spots = !hasCase ? [center] : [
      center, { x: middle.x, y: top }, { x: right, y: middle.y }, { x: left, y: middle.y }, { x: middle.x, y: bottom },
      ...points.flatMap((point) => [{ x: point.x + 15 + width / 2, y: point.y }, { x: point.x - 15 - width / 2, y: point.y }]),
    ];
    const box = (spot: Point): Box => [spot.x - width / 2, spot.y - 7, spot.x + width / 2, spot.y + 7];
    const spot = spots.find((item) => free(box(item))) || (hasCase ? spots[1] : null);
    if (!spot) return;
    boxes.push(box(spot));
    placed.push({ code, label, hasCase, x: spot.x, y: spot.y });
  });
  return placed;
}

export type TopicCluster = { code: string; label: string; count: number; x: number; y: number };

/** 争点关系：同一争点的案例聚成一团，团与团沿椭圆排开。 */
export function relationLayout(cases: AICaseMapCase[]) {
  const groups = new Map<string, AICaseMapCase[]>();
  cases.forEach((item) => groups.set(item.topic, [...(groups.get(item.topic) || []), item]));
  const topics = Array.from(groups.values()).sort((a, b) => b.length - a.length);
  // 大团和小团交错，避免都挤在一边
  const order = topics.filter((_, index) => index % 2 === 0).concat(topics.filter((_, index) => index % 2).reverse());
  const weights = order.map((group) => 1 + Math.sqrt(group.length));
  const total = weights.reduce((sum, value) => sum + value, 0) || 1;
  const named = cases.length <= 18;
  const gap = named ? 92 : 64;
  const centers = new Map<string, Point>();
  let angle = -Math.PI * .9;
  order.forEach((group, index) => {
    const middle = angle + weights[index] / total * Math.PI;
    angle += weights[index] / total * Math.PI * 2;
    centers.set(group[0].topic, order.length === 1 ? { x: 500, y: 330 } : { x: 500 + 330 * Math.cos(middle), y: 345 + 165 * Math.sin(middle) });
  });
  const anchors = cases.map((item) => {
    const center = centers.get(item.topic)!;
    return { x: center.x + (item.relation_x - 50) * .9, y: center.y + (item.relation_y - 45) * .7 };
  });
  const points = settle(anchors, gap, [70, 142, VIEW.width - 70, VIEW.height - (named ? 52 : 26)]);
  const clusters: TopicCluster[] = order.map((group) => {
    const mine = cases.flatMap((item, index) => item.topic === group[0].topic ? [points[index]] : []);
    return {
      code: group[0].topic, label: group[0].topic_label, count: group.length,
      x: mine.reduce((sum, point) => sum + point.x, 0) / mine.length, y: Math.min(...mine.map((point) => point.y)) - 26,
    };
  });
  return { points, clusters, named };
}

export function relatedIds(relations: AICaseMapRelation[], id: string) {
  return new Set(relations.flatMap((item) => item.source === id ? [item.target] : item.target === id ? [item.source] : []));
}

/** 案例只有三种进展：已有裁判、程序推进、规则实施。 */
export const CASE_PROGRESS: Array<{ code: AICaseMapCase["status_code"]; label: string; tone: Tone }> = [
  { code: "decided", label: "已有裁判", tone: "ok" },
  { code: "ongoing", label: "程序推进", tone: "near" },
  { code: "regulatory", label: "规则实施", tone: "miss" },
];
export function progressTone(code: string): Tone {
  return CASE_PROGRESS.find((item) => item.code === code)?.tone || "none";
}
