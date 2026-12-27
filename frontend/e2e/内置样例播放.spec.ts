import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { CATALOG } from "../lib/aigc-catalog";
import recordings from "../lib/audio-examples.json";
import { VISION_SAMPLES } from "../lib/local-vision";
import { OPEN_SOURCE_FORENSIC_SAMPLES } from "../lib/open-source-forensic-samples";
import comparisons from "../lib/video-comparison-examples.json";
import { TYPICAL_VIDEO_SAMPLES } from "../lib/video-samples";
import { samples } from "./local-engine";

/** 同一段素材可能有两份：WebM 和 H.264。页面放得了 H.264 就用 H.264，测试也照这个挑。 */
type Clip = { webm?: string; mp4?: string };
const unique = (files: (string | undefined)[]) => Array.from(new Set(files)).filter((file) => file !== undefined);
const clip = (file: string): Clip => file.endsWith(".mp4") ? { mp4: file } : { webm: file };

const CLIPS: Clip[] = [
  ...CATALOG.filter(({ kind }) => kind === "video").map(({ path, original, h264_path }) => ({ ...clip(path), mp4: h264_path || original })),
  ...VISION_SAMPLES.map(({ path, previewPath }) => ({ ...clip(path), mp4: previewPath })),
  ...[...TYPICAL_VIDEO_SAMPLES, ...OPEN_SOURCE_FORENSIC_SAMPLES, ...comparisons.assets, ...recordings].map(({ path }) => clip(path)),
];

test("每份内置视频和录音都放得出来，画面往前走", async ({ page }, info) => {
  test.setTimeout(600_000);
  samples(...unique(CLIPS.flatMap(({ webm, mp4 }) => [webm, mp4])));
  await page.goto("/");
  const h264 = await page.evaluate(() => document.createElement("video").canPlayType('video/mp4; codecs="avc1.42E01E"') !== "");
  const files = unique(CLIPS.map(({ webm, mp4 }) => h264 ? mp4 ?? webm : webm));
  if (!h264) info.annotations.push({ type: "没放", description: `这个浏览器放不了 H.264，${CLIPS.filter(({ webm }) => !webm).length} 份只有 MP4 的没有试播` });

  const broken = await page.evaluate(async (files) => {
    const broken: { file: string; why: string }[] = [];
    for (const file of files) {
      const media = document.createElement(/\.(wav|flac)$/.test(file) ? "audio" : "video");
      Object.assign(media, { muted: true, playsInline: true, preload: "auto" });
      media.style.cssText = "position:fixed;bottom:0;right:0;width:160px;height:90px"; // 不在屏幕上的视频，手机浏览器不放
      document.body.append(media);
      try {
        await new Promise((resolve, reject) => {
          setTimeout(() => reject(new Error("8 秒没读出来")), 8_000);
          media.oncanplay = resolve;
          media.onerror = () => reject(new Error(media.error?.message || "解不开"));
          media.src = file;
        });
        await media.play();
        const deadline = performance.now() + 3_000;
        while (media.currentTime <= .05 && performance.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 50));
        if (media.currentTime <= .05) throw new Error("点了播放，画面不动");
        if (!Number.isFinite(media.duration) || media.duration <= 0) throw new Error(`时长不对：${media.duration}`);
      } catch (error) { broken.push({ file, why: String(error) }); }
      media.removeAttribute("src");
      media.load();
      media.remove();
    }
    return broken;
  }, files);
  expect(broken).toEqual([]);
});

test("内置样例和清单里登记的指纹一致", async ({}, info) => {
  test.skip(info.project.name !== "desktop-chromium", "只读文件，跑一遍就够");
  test.setTimeout(300_000);
  const listed = Array.from(new Map([
    ...CATALOG.flatMap((one) => [[one.original, one.sha256], [one.path, one.preview_sha256], [one.h264_path, one.h264_sha256]] as const),
    ...VISION_SAMPLES.map((one) => [one.previewPath, one.previewSha256] as const),
    ...[...comparisons.assets, ...recordings].map((one) => [one.path, one.sha256] as const),
  ])).filter((one): one is [string, string] => /\.(mp4|webm|flac)$/.test(one[0] ?? "")); // 图片在仓库里，不用另外装
  const files = samples(...listed.map(([url]) => url));
  const changed: string[] = [];
  for (let index = 0; index < files.length; index++) {
    const [url, sha256] = listed[index];
    if (createHash("sha256").update(await readFile(files[index])).digest("hex") !== sha256) changed.push(url);
  }
  expect(changed).toEqual([]);
});
