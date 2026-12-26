// 从 public/maps 里的省界数据抽出轻量轮廓，给案例地图总览页用：node scripts/build-map-outlines.mjs
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const maps = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../public/maps");
const EUROPE = new Set(["Albania", "Austria", "Belarus", "Belgium", "Bosnia and Herzegovina", "Bulgaria", "Croatia", "Cyprus", "Czech Republic", "Denmark", "England", "Estonia", "Finland", "France", "Germany", "Greece", "Hungary", "Iceland", "Ireland", "Italy", "Kosovo", "Latvia", "Lithuania", "Luxembourg", "Macedonia", "Moldova", "Montenegro", "Netherlands", "Northern Cyprus", "Norway", "Poland", "Portugal", "Romania", "Serbia", "Slovakia", "Slovenia", "Spain", "Sweden", "Switzerland", "Ukraine"]);

function distance([x, y], [x1, y1], [x2, y2]) {
  const length = Math.hypot(x2 - x1, y2 - y1);
  return length ? Math.abs((y2 - y1) * x - (x2 - x1) * y + x2 * y1 - y2 * x1) / length : Math.hypot(x - x1, y - y1);
}
function simplify(points, tolerance) {
  if (points.length < 3) return points;
  let at = 0, far = 0;
  for (let i = 1; i < points.length - 1; i += 1) { const d = distance(points[i], points[0], points.at(-1)); if (d > far) { far = d; at = i; } }
  if (far <= tolerance) return [points[0], points.at(-1)];
  return [...simplify(points.slice(0, at + 1), tolerance).slice(0, -1), ...simplify(points.slice(at), tolerance)];
}
const area = (ring) => Math.abs(ring.reduce((sum, [x, y], i) => { const [a, b] = ring[(i + 1) % ring.length]; return sum + x * b - a * y; }, 0) / 2);
function closed(ring, tolerance) {
  // 首尾同点时先从最远处切开，否则整圈会被化简没
  const far = ring.reduce((best, point, i) => Math.hypot(point[0] - ring[0][0], point[1] - ring[0][1]) > Math.hypot(ring[best][0] - ring[0][0], ring[best][1] - ring[0][1]) ? i : best, 0);
  return [...simplify(ring.slice(0, far + 1), tolerance).slice(0, -1), ...simplify(ring.slice(far), tolerance)].map(([x, y]) => [+x.toFixed(2), +y.toFixed(2)]);
}
const rings = (feature) => (feature.geometry.type === "Polygon" ? [feature.geometry.coordinates] : feature.geometry.coordinates).map((polygon) => polygon[0]);
const read = (name) => JSON.parse(readFileSync(path.join(maps, name), "utf8")).features;
const land = (features, tolerance, smallest) => features.flatMap(rings).filter((ring) => area(ring) > smallest).map((ring) => closed(ring, tolerance));

const china = read("china-provinces.geojson");
const output = {
  // 南海诸岛界线是一组独立的短线，单独保留
  CN: { land: land(china.filter((item) => item.properties.adchar !== "JD"), .12, .01), line: china.filter((item) => item.properties.adchar === "JD").flatMap(rings).map((ring) => closed(ring, .03)) },
  US: { land: land(read("us-states.geojson").filter((item) => !["Alaska", "Hawaii", "Puerto Rico"].includes(item.properties.name)), .08, .02), line: [] },
  EUROPE: { land: land(read("world-countries.geojson").filter((item) => EUROPE.has(item.properties.name)), .08, .05).filter((ring) => ring.some(([, lat]) => lat < 72)), line: [] },
};
writeFileSync(path.join(maps, "outlines.json"), JSON.stringify(output));
