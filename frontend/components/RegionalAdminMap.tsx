"use client";

import { useEffect, useId, useMemo, useRef, useState, type CSSProperties } from "react";
import type { AICaseMapCase, AICaseMapRelation } from "@/lib/api";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import {
  VIEW, geographyLayout, placeLabels, polygons, progressTone, project, relatedIds, relationLayout, ringPath, textWidth, tipSide,
  type CaseMapDisplayMode, type CaseMapRegionScope, type GeoFeature, type Position,
} from "@/components/case-map/geometry";

export type { CaseMapDisplayMode, CaseMapRegionScope } from "@/components/case-map/geometry";

const MAP_CONFIG: Record<CaseMapRegionScope, { url: string; title: string }> = {
  CN: { url: "/maps/china-provinces.geojson", title: "中国省级行政区划" },
  US: { url: "/maps/us-states.geojson", title: "美国州级行政区划" },
  EUROPE: { url: "/maps/world-countries.geojson", title: "欧洲国家行政边界" },
};

const US_ABBREVIATIONS: Record<string, string> = {
  Alabama: "AL", Alaska: "AK", Arizona: "AZ", Arkansas: "AR", California: "CA",
  Colorado: "CO", Connecticut: "CT", Delaware: "DE", "District of Columbia": "DC",
  Florida: "FL", Georgia: "GA", Hawaii: "HI", Idaho: "ID", Illinois: "IL",
  Indiana: "IN", Iowa: "IA", Kansas: "KS", Kentucky: "KY", Louisiana: "LA",
  Maine: "ME", Maryland: "MD", Massachusetts: "MA", Michigan: "MI", Minnesota: "MN",
  Mississippi: "MS", Missouri: "MO", Montana: "MT", Nebraska: "NE", Nevada: "NV",
  "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
  "North Carolina": "NC", "North Dakota": "ND", Ohio: "OH", Oklahoma: "OK",
  Oregon: "OR", Pennsylvania: "PA", "Puerto Rico": "PR", "Rhode Island": "RI",
  "South Carolina": "SC", "South Dakota": "SD", Tennessee: "TN", Texas: "TX",
  Utah: "UT", Vermont: "VT", Virginia: "VA", Washington: "WA", "West Virginia": "WV",
  Wisconsin: "WI", Wyoming: "WY",
};

/** 既是中文名，也是欧洲地图只画哪些国家的名单。 */
const EUROPE_LABELS: Record<string, string> = {
  Albania: "阿尔巴尼亚", Austria: "奥地利", Belarus: "白俄罗斯", Belgium: "比利时",
  "Bosnia and Herzegovina": "波黑", Bulgaria: "保加利亚", Croatia: "克罗地亚",
  Cyprus: "塞浦路斯", "Czech Republic": "捷克", Denmark: "丹麦", England: "英国",
  Estonia: "爱沙尼亚", Finland: "芬兰", France: "法国", Germany: "德国",
  Greece: "希腊", Hungary: "匈牙利", Iceland: "冰岛", Ireland: "爱尔兰",
  Italy: "意大利", Kosovo: "科索沃", Latvia: "拉脱维亚", Lithuania: "立陶宛",
  Luxembourg: "卢森堡", Macedonia: "北马其顿", Moldova: "摩尔多瓦",
  Montenegro: "黑山", Netherlands: "荷兰", "Northern Cyprus": "北塞浦路斯",
  Norway: "挪威", Poland: "波兰", Portugal: "葡萄牙", Romania: "罗马尼亚",
  Serbia: "塞尔维亚", Slovakia: "斯洛伐克", Slovenia: "斯洛文尼亚",
  Spain: "西班牙", Sweden: "瑞典", Switzerland: "瑞士", Ukraine: "乌克兰",
};

// 南海诸岛小图：同一套省界，缩放后放进右下角的框里
const SEA = (() => {
  const from = project("CN", [106.4, 24.6]), to = project("CN", [123.6, 2.6]);
  const scale = Math.min(104 / (to.x - from.x), 172 / (to.y - from.y));
  return `translate(${(938 - (from.x + to.x) / 2 * scale).toFixed(1)} ${(518 - (from.y + to.y) / 2 * scale).toFixed(1)}) scale(${scale.toFixed(3)})`;
})();

function featureName(feature: GeoFeature) {
  return String(feature.properties.name || "");
}

function featureCode(feature: GeoFeature, scope: CaseMapRegionScope) {
  if (scope === "CN") return String(feature.properties.adcode || "");
  if (scope === "US") return US_ABBREVIATIONS[featureName(feature)] || featureName(feature);
  return featureName(feature);
}

export function displayAdminName(name: string, scope: CaseMapRegionScope) {
  if (scope === "CN") return name.replace(/特别行政区|维吾尔自治区|壮族自治区|回族自治区|自治区|[省市]$/g, "");
  if (scope === "US") return US_ABBREVIATIONS[name] || name;
  return EUROPE_LABELS[name] || name;
}

