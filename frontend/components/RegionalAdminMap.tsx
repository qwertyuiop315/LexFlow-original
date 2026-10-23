"use client";

import { useEffect, useMemo, useState } from "react";
import { LoaderCircle, MapPin } from "lucide-react";
import type { AICaseMapCase, AICaseMapRelation } from "@/lib/api";

export type CaseMapRegionScope = "CN" | "US" | "EUROPE";
export type CaseMapDisplayMode = "geography" | "relations";

type Position = [number, number];
type Geometry = {
  type: "Polygon" | "MultiPolygon";
  coordinates: Position[][] | Position[][][];
};
type GeoFeature = {
  type: "Feature";
  properties: Record<string, unknown>;
  geometry: Geometry;
};
type GeoCollection = {
  type: "FeatureCollection";
  features: GeoFeature[];
};

const MAP_CONFIG: Record<CaseMapRegionScope, { url: string; title: string }> = {
  CN: { url: "/maps/china-provinces.geojson", title: "中国省级行政区划" },
  US: { url: "/maps/us-states.geojson", title: "美国州级行政区划" },
  EUROPE: { url: "/maps/world-countries.geojson", title: "欧洲国家行政边界" },
};

const EUROPE_COUNTRIES = new Set([
  "Albania", "Austria", "Belarus", "Belgium", "Bosnia and Herzegovina",
  "Bulgaria", "Croatia", "Cyprus", "Czech Republic", "Denmark", "England",
  "Estonia", "Finland", "France", "Germany", "Greece", "Hungary", "Iceland",
  "Ireland", "Italy", "Kosovo", "Latvia", "Lithuania", "Luxembourg",
  "Macedonia", "Moldova", "Montenegro", "Netherlands", "Northern Cyprus",
  "Norway", "Poland", "Portugal", "Romania", "Serbia", "Slovakia", "Slovenia",
  "Spain", "Sweden", "Switzerland", "Ukraine",
]);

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

const CASE_MARKER_OFFSETS: Position[] = [
  [0, 0],
  [34, -22],
  [-36, 21],
  [42, 24],
  [-43, -25],
  [5, 42],
  [8, -45],
  [59, 1],
  [-60, 2],
  [52, -42],
  [-53, 41],
  [61, 38],
];

function featureName(feature: GeoFeature) {
  return String(feature.properties.name || "");
}

function featureCode(feature: GeoFeature, scope: CaseMapRegionScope) {
  if (scope === "CN") return String(feature.properties.adcode || "");
  if (scope === "US") return US_ABBREVIATIONS[featureName(feature)] || featureName(feature);
  return featureName(feature);
}

function displayAdminName(name: string, scope: CaseMapRegionScope) {
  if (scope === "CN") {
    return name
      .replace("特别行政区", "")
      .replace("维吾尔自治区", "")
      .replace("壮族自治区", "")
      .replace("回族自治区", "")
      .replace("自治区", "")
      .replace(/[省市]$/, "");
  }
  if (scope === "US") return US_ABBREVIATIONS[name] || name;
  return EUROPE_LABELS[name] || name;
}

function projectPoint(
  scope: CaseMapRegionScope,
  position: Position,
  feature: string = "",
): { x: number; y: number } {
  let [longitude, latitude] = position;
  if (scope === "CN") {
    return {
      x: 38 + ((longitude - 73) / 62) * 924,
      y: 30 + ((54 - latitude) / 37) * 548,
    };
  }
  if (scope === "US") {
    if (feature === "Alaska") {
      if (longitude > 0) longitude -= 360;
      return {
        x: 45 + ((longitude + 180) / 50) * 225,
        y: 455 + ((72 - latitude) / 22) * 125,
      };
    }
    if (feature === "Hawaii") {
      return {
        x: 300 + ((longitude + 161) / 7) * 145,
        y: 505 + ((23 - latitude) / 5) * 75,
      };
    }
    if (feature === "Puerto Rico") {
      return {
        x: 505 + ((longitude + 68) / 3) * 105,
        y: 530 + ((19 - latitude) / 2) * 45,
      };
    }
    return {
      x: 58 + ((longitude + 125) / 58.5) * 884,
      y: 30 + ((50 - latitude) / 26) * 425,
    };
  }
  return {
    x: 35 + ((longitude + 25) / 67) * 930,
    y: 28 + ((72 - latitude) / 38) * 550,
  };
}

function polygons(feature: GeoFeature): Position[][][] {
  if (feature.geometry.type === "Polygon") {
    return [feature.geometry.coordinates as Position[][]];
  }
  return feature.geometry.coordinates as Position[][][];
}

