"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import type { CaseOverview } from "@/lib/api";
import { recentFirst } from "@/lib/case-overviews";
import { caseTone, hasDocuments, stageIndex } from "@/lib/case-stages";

/** 办理靶图：越靠近靶心离办结越近。扇区是案由，圈是阶段，颜色是状态。 */
const C = 380, OUT = 312, CORE = 122, NEAR = 160;
const RING = [300, 278, 256, 234, 212, 188]; // 案件信息 … 类案参考
const LIMIT = 90, SECTORS = 9;

type Dot = { row: CaseOverview; x: number; y: number; tone: string; rank: number };

const at = (radius: number, angle: number): [number, number] => [C + radius * Math.sin(angle), C - radius * Math.cos(angle)];
const point = (radius: number, angle: number) => at(radius, angle).map((value) => value.toFixed(1)).join(" ");

function arc(radius: number, from: number, to: number, reverse = false) {
  const big = to - from > Math.PI ? 1 : 0;
  return reverse ? `M${point(radius, to)}A${radius} ${radius} 0 ${big} 0 ${point(radius, from)}` : `M${point(radius, from)}A${radius} ${radius} 0 ${big} 1 ${point(radius, to)}`;
}

function layout(all: CaseOverview[]) {
  const rows = [...all].sort(recentFirst).slice(0, LIMIT);
  const groups = new Map<string, CaseOverview[]>();
  for (const row of rows) {
    const name = row.case.case_type?.trim() || "未分类";
    groups.set(name, [...(groups.get(name) || []), row]);
  }
  let list = Array.from(groups, ([name, items]) => ({ name, items })).sort((a, b) => b.items.length - a.items.length);
  if (list.length > SECTORS) list = [...list.slice(0, SECTORS - 1), { name: "其他", items: list.slice(SECTORS - 1).flatMap((group) => group.items) }];
  // 每个扇区至少留出能放下名字的宽度
  const weights = list.map((group) => Math.max(1.6, Math.sqrt(group.items.length) * 1.5));
  const total = weights.reduce((sum, value) => sum + value, 0) || 1;
  let angle = 0, rank = 0;
  const dots: Dot[] = [];
  const sectors = list.map((group, index) => {
    const from = angle, to = angle += (weights[index] / total) * Math.PI * 2;
    const byRing = new Map<number, CaseOverview[]>();
    for (const row of group.items) {
      const stage = stageIndex(row.case && hasDocuments(row) ? "done" : row.stage_code);
      const ring = hasDocuments(row) ? -1 : Math.min(stage, 7);
      byRing.set(ring, [...(byRing.get(ring) || []), row]);
    }
    Array.from(byRing).forEach(([ring, items]) => items.forEach((row, order) => {
      const spread = (to - from) * .72;
      const theta = from + (to - from) / 2 + (items.length === 1 ? ((row.case.id % 5) - 2) * spread * .06 : (order / (items.length - 1) - .5) * spread);
      const radius = ring === -1 ? 46 + ((row.case.id * 37) % 60) : ring >= 6 ? (CORE + NEAR) / 2 : RING[ring] + (order % 2 ? -5 : 5);
      const [x, y] = at(radius, theta);
      const tone = caseTone(row);
      dots.push({ row, x, y, tone, rank: tone === "miss" ? ++rank : 0 });
    }));
    return { ...group, from, to };
  });
  return { sectors, dots, hidden: all.length - rows.length };
}