function labelPoint(feature: GeoFeature, scope: CaseMapRegionScope) {
  const configured = feature.properties.centroid || feature.properties.center;
  if (Array.isArray(configured) && configured.length >= 2) return project(scope, [Number(configured[0]), Number(configured[1])], featureName(feature));
  // 没有给中心点时，取最大一块的外框中点
  const ring = polygons(feature).map((polygon) => polygon[0] || []).sort((a, b) => b.length - a.length)[0] || [];
  if (!ring.length) return { x: 0, y: 0 };
  const lon = ring.map((item) => item[0]), lat = ring.map((item) => item[1]);
  const middle: Position = [(Math.min(...lon) + Math.max(...lon)) / 2, (Math.min(...lat) + Math.max(...lat)) / 2];
  return project(scope, middle, featureName(feature));
}

export function RegionalAdminMap({ scope, mode, cases, relations, selectedId, selectedAdmin, onSelectCase, onSelectAdmin }: {
  scope: CaseMapRegionScope;
  mode: CaseMapDisplayMode;
  cases: AICaseMapCase[];
  relations: AICaseMapRelation[];
  selectedId: string;
  selectedAdmin: string;
  onSelectCase: (id: string) => void;
  onSelectAdmin: (code: string, name: string) => void;
}) {
  const uid = useId();
  const [features, setFeatures] = useState<GeoFeature[]>([]);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [hover, setHover] = useState("");
  const stage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setFeatures([]);
    setError("");
    fetch(MAP_CONFIG[scope].url)
      .then((response) => {
        if (!response.ok) throw new Error("map asset unavailable");
        return response.json() as Promise<{ features: GeoFeature[] }>;
      })
      .then(({ features: all }) => { if (active) setFeatures(scope === "EUROPE" ? all.filter((item) => featureName(item) in EUROPE_LABELS) : all); })
      .catch(() => { if (active) setError("行政区划数据无法读取"); });
    return () => { active = false; };
  }, [reload, scope]);

  // 省界只在换区域时算一次
  const areas = useMemo(() => features.map((feature) => {
    const name = featureName(feature);
    return {
      name, code: featureCode(feature, scope), label: displayAdminName(name, scope), center: labelPoint(feature, scope),
      // 北极圈内的离岛落在画面外，只会在上沿露出一截
      d: polygons(feature).filter((polygon) => scope !== "EUROPE" || polygon[0].some(([, lat]) => lat < 74)).flatMap((polygon) => polygon.map((ring) => ringPath(ring, scope, name))).join(""),
    };
  }), [features, scope]);
  const geography = useMemo(() => geographyLayout(scope, cases), [cases, scope]);
  const labels = useMemo(() => placeLabels(areas.filter((area) => area.label).map((area) => ({
    code: area.code || area.name, label: area.label, center: area.center,
    points: geography.points.filter((_, index) => cases[index].admin_code === area.code || cases[index].admin_name === area.name),
  })), geography.points), [areas, cases, geography]);
  const network = useMemo(() => relationLayout(cases), [cases]);
  const edges = useMemo(() => {
    const at = new Map(cases.map((item, index) => [item.id, index]));
    return relations.flatMap((relation) => {
      const from = at.get(relation.source), to = at.get(relation.target);
      return from === undefined || to === undefined ? [] : [{ relation, from, to }];
    });
  }, [cases, relations]);

  // 小屏地图比屏幕宽，换案例时横向移到能看见它的位置
  const selectedX = (mode === "relations" ? network : geography).points[cases.findIndex((item) => item.id === selectedId)]?.x;
  useEffect(() => {
    const map = stage.current, frame = map?.parentElement;
    if (!map || !frame || selectedX === undefined) return;
    // 尺寸定下来或转屏后都重新对准
    const observer = new ResizeObserver(() => {
      if (frame.scrollWidth > frame.clientWidth) frame.scrollTo({ left: selectedX / VIEW.width * map.offsetWidth - frame.clientWidth / 2 });
    });
    observer.observe(map);
    return () => observer.disconnect();
  }, [areas, selectedX]);

  if (error) return <div className="map-feedback"><ErrorState message={error} onRetry={() => setReload((value) => value + 1)} /></div>;
  if (!areas.length) return <div className="map-feedback"><LoadingState label="正在画地图" /></div>;

  const relational = mode === "relations";
  const points = relational ? network.points : geography.points;
  const focus = hover || selectedId;
  const near = relatedIds(relations, focus);

  return <div ref={stage} className="regional-map-stage" data-region={scope} data-mode={mode} data-dense={!network.named}>
    <svg viewBox={`0 0 ${VIEW.width} ${VIEW.height}`} role="img" aria-label={relational ? `${MAP_CONFIG[scope].title}案例关系` : MAP_CONFIG[scope].title}>
      {!relational ? <>
        <g className="regional-admin-boundaries">
          {areas.map((area, index) => {
            const hasCase = !!area.name && cases.some((item) => item.admin_code === area.code || item.admin_name === area.name);
            const active = !!area.code && selectedAdmin === area.code;
            const toggle = () => onSelectAdmin(active ? "" : area.code, active ? "" : area.name);
            // 南海诸岛界线没有名称，只画不选
            const controls = area.name ? {
              role: "button", tabIndex: 0, "aria-label": `${area.name}${hasCase ? "，有案例" : ""}`, "aria-pressed": active, onClick: toggle,
              onKeyDown: (event: React.KeyboardEvent) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggle(); } },
            } : { "aria-hidden": true as const };
            return <path key={area.code || area.name} className="map-area" id={`${uid}-${index}`} d={area.d} data-case={hasCase} data-on={active} data-line={!area.name}
              style={{ "--i": index } as CSSProperties} {...controls}>{area.name && <title>{area.name}</title>}</path>;
          })}
        </g>
        <g className="regional-admin-labels" aria-hidden="true">
          {labels.map((label) => <text key={label.code} data-case={label.hasCase} data-on={selectedAdmin === label.code} x={label.x} y={label.y}>{label.label}</text>)}
        </g>
        {scope === "CN" && <g className="sea-inset" aria-hidden="true">
          <clipPath id={`${uid}-sea`}><rect x="886" y="436" width="104" height="172" rx="14" /></clipPath>
          <rect x="886" y="436" width="104" height="172" rx="14" />
          <g clipPath={`url(#${uid}-sea)`}><g transform={SEA}>{areas.map((area, index) => <use key={area.code || index} href={`#${uid}-${index}`} />)}</g></g>
          <text x="938" y="600">南海诸岛</text>
        </g>}
        {scope === "US" && <g className="map-insets" aria-hidden="true"><path d="M34 452h196l26 40v112M256 520h120l22 30h84v54" /></g>}
        <g className="case-leaders" aria-hidden="true">{geography.points.map((point, index) => {
          const anchor = geography.anchors[index];
          return Math.hypot(point.x - anchor.x, point.y - anchor.y) > 26 ? <line key={cases[index].id} x1={anchor.x} y1={anchor.y} x2={point.x} y2={point.y} /> : null;
        })}</g>
      </> : <g className="relation-field" aria-hidden="true">
        {edges.map(({ relation, from, to }) => {
          const a = points[from], b = points[to];
          const on = relation.source === focus || relation.target === focus;
          // 往画面中心略弯，直线叠在一起时也分得开
          const mx = (a.x + b.x) / 2 + (500 - (a.x + b.x) / 2) * .16, my = (a.y + b.y) / 2 + (320 - (a.y + b.y) / 2) * .16;
          return <g key={`${relation.source}-${relation.target}-${relation.label}`} data-on={on}>
            <path d={`M${a.x} ${a.y}Q${mx} ${my} ${b.x} ${b.y}`} pathLength={1} />
            {on && network.named && <text x={(a.x + 2 * mx + b.x) / 4} y={(a.y + 2 * my + b.y) / 4 + 4}>{relation.label}</text>}
          </g>;
        })}
        {network.clusters.map((cluster) => <text key={cluster.code} className="relation-topic" x={cluster.x} y={cluster.y}>{cluster.label}<tspan dx="8">{cluster.count}</tspan></text>)}
      </g>}
    </svg>

    <div className="regional-map-hit-layer" data-focus={!!focus && relational}>
      {cases.map((item, index) => {
        const point = points[index];
        const selected = item.id === selectedId;
        return <button key={item.id} type="button" className={`regional-case-hit s-${progressTone(item.status_code)}`} aria-pressed={selected}
          data-near={near.has(item.id)} data-named={relational && (network.named || near.has(item.id))}
          style={{ left: `${point.x / VIEW.width * 100}%`, top: `${point.y / VIEW.height * 100}%`, "--i": Math.min(index, 30) } as CSSProperties}
          aria-label={`${item.short_title}，${item.city}，${item.status}`} onClick={() => onSelectCase(item.id)}
          onPointerEnter={() => setHover(item.id)} onPointerLeave={() => setHover("")} onFocus={() => setHover(item.id)} onBlur={() => setHover("")}>
          <i /><small>{item.short_title}</small>
          <span className="map-tip" data-side={tipSide(point, textWidth(`${item.short_title}${item.city}`, 16) + 90, points)}><b>{item.short_title}</b><em>{item.city} · {item.filed_year}</em></span>
        </button>;
      })}
    </div>
  </div>;
}