function geometryPath(feature: GeoFeature, scope: CaseMapRegionScope) {
  const name = featureName(feature);
  return polygons(feature)
    .flatMap((polygon) => polygon.map((ring) => ring.map((position, index) => {
      const point = projectPoint(scope, position, name);
      return `${index ? "L" : "M"}${point.x.toFixed(1)},${point.y.toFixed(1)}`;
    }).join(" ") + " Z"))
    .join(" ");
}

function largestOuterRing(feature: GeoFeature) {
  return polygons(feature)
    .map((polygon) => polygon[0] || [])
    .sort((left, right) => right.length - left.length)[0] || [];
}

function featureCenter(feature: GeoFeature, scope: CaseMapRegionScope) {
  const configured = feature.properties.centroid || feature.properties.center;
  if (Array.isArray(configured) && configured.length >= 2) {
    return projectPoint(scope, [Number(configured[0]), Number(configured[1])], featureName(feature));
  }
  const ring = largestOuterRing(feature);
  if (!ring.length) return { x: 0, y: 0 };
  const longitudes = ring.map((item) => item[0]);
  const latitudes = ring.map((item) => item[1]);
  return projectPoint(scope, [
    (Math.min(...longitudes) + Math.max(...longitudes)) / 2,
    (Math.min(...latitudes) + Math.max(...latitudes)) / 2,
  ], featureName(feature));
}

function filterFeatures(collection: GeoCollection, scope: CaseMapRegionScope) {
  if (scope === "EUROPE") {
    return collection.features.filter((feature) => EUROPE_COUNTRIES.has(featureName(feature)));
  }
  return collection.features;
}

function caseOffset(cases: AICaseMapCase[], item: AICaseMapCase) {
  const peers = cases.filter((candidate) => candidate.admin_code === item.admin_code);
  const index = Math.max(0, peers.findIndex((candidate) => candidate.id === item.id));
  return CASE_MARKER_OFFSETS[index % CASE_MARKER_OFFSETS.length];
}

function casePeerIndex(cases: AICaseMapCase[], item: AICaseMapCase) {
  return Math.max(0, cases.filter((candidate) => candidate.admin_code === item.admin_code)
    .findIndex((candidate) => candidate.id === item.id));
}

function relationPoint(item: AICaseMapCase) {
  return {
    x: 55 + item.relation_x * 8.9,
    y: 40 + item.relation_y * 5.35,
  };
}