export function CaseRadar({ rows }: { rows: CaseOverview[] }) {
  const router = useRouter();
  const { sectors, dots, hidden } = useMemo(() => layout(rows), [rows]);
  const [hover, setHover] = useState<Dot | null>(null);
  const [sector, setSector] = useState<string | null>(null);
  const lone = sectors.length === 1;
  return <div className="target" data-hover={!!hover}>
    <svg viewBox="0 0 760 760" className="radar" role="group" aria-label="办理靶图：越靠近中心离办结越近">
      <circle className="r-out" cx={C} cy={C} r={OUT} />
      <g className="r-tick" aria-hidden="true"><path d={Array.from({ length: 120 }, (_, i) => `M${point(OUT, i * Math.PI / 60)}L${point(OUT - (i % 10 ? 5 : 10), i * Math.PI / 60)}`).join("")} /></g>
      <circle className="r-wave" cx={C} cy={C} r={NEAR} aria-hidden="true" />
      {!lone && sectors.map((item) => <path key={item.name} className="r-wedge" data-on={sector === item.name}
        d={`M${C} ${C}L${point(OUT, item.from)}A${OUT} ${OUT} 0 ${item.to - item.from > Math.PI ? 1 : 0} 1 ${point(OUT, item.to)}Z`}
        onPointerEnter={() => setSector(item.name)} onPointerLeave={() => setSector(null)} />)}
      {RING.map((radius, index) => <circle key={radius} className="r-ring" cx={C} cy={C} r={radius} pathLength={1} style={{ "--i": index } as React.CSSProperties} />)}
      {!lone && sectors.map((item) => <path key={item.name} className="r-spoke" d={`M${point(NEAR, item.from)}L${point(OUT, item.from)}`} />)}
      <circle className="r-core r-near" cx={C} cy={C} r={NEAR} />
      <circle className="r-core r-ok" cx={C} cy={C} r={CORE} />
      <path className="r-x" d={`M${C - 12} ${C}h24M${C} ${C - 12}v24M${C - 7} ${C}a7 7 0 1 0 14 0a7 7 0 1 0-14 0`} aria-hidden="true" />
      {sectors.map((item, index) => {
        const pad = lone ? .02 : .022, mid = (item.from + item.to) / 2;
        const below = !lone && mid > Math.PI / 2 && mid < Math.PI * 1.5;
        const from = lone ? -Math.PI * .5 : item.from, to = lone ? Math.PI * .5 : item.to;
        const id = `arc-${index}`;
        const room = (to - from) * 340 / 17;
        const name = item.name.length > room - 3 ? `${item.name.slice(0, Math.max(2, Math.floor(room) - 4))}…` : item.name;
        return <g key={item.name} className="r-cat" data-on={sector === item.name}>
          <path className="r-arc" pathLength={1} d={lone ? `M${point(328, .012)}A328 328 0 1 1 ${point(328, -.012)}` : arc(328, item.from + pad, item.to - pad)} style={{ "--i": index } as React.CSSProperties} />
          <path id={id} d={arc(below ? 353 : 340, from, to, below)} fill="none" />
          <text><textPath href={`#${id}`} startOffset="50%" textAnchor="middle">{name}<tspan className="r-n" dx="6">{item.items.length}</tspan></textPath></text>
        </g>;
      })}
      <g className="r-lab" aria-hidden="true">{["案件信息", "材料", "事实", "争点", "依据", "类案"].map((name, index) => <text key={name} x={C} y={C - RING[index] + 4} textAnchor="middle">{name}</text>)}</g>
      <g className="r-dots">{dots.map((dot, index) => {
        const href = `/cases/${dot.row.case.id}`;
        return <a key={dot.row.case.id} href={href} className={`rd s-${dot.tone}`} data-dim={!!sector && !sectors.find((item) => item.name === sector)?.items.includes(dot.row)}
          aria-label={`${dot.row.case.title}，${dot.row.stage_label}`} style={{ transform: `translate(${dot.x}px, ${dot.y}px)`, "--i": Math.min(index, 24) } as React.CSSProperties}
          onClick={(event) => { if (event.metaKey || event.ctrlKey || event.shiftKey) return; event.preventDefault(); router.push(href); }}
          onPointerEnter={() => setHover(dot)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(dot)} onBlur={() => setHover(null)}>
          <g className="rd-in"><circle className="rd-hit" r="16" />
            {dot.tone === "miss" ? <rect x="-9.5" y="-9.5" width="19" height="19" rx="4.6" transform="rotate(45)" /> : <circle r={dot.tone === "near" ? 10 : 9} />}
            {dot.rank > 0 && dot.rank < 100 && <text y="5" textAnchor="middle">{dot.rank}</text>}
          </g>
        </a>;
      })}</g>
    </svg>
    <span className="sweep" aria-hidden="true" />
    {hover && <div className="tip" data-side={hover.x > C ? "l" : "r"} style={{ left: `${hover.x / 7.6}%`, top: `${hover.y / 7.6}%` }}>
      <b>{hover.row.case.title}</b><span>{hover.row.stage_label}{hover.row.pending_count > 0 ? ` · ${hover.row.pending_count} 项待确认` : ""}</span>
    </div>}
    {hidden > 0 && <small className="r-more">只画最近的 {LIMIT} 件，另有 {hidden} 件在案件管理里</small>}
  </div>;
}
