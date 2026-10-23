import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import path from "node:path";
import ffmpeg from "ffmpeg-static";

const root = path.resolve(import.meta.dirname, "..");
const files = {
  "idforge-face-rvc-1": "idforge/face_rvc_textmismatch_1.webm",
  "idforge-lip-tts-1": "idforge/lip_tts_textgen_1.webm",
  "chug-short-source": "chug/short-portrait-3m.webm",
  "chug-chain-source": "chug/platform-3m.webm",
  "stall-real-source": "stall/real-msrvtt-6282.webm",
};
const directory = path.join(root, "public/vision-previews");
mkdirSync(directory, { recursive: true });
const manifest = {};
for (const [id, file] of Object.entries(files)) {
  const input = path.join(root, "public/open-source-forensics", file);
  const output = path.join(directory, `${id}.mp4`);
  const run = spawnSync(ffmpeg, [
    "-y", "-hide_banner", "-loglevel", "error", "-i", input, "-map", "0:v:0", "-map", "0:a?",
    "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-threads", "2", output,
  ], { encoding: "utf8" });
  if (run.status !== 0) throw new Error(run.stderr);
  manifest[id] = {
    path: `/vision-previews/${id}.mp4`,
    sha256: createHash("sha256").update(readFileSync(output)).digest("hex"),
    original_sha256: createHash("sha256").update(readFileSync(input)).digest("hex"),
    conversion: "H.264 yuv420p / AAC; compatibility copy; original retained",
  };
}
writeFileSync(path.join(root, "lib/vision-previews.json"), JSON.stringify(manifest, null, 2) + "\n");
console.log(JSON.stringify(manifest, null, 2));