export function RegionalAdminMap({
  scope,
  mode,
  cases,
  relations,
  selectedId,
  selectedAdmin,
  topicColors,
  onSelectCase,
  onSelectAdmin,
}: {
  scope: CaseMapRegionScope;
  mode: CaseMapDisplayMode;
  cases: AICaseMapCase[];
  relations: AICaseMapRelation[];
  selectedId: string;
  selectedAdmin: string;
  topicColors: Record<string, string>;
  onSelectCase: (id: string) => void;
  onSelectAdmin: (code: string, name: string) => void;
}) {
  const [features, setFeatures] = useState<GeoFeature[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    fetch(MAP_CONFIG[scope].url)
      .then((response) => {
        if (!response.ok) throw new Error("map asset unavailable");
        return response.json() as Promise<GeoCollection>;
      })
      .then((collection) => {
        if (active) setFeatures(filterFeatures(collection, scope));
      })
      .catch(() => {
        if (active) setError("行政区划数据无法读取");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [scope]);

  const visibleRelations = useMemo(() => {
    const ids = new Set(cases.map((item) => item.id));
    return relations.filter((item) => ids.has(item.source) && ids.has(item.target));
  }, [cases, relations]);

  if (loading) {
    return <div className="regional-map-loading"><LoaderCircle className="spin" size={22} />正在装载{MAP_CONFIG[scope].title}</div>;
  }
  if (error) {
    return <div className="regional-map-loading regional-map-error">{error}</div>;
  }

  return (
    <div className="regional-map-stage" data-region={scope} data-mode={mode}>
      <svg viewBox="0 0 1000 620" role="img" aria-label={mode === "geography" ? MAP_CONFIG[scope].title : `${MAP_CONFIG[scope].title}案例关系`}>
        <defs>
          <pattern id={`regional-grid-${scope}`} width="32" height="32" patternUnits="userSpaceOnUse">
            <path d="M32 0H0V32" fill="none" stroke="currentColor" strokeWidth=".6" />
          </pattern>
          <filter id={`regional-glow-${scope}`} x="-100%" y="-100%" width="300%" height="300%">
            <feDropShadow dx="0" dy="0" stdDeviation="5" floodColor="#62d8ff" floodOpacity=".55" />
          </filter>
        </defs>
        <rect className="regional-map-grid" width="1000" height="620" fill={`url(#regional-grid-${scope})`} />

        {mode === "geography" ? (
          <g className="regional-admin-boundaries">
            {features.map((feature) => {
              const name = featureName(feature);
              const code = featureCode(feature, scope);
              const center = featureCenter(feature, scope);
              const hasCase = cases.some((item) => item.admin_code === code || item.admin_name === name);
              const active = selectedAdmin === code;
              return (
                <g key={`${scope}-${code || name}`}>
                  <path
                    d={geometryPath(feature, scope)}
                    className={`${hasCase ? "regional-admin-with-case" : ""} ${active ? "regional-admin-selected" : ""}`}
                    role="button"
                    tabIndex={0}
                    aria-label={`${name}${hasCase ? "，有案例" : ""}`}
                    onClick={() => onSelectAdmin(active ? "" : code, active ? "" : name)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        onSelectAdmin(active ? "" : code, active ? "" : name);
                      }
                    }}
                  >
                    <title>{name}</title>
                  </path>
                  <text className={`regional-admin-label ${hasCase ? "regional-admin-label-active" : ""}`} x={center.x} y={center.y}>
                    {displayAdminName(name, scope)}
                  </text>
                </g>
              );
            })}
          </g>
        ) : (
          <g className="regional-relation-field" aria-hidden="true">
            <text x="120" y="92">生成内容权益</text>
            <text x="675" y="92">训练数据</text>
            <text x="690" y="535">平台责任</text>
            <text x="110" y="535">监管规则</text>
            {visibleRelations.map((relation) => {
              const source = cases.find((item) => item.id === relation.source);
              const target = cases.find((item) => item.id === relation.target);
              if (!source || !target) return null;
              const from = relationPoint(source);
              const to = relationPoint(target);
              return (
                <g key={`${relation.source}-${relation.target}`} className={`regional-relation-edge regional-relation-${relation.type}`}>
                  <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} />
                  <text x={(from.x + to.x) / 2} y={(from.y + to.y) / 2 - 7}>{relation.label}</text>
                </g>
              );
            })}
          </g>
        )}

        {cases.map((item, index) => {
          const anchor = mode === "geography"
            ? projectPoint(scope, item.coordinates, item.admin_name)
            : relationPoint(item);
          const [offsetX, offsetY] = mode === "geography" ? caseOffset(cases, item) : [0, 0];
          const point = { x: anchor.x + offsetX, y: anchor.y + offsetY };
          const selected = item.id === selectedId;
          const showLabel = selected || (mode === "geography" && casePeerIndex(cases, item) === 0);
          const color = topicColors[item.topic] || "#62d8ff";
          return (
            <g
              key={item.id}
              className={`regional-case-marker ${selected ? "regional-case-marker-selected" : ""}`}
              style={{ "--marker-index": index, "--marker-color": color } as React.CSSProperties}
              aria-hidden="true"
            >
              {(offsetX !== 0 || offsetY !== 0) && <line className="regional-case-leader" x1={anchor.x} y1={anchor.y} x2={point.x} y2={point.y} />}
              <circle className="regional-case-anchor" cx={anchor.x} cy={anchor.y} r="3" />
              <circle className="regional-case-halo" cx={point.x} cy={point.y} r={selected ? 20 : 15} />
              <circle
                className="regional-case-core"
                cx={point.x}
                cy={point.y}
                r={selected ? 9 : 7}
                fill={color}
                filter={selected ? `url(#regional-glow-${scope})` : undefined}
              />
              {showLabel && <text className="regional-case-title" x={point.x + 13} y={point.y - 4}>{item.short_title}</text>}
              {selected && <text className="regional-case-meta" x={point.x + 13} y={point.y + 10}>{item.city} · {item.filed_year}</text>}
            </g>
          );
        })}
      </svg>

      <div className="regional-map-hit-layer">
        {cases.map((item) => {
          const anchor = mode === "geography"
            ? projectPoint(scope, item.coordinates, item.admin_name)
            : relationPoint(item);
          const [offsetX, offsetY] = mode === "geography" ? caseOffset(cases, item) : [0, 0];
          const point = { x: anchor.x + offsetX, y: anchor.y + offsetY };
          return (
            <button
              type="button"
              key={item.id}
              className="regional-case-hit"
              style={{ left: `${point.x / 10}%`, top: `${point.y / 6.2}%` }}
              aria-label={`${item.short_title}，${item.city}，${item.status}`}
              aria-pressed={item.id === selectedId}
              onClick={() => onSelectCase(item.id)}
            >
              <MapPin size={13} />
            </button>
          );
        })}
      </div>

      {scope === "US" && mode === "geography" && (
        <div className="regional-map-insets" aria-hidden="true">
          <span>ALASKA</span><span>HAWAII</span><span>PUERTO RICO</span>
        </div>
      )}
      <div className="regional-map-scale" aria-hidden="true"><i /><span>{MAP_CONFIG[scope].title} · 行政区边界</span></div>
    </div>
  );
}
