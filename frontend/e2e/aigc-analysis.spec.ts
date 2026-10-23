import { test, expect } from "@playwright/test";
import { readFile, mkdir } from "node:fs/promises";
import path from "node:path";
import frontierSamples from "../lib/aigc-frontier.json";
import mediaIndex from "../lib/aigc-media-index.json";
import { createHash } from "node:crypto";

test("real frame inference, independent labels, upload and export without camera", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", { value: () => { throw new Error("Camera must not be used"); } });
  });
  await page.goto("/aigc");
  await expect(page.getByRole("heading", { name: "AI 成分分析", exact: true })).toBeVisible();
  await expect(page.locator(".lab-studio")).toHaveAttribute("data-engine-ready", "true");
  await expect(page.locator(".lab-sample")).toHaveCount(12);
  await expect(page.locator(".lab-stats")).toContainText("81");
  await page.getByLabel("视频采样").selectOption("6");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
  await expect(page.locator(".aigc-frame-grid > button")).toHaveCount(6);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出AI分析记录" }).click();
  const result = JSON.parse(await readFile((await (await download).path())!, "utf8"));
  expect(result.complete).toBe(true);
  expect(result.sha256).toHaveLength(64);
  expect(result.frames.every((f: { interpretation: string }) => f.interpretation === "uncalibrated_model_score_not_authenticity_probability")).toBe(true);
  expect(result.model.sha256).toHaveLength(64);
  await mkdir("../artifacts/aigc", { recursive: true });
  await page.evaluate(() => { document.documentElement.style.scrollBehavior = "auto"; window.scrollTo({ top: 0, behavior: "instant" }); });
  await page.screenshot({ path: `../artifacts/aigc/analysis-${info.project.name}.png`, fullPage: true, animations: "disabled" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
  await page.getByLabel("筛选AI基准").selectOption("真实视频对照");
  await expect(page.locator(".lab-filter-status")).toContainText("19 份匹配样本");
  await page.locator(".lab-sample-preview").first().click();
  await expect(page.locator(".aigc-reference > strong")).toHaveText("真实来源对照");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
  await page.getByLabel("上传AI分析文件").setInputFiles({
    name: "user-upload.webm", mimeType: "video/webm",
    buffer: await readFile(path.resolve("public/aigc-benchmarks/stall-gen2-1087.webm")),
  });
  await expect(page.locator(".aigc-reference > strong")).toHaveText("未知，用户上传");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
  await expect(page.locator(".aigc-frame-grid > button")).toHaveCount(6);
  await page.getByLabel("上传AI分析文件").setInputFiles(path.resolve("public/aigc-benchmarks/hidf-c01276_c01230.jpg"));
  await expect(page.locator(".aigc-reference > strong")).toHaveText("未知，用户上传");
  await page.getByLabel("检测模型").selectOption("face");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
  await expect(page.locator(".aigc-frame-grid > button")).toHaveCount(1);
  expect(errors).toEqual([]);
});

test("cancellation, unsupported input and API guards", async ({ page, request }, info) => {
  test.skip(info.project.name !== "chromium");
  await page.goto("/aigc");
  await page.getByLabel("视频采样").selectOption("24");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await page.getByRole("button", { name: "停止分析", exact: true }).click();
  await expect(page.getByRole("button", { name: "分析 AI 线索", exact: true })).toBeEnabled();
  await page.getByLabel("上传AI分析文件").setInputFiles({ name: "content.txt", mimeType: "text/plain", buffer: Buffer.from("This is not a video") });
  await expect(page.locator(".aigc-error").filter({ hasText: "音频和文本尚未接入" })).toBeVisible();
  const invalid = await request.post("http://127.0.0.1:8785/vision/aigc/frame?engine=unknown", { data: "x" });
  expect(invalid.status()).toBe(422);
  await expect.poll(async () => {
    const image = await request.post("http://127.0.0.1:8785/vision/aigc/frame?engine=general", { data: "bad-image" });
    return image.status();
  }).toBe(422);
  const cross = await request.post("http://127.0.0.1:8785/vision/aigc/prepare", { headers: { Origin: "https://untrusted.example" } });
  expect(cross.status()).toBe(403);
});

