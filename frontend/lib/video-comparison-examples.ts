import data from "./video-comparison-examples.json";

export type ComparisonExampleAsset = { id: string; title: string; filename: string; path: string; poster: string; sha256: string; duration: number; source_ids: string[]; pattern: string };
export type ComparisonExample = { id: string; title: string; category: string; source_id: string; target_ids: string[]; tags: string[] };
export const COMPARISON_EXAMPLES: ComparisonExample[] = data.cases;
export const COMPARISON_SOURCES = data.sources;
export function comparisonAsset(id: string): ComparisonExampleAsset {
  const asset = data.assets.find(item => item.id === id);
  if (!asset) throw new Error("比对素材不存在");
  return asset;
}
export async function verifiedVideoFile(path: string, filename: string, sha256: string, headers?: HeadersInit) {
  const response = await fetch(path, { headers });
  if (!response.ok) throw new Error(`视频读取失败：${filename}`);
  const data = await response.arrayBuffer();
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data))).map(value => value.toString(16).padStart(2, "0")).join("");
  if (digest !== sha256) throw new Error(`视频原件校验失败：${filename}`);
  return new File([data], filename, { type: filename.endsWith(".webm") ? "video/webm" : "video/mp4" });
}
export async function loadComparisonExample(example: ComparisonExample) {
  const assets = [comparisonAsset(example.source_id), ...example.target_ids.map(comparisonAsset)];
  const files = await Promise.all(assets.map(asset => verifiedVideoFile(asset.path, asset.filename, asset.sha256)));
  return { source: new File([files[0]], `${example.title}_原片.mp4`, { type: files[0].type }), targets: files.slice(1) };
}
