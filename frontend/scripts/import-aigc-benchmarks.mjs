import { readFileSync, writeFileSync, mkdirSync, copyFileSync, readdirSync } from "node:fs";
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import path from "node:path";
import ffmpeg from "ffmpeg-static";

const root = path.resolve(import.meta.dirname, "../..");
const publicDir = path.join(root, "frontend/public/aigc-benchmarks");
mkdirSync(publicDir, { recursive: true });
const revision = (repo) => {
  const result = spawnSync("git", ["rev-parse", "HEAD"], { cwd: path.join(root, ".external", repo), encoding: "utf8" });
  if (result.status !== 0) throw new Error(result.stderr);
  return result.stdout.trim();
};
const hash = (file) => createHash("sha256").update(readFileSync(file)).digest("hex");
const samples = [];
const stall = path.join(root, ".external/STALL");
const stallRevision = revision("STALL");
const csv = readFileSync(path.join(stall, "datasets/demo_dataset/videos.csv"), "utf8").trim().split(/\r?\n/).slice(1);
const labels = new Map(csv.map((line) => { const [id, label, family] = line.split(","); return [`${family}/${id}`, label]; }));
for (const label of ["real", "fake"]) {
  const base = path.join(stall, "datasets/demo_dataset", label);
  for (const family of readdirSync(base).sort()) {
    for (const name of readdirSync(path.join(base, family)).filter((n) => n.endsWith(".mp4")).sort()) {
      const id = `stall-${family.toLowerCase()}-${name.slice(0, -4)}`;
      if (labels.get(`${family}/${name.slice(0, -4)}`) !== label) throw new Error(`Label mismatch ${id}`);
      const input = path.join(base, family, name), original = `${publicDir}/${id}.mp4`, preview = `${publicDir}/${id}.webm`;
      copyFileSync(input, original);
      const result = spawnSync(ffmpeg, ["-y", "-hide_banner", "-loglevel", "error", "-i", original,
        "-map", "0:v:0", "-an", "-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8",
        "-b:v", "1500k", "-threads", "2", preview], { encoding: "utf8" });
      if (result.status !== 0) throw new Error(result.stderr);
      const rel = `datasets/demo_dataset/${label}/${family}/${name}`;
      samples.push({ id, title: `${family} / ${name.slice(0, -4)}`, kind: "video", label,
        category: label === "real" ? "真实视频对照" : "生成视频",
        family, engine: "general", repository: "STALL", license: "CC BY-NC 4.0",
        original: `/aigc-benchmarks/${id}.mp4`, path: `/aigc-benchmarks/${id}.webm`,
        sha256: hash(original), preview_sha256: hash(preview), revision: stallRevision,
        source: `https://github.com/OmerBenHayun/STALL/blob/${stallRevision}/${rel}`,
        label_source: `https://github.com/OmerBenHayun/STALL/blob/${stallRevision}/datasets/demo_dataset/videos.csv`,
        commercial_clearance: "not_granted" });
    }
  }
}
const hidf = path.join(root, ".external/HiDF");
const hidfRevision = revision("HiDF");
// Deterministic first six files, selected before model evaluation.
for (const name of readdirSync(path.join(hidf, "samples/images")).filter((n) => n.endsWith(".jpg")).sort().slice(0, 6)) {
  const id = `hidf-${name.slice(0, -4)}`, target = `${publicDir}/${id}.jpg`;
  copyFileSync(path.join(hidf, "samples/images", name), target);
  samples.push({ id, title: `HiDF / ${name.slice(0, -4)}`, kind: "image", label: "fake",
    category: "人脸深伪", family: "HiDF", engine: "face", repository: "HiDF",
    license: "CC BY-NC 4.0", original: `/aigc-benchmarks/${id}.jpg`, path: `/aigc-benchmarks/${id}.jpg`,
    sha256: hash(target), preview_sha256: hash(target), revision: hidfRevision,
    source: `https://github.com/DSAIL-SKKU/HiDF/blob/${hidfRevision}/samples/images/${name}`,
    label_source: `https://github.com/DSAIL-SKKU/HiDF/blob/${hidfRevision}/README.md`,
    commercial_clearance: "not_granted" });
}
copyFileSync(path.join(stall, "LICENSE.txt"), `${publicDir}/STALL-LICENSE.txt`);
copyFileSync(path.join(hidf, "LICENSE"), `${publicDir}/HiDF-LICENSE.txt`);
writeFileSync(path.join(root, "frontend/lib/aigc-benchmarks.json"), JSON.stringify(samples, null, 2) + "\n");
console.log(JSON.stringify({ count: samples.length, real: samples.filter((s) => s.label === "real").length,
  fake: samples.filter((s) => s.label === "fake").length, stallRevision, hidfRevision }, null, 2));
