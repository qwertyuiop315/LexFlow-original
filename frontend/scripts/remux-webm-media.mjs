import { existsSync, renameSync, rmSync } from "node:fs";
import { readdir } from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const require = createRequire(import.meta.url);
const ffmpegPath = process.env.FFMPEG_PATH || require("ffmpeg-static");
const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const mediaRoot = path.resolve(scriptDirectory, "../public");

function inspectDuration(filePath) {
  const result = spawnSync(ffmpegPath, ["-hide_banner", "-i", filePath], {
    encoding: "utf8",
  });
  const output = `${result.stdout || ""}\n${result.stderr || ""}`;
  const match = output.match(/Duration:\s+(\d+):(\d+):(\d+(?:\.\d+)?)/);
  if (!match) return null;
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]);
}

export function remuxWebm(filePath, { force = false } = {}) {
  if (!existsSync(filePath)) throw new Error(`WebM file not found: ${filePath}`);
  const before = inspectDuration(filePath);
  if (!force && Number.isFinite(before) && before > 0) {
    return { filePath, changed: false, duration: before };
  }
  const temporaryPath = `${filePath}.duration-fix.webm`;
  rmSync(temporaryPath, { force: true });
  const result = spawnSync(ffmpegPath, [
    "-y",
    "-hide_banner",
    "-loglevel", "error",
    "-i", filePath,
    "-map", "0",
    "-c", "copy",
    "-fflags", "+genpts",
    "-avoid_negative_ts", "make_zero",
    temporaryPath,
  ], { encoding: "utf8" });
  if (result.status !== 0) {
    rmSync(temporaryPath, { force: true });
    throw new Error(`WebM remux failed for ${filePath}: ${result.stderr || result.stdout}`);
  }
  const duration = inspectDuration(temporaryPath);
  if (!Number.isFinite(duration) || duration <= 0) {
    rmSync(temporaryPath, { force: true });
    throw new Error(`WebM remux did not produce a finite duration: ${filePath}`);
  }
  renameSync(temporaryPath, filePath);
  return { filePath, changed: true, duration };
}

async function collectWebmFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = await Promise.all(entries.map(async (entry) => {
    const target = path.join(directory, entry.name);
    if (entry.isDirectory()) return collectWebmFiles(target);
    return entry.isFile() && entry.name.endsWith(".webm") ? [target] : [];
  }));
  return files.flat();
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const requested = process.argv.slice(2);
  const files = requested.length
    ? requested.map((item) => path.resolve(item))
    : await collectWebmFiles(mediaRoot);
  let changed = 0;
  for (const filePath of files.sort()) {
    const result = remuxWebm(filePath);
    changed += Number(result.changed);
    console.log(`${result.changed ? "fixed" : "ok"} ${path.relative(mediaRoot, filePath)} ${result.duration.toFixed(3)}s`);
  }
  console.log(`WebM duration audit complete: ${files.length} checked, ${changed} repaired.`);
}