test("frontier library filters, pagination and real thumbnails", async ({ page }, info) => {
  await page.goto("/aigc");
  await page.getByLabel("筛选生成器").selectOption("Seedance 2.0");
  await expect(page.locator(".lab-sample")).toHaveCount(2);
  await page.locator(".lab-sample").last().scrollIntoViewIfNeeded();
  await expect.poll(() => page.locator(".lab-sample img").evaluateAll((images) => images.every((image) => (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await page.getByLabel("筛选样本集合").selectOption("2026 近期生成器");
  await expect(page.locator(".lab-filter-status")).toContainText("22 份匹配样本");
  await page.getByRole("button", { name: "下一页样本" }).click();
  await expect(page.locator(".lab-sample")).toHaveCount(10);
  await page.getByRole("button", { name: "列表视图" }).click();
  await expect(page.locator(".lab-sample-list")).toBeVisible();
  await page.getByLabel("筛选应用场景").selectOption("职场与访谈");
  await expect(page.locator(".lab-sample")).toHaveCount(2);
  await mkdir("../artifacts/aigc-expansion", { recursive: true });
  await page.evaluate(() => { document.documentElement.style.scrollBehavior = "auto"; window.scrollTo({ top: 0, behavior: "instant" }); });
  await page.screenshot({ path: `../artifacts/aigc-expansion/library-${info.project.name}.png`, fullPage: true, animations: "disabled" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
});

test("batch inference, durable reviews, comparison and safe CSV export", async ({ page }, info) => {
  await page.goto("/aigc");
  await page.getByLabel("筛选生成器").selectOption("Sora 2");
  await page.getByLabel("选择样本 Sora 2 / 01", { exact: true }).check();
  await page.getByLabel("选择样本 Sora 2 / 02", { exact: true }).check();
  await page.getByRole("button", { name: "加入队列（2）", exact: true }).click();
  await page.getByRole("button", { name: /批量任务/ }).click();
  await page.getByRole("button", { name: "运行队列", exact: true }).click();
  await expect(page.locator(".lab-queue article[data-state=done]")).toHaveCount(2);
  await page.getByRole("button", { name: "保存Sora 2 / 01复核记录", exact: true }).click();
  await page.getByRole("button", { name: "保存Sora 2 / 02复核记录", exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出批量结果" }).click();
  const batch = JSON.parse(await readFile((await (await download).path())!, "utf8"));
  expect(batch.items.every((i: { status: string; result: { complete: boolean } }) => i.status === "done" && i.result.complete)).toBe(true);
  await page.getByRole("button", { name: "复核记录", exact: true }).click();
  await expect(page.locator(".lab-records article")).toHaveCount(2);
  await page.getByRole("button", { name: "复核", exact: true }).first().click();
  await page.getByLabel("编辑复核状态").selectOption("needs_source");
  await page.getByLabel("复核备注").fill("=2+2");
  await page.getByRole("button", { name: "保存复核", exact: true }).click();
  await page.getByLabel("对比Sora 2 / 01", { exact: true }).check();
  await page.getByLabel("对比Sora 2 / 02", { exact: true }).check();
  await expect(page.locator(".lab-comparison section")).toHaveCount(2);
  await page.evaluate(() => { document.documentElement.style.scrollBehavior = "auto"; window.scrollTo({ top: 0, behavior: "instant" }); });
  await page.screenshot({ path: `../artifacts/aigc-expansion/review-${info.project.name}.png`, fullPage: true, animations: "disabled" });
  const csvDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出复核清单" }).click();
  const csv = await readFile((await (await csvDownload).path())!, "utf8");
  expect(csv).toContain("'=2+2");
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("lexflow:aigc-review:v1")!));
  expect(saved.every((r: { result: { frames: { thumbnail?: string }[] } }) => r.result.frames.every((f) => !f.thumbnail))).toBe(true);
  await page.reload();
  await page.getByRole("button", { name: "复核记录", exact: true }).click();
  await expect(page.locator(".lab-records article")).toHaveCount(2);
  await page.getByLabel("复核状态筛选").selectOption("needs_source");
  await expect(page.locator(".lab-records article")).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
});

test("batch cancel, upload limits and damaged storage", async ({ page }, info) => {
  test.skip(info.project.name !== "chromium");
  await page.goto("/aigc");
  await page.getByRole("button", { name: /批量任务/ }).click();
  const file = path.resolve("public/aigc-benchmarks/stall-gen2-1087.webm");
  await page.getByLabel("批量上传分析文件").setInputFiles([file, path.resolve("public/aigc-benchmarks/stall-gen2-1343.webm")]);
  await page.getByLabel("批量采样帧数").selectOption("24");
  await page.getByRole("button", { name: "运行队列", exact: true }).click();
  await page.getByRole("button", { name: "停止队列", exact: true }).click();
  await expect(page.locator(".lab-queue article[data-state=cancelled]")).toHaveCount(1);
  await expect(page.locator(".lab-queue article[data-state=queued]")).toHaveCount(1);
  await page.getByLabel("批量上传分析文件").setInputFiles(Array.from({ length: 9 }, (_, i) => ({ name: `f${i}.mp4`, mimeType: "video/mp4", buffer: Buffer.from("video") })));
  await expect(page.locator(".aigc-error").filter({ hasText: "最多 8 项" })).toBeVisible();
  await page.evaluate(() => localStorage.setItem("lexflow:aigc-review:v1", "[{\"bad\":true}]"));
  await page.reload();
  await page.getByRole("button", { name: "复核记录", exact: true }).click();
  await expect(page.locator(".aigc-error").filter({ hasText: "不会覆盖" })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("lexflow:aigc-review:v1"))).toBe("[{\"bad\":true}]");
});

test("every frontier clip is immutable and its compatible copy plays", async ({ page }, info) => {
  test.setTimeout(120_000);
  if (info.project.name === "chromium") {
    for (const sample of frontierSamples) {
      const buffer = await readFile(path.resolve("public", sample.original.slice(1)));
      expect(createHash("sha256").update(buffer).digest("hex")).toBe(sample.sha256);
      const compatible = mediaIndex[sample.id as keyof typeof mediaIndex];
      if ("h264_path" in compatible) {
        expect(createHash("sha256").update(await readFile(path.resolve("public", compatible.h264_path.slice(1)))).digest("hex")).toBe(compatible.h264_sha256);
      }
    }
  }
  await page.goto("/aigc");
  const paths = frontierSamples.map((sample) => {
    const compatible = mediaIndex[sample.id as keyof typeof mediaIndex];
    return { webm: sample.path, mp4: "h264_path" in compatible ? compatible.h264_path : sample.original };
  });
  const results = await page.evaluate(async (paths) => {
    const results: { path: string; error: string; advanced: boolean; duration: number }[] = [];
    for (const pathsForClip of paths) {
      const video = document.createElement("video"); video.muted = true; video.playsInline = true;
      video.style.cssText = "position:fixed;bottom:0;right:0;width:160px;height:90px";
      document.body.appendChild(video);
      const source = video.canPlayType('video/mp4; codecs="avc1.42E01E"') ? pathsForClip.mp4 : pathsForClip.webm;
      let error = "";
      try {
        await new Promise<void>((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error("decode-timeout")), 5000);
          video.onloadeddata = () => { clearTimeout(timer); resolve(); };
          video.onerror = () => { clearTimeout(timer); reject(new Error("decode-error")); };
          video.src = source;
        });
        await video.play();
        const deadline = performance.now() + 1500;
        while (video.currentTime <= .05 && performance.now() < deadline) await new Promise((r) => setTimeout(r, 50));
        video.pause();
      } catch (e) { error = e instanceof Error ? e.message : "error"; }
      results.push({ path: source, error, advanced: video.currentTime > .02, duration: video.duration });
      video.removeAttribute("src"); video.load(); video.remove();
    }
    return results;
  }, paths);
  expect(results.filter((r) => r.error || !r.advanced || !Number.isFinite(r.duration) || r.duration <= 0)).toEqual([]);
  expect(results).toHaveLength(40);
});
