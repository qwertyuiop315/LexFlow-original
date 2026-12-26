import { test, expect, chromium } from "@playwright/test";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { spawnSync } from "node:child_process";

const artifacts = path.resolve("../artifacts/local-vision");
const sample = path.resolve("public/open-source-forensics/idforge/face_rvc_textmismatch_1.webm");
const backend = process.env.VISION_API_URL || "http://127.0.0.1:8785";

test("real local inference, tracking, evidence and resource lifecycle", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  let requests = 0;
  page.on("request", (request) => { if (request.url().includes("/frames?")) requests++; });
  await page.goto("/vision");
  await expect(page.getByRole("heading", { name: "视频证据定位" })).toBeVisible();
  await page.locator("video").evaluate((video: HTMLVideoElement) => new Promise<void>((resolve) => {
    if (video.readyState >= 2) resolve();
    else video.addEventListener("loadeddata", () => resolve(), { once: true });
  }));
  await page.getByRole("button", { name: "开始追踪", exact: true }).click();
  await expect(page.locator(".vision-overlay g[data-label=face]")).toHaveCount(1);
  await expect(page.locator(".vision-overlay g[data-label=person]")).toHaveCount(1);
  await expect(page.locator(".vision-overlay")).toHaveAttribute("viewBox", "0 0 640 360");
  await page.waitForTimeout(2200);
  await page.getByRole("button", { name: "暂停视频", exact: true }).click();
  await expect(page.locator(".vision-timeline-row")).not.toHaveCount(0);
  const baseline = requests;
  await page.waitForTimeout(450);
  expect(requests).toBeLessThanOrEqual(baseline + 1);
  const targetIds = await page.locator(".vision-target-list strong").allTextContents();
  expect(targetIds.length).toBeLessThanOrEqual(6);
  await mkdir(artifacts, { recursive: true });
  await page.evaluate(() => { document.documentElement.style.scrollBehavior = "auto"; window.scrollTo({ top: 0, behavior: "instant" }); });
  await page.screenshot({ path: `${artifacts}/tracking-${info.project.name}.png`, fullPage: true, animations: "disabled" });
  const bbox = await page.locator("video").evaluate((v: HTMLVideoElement) => {
    const c = document.createElement("canvas"); c.width = 80; c.height = 45;
    const context = c.getContext("2d")!; context.drawImage(v, 0, 0, 80, 45);
    return Array.from(context.getImageData(0, 0, 80, 45).data).filter((v, i) => i % 4 !== 3).reduce((a, b) => a + b, 0);
  });
  expect(bbox).toBeGreaterThan(10000);
  const jsonDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出记录", exact: true }).click();
  const jsonPath = await (await jsonDownload).path();
  const report = JSON.parse(await readFile(jsonPath!, "utf8"));
  expect(report.observations.length).toBeGreaterThan(3);
  expect(report.engine.models[0].sha256).toHaveLength(64);
  expect(report.latency_p95_ms).toBeLessThan(200);
  await writeFile(`${artifacts}/browser-${info.project.name}.json`, JSON.stringify(report, null, 2));

  await page.getByRole("button", { name: "停止追踪", exact: true }).click();
  await page.getByRole("button", { name: "固定关键帧", exact: true }).click();
  await expect(page.getByRole("button", { name: "查看关键帧 1" })).toBeVisible();
  await page.getByRole("button", { name: "查看关键帧 1" }).click();
  const jpegDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出标记图" }).click();
  const jpegPath = await (await jpegDownload).path();
  expect((await readFile(jpegPath!)).length).toBeGreaterThan(10_000);
  await page.getByRole("button", { name: "关闭关键帧预览" }).click();
  await page.getByRole("button", { name: /人物特写 · 唇形基准/ }).click();
  await expect(page.locator(".vision-overlay")).toHaveAttribute("data-count", "0");
  await expect(page.getByRole("button", { name: "查看关键帧 1" })).toHaveCount(0);
  await page.getByLabel("选择案件视频文件").setInputFiles(sample);
  await expect(page.locator(".vision-source-bar strong")).toHaveText("face_rvc_textmismatch_1.webm");
  await page.getByRole("button", { name: "开始追踪", exact: true }).click();
  await expect(page.locator(".vision-overlay g[data-label=face]")).toHaveCount(1);
  await page.goto("/");
  const stopped = requests;
  await page.waitForTimeout(500);
  expect(requests).toBeLessThanOrEqual(stopped + 1);
  expect(errors).toEqual([]);
});

test("search, filters and responsive workflow surfaces", async ({ page }, info) => {
  await mkdir(artifacts, { recursive: true });
  await page.goto("/");
  await expect(page.locator(".workspace-topic-stat")).toContainText("13");
  await page.screenshot({ path: `${artifacts}/workspace-${info.project.name}.png`, fullPage: true, animations: "disabled" });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2);
  expect(overflow).toBe(false);
  const desktop = page.locator(".desktop-command-trigger");
  if (await desktop.isVisible()) await desktop.click();
  else await page.getByRole("button", { name: "打开全局搜索", exact: true }).click();
  await page.getByRole("searchbox", { name: "搜索操作" }).fill("京0491");
  await expect(page.getByRole("option")).toHaveCount(1);
  await expect(page.getByRole("option")).toContainText("李某诉刘某");
  await page.keyboard.press("Escape");
  await page.goto("/cases?layout=table");
  await page.getByLabel("搜索案件", { exact: true }).fill("京0491");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.goto("/memory");
  await page.getByLabel("检索法律记忆").fill("不存在的知识条目");
  await expect(page.getByText("没有匹配的法律记忆。")).toBeVisible();
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await expect(page.locator(".reasoning-card")).not.toHaveCount(0);
  await page.goto("/vision");
  await expect(page.locator(".vision-library-grid > button")).toHaveCount(5);
  await page.getByLabel("搜索追踪素材").fill("CHUG");
  await expect(page.locator(".vision-library-grid > button")).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
  await page.getByRole("button", { name: "人脸", exact: true }).click();
  await expect(page.getByRole("slider", { name: "物体置信度阈值" })).toBeDisabled();
  await page.getByRole("button", { name: "重置", exact: true }).click();
  await expect(page.getByRole("slider", { name: "物体置信度阈值" })).toBeEnabled();
});

test("input validation, origin restriction and session cleanup", async ({ request }, info) => {
  test.skip(info.project.name !== "chromium");
  const forbidden = await request.post(`${backend}/sessions`, { headers: { Origin: "https://untrusted.example" } });
  expect(forbidden.status()).toBe(404);
  const denied = await request.post(`${backend}/vision/sessions`, { headers: { Origin: "https://untrusted.example" } });
  expect(denied.status()).toBe(403);
  const session = await (await request.post(`${backend}/vision/sessions`)).json();
  const frame = `${backend}/vision/sessions/${session.session_id}/frames?timestamp=0&sequence=0`;
  expect((await request.post(frame, { data: "not-an-image" })).status()).toBe(422);
  expect((await request.post(`${frame}&confidence=8`, { data: "x" })).status()).toBe(422);
  expect((await request.post(frame, { data: Buffer.alloc(1_600_000) })).status()).toBe(413);
  expect((await request.delete(`${backend}/vision/sessions/${session.session_id}`)).status()).toBe(204);
  expect((await request.post(frame, { data: "x" })).status()).toBe(410);
});

test("camera denial and synthetic camera lifecycle", async ({ page }, info) => {
  test.skip(info.project.name !== "chromium");
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: () => Promise.reject(new DOMException("Denied", "NotAllowedError")),
    });
  });
  await page.goto("/vision");
  await page.locator("summary", { hasText: "高级设置" }).click();
  await page.getByRole("button", { name: "开启摄像头", exact: true }).click();
  await expect(page.locator(".vision-error")).toContainText("摄像头权限未获允许");
  const browser = await chromium.launch({ headless: true, args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  try {
    const cameraPage = await browser.newPage();
    await cameraPage.goto("http://127.0.0.1:8784/vision");
    await cameraPage.locator("summary", { hasText: "高级设置" }).click();
    await cameraPage.getByRole("button", { name: "开启摄像头", exact: true }).click();
    await expect(cameraPage.getByRole("button", { name: "关闭摄像头", exact: true })).toBeVisible();
    await cameraPage.getByRole("button", { name: "开始追踪", exact: true }).click();
    await cameraPage.waitForResponse((r) => r.url().includes("/frames?") && r.status() === 200);
    await cameraPage.locator("video").evaluate((v: HTMLVideoElement) => { (window as unknown as { testStream: MediaStream }).testStream = v.srcObject as MediaStream; });
    await cameraPage.getByRole("button", { name: "关闭摄像头", exact: true }).click();
    expect(await cameraPage.evaluate(() => (window as unknown as { testStream: MediaStream }).testStream.getTracks().every((t) => t.readyState === "ended"))).toBe(true);
  } finally { await browser.close(); }
});

test("video containers and local compatibility conversion", async ({ page, request }, info) => {
  const folder = `${artifacts}/formats-${info.project.name}`;
  await mkdir(folder, { recursive: true });
  const mp4 = path.resolve("public/vision-previews/idforge-face-rvc-1.mp4");
  const formats = info.project.name === "chromium" ? ["mp4", "webm", "mov", "m4v", "mkv", "avi"] : ["mp4", "mov"];
  await page.goto("/vision");
  for (const format of formats) {
    const file = `${folder}/input.${format}`;
    const command = spawnSync(path.resolve("node_modules/ffmpeg-static/ffmpeg"), [
      "-y", "-hide_banner", "-loglevel", "error", "-i", format === "webm" ? sample : mp4,
      "-t", "1", "-map", "0:v:0", "-c", "copy",
      ...(format === "m4v" ? ["-f", "mp4"] : []), file,
    ], { encoding: "utf8" });
    expect(command.status, command.stderr).toBe(0);
    await page.getByLabel("选择案件视频文件").setInputFiles(file);
    await expect(page.locator(".vision-source-bar strong")).toHaveText(`input.${format}`);
    const conversion = await request.post(`${backend}/vision/transcode?extension=${format}`, {
      headers: { "Content-Type": "application/octet-stream" }, data: await readFile(file),
    });
    expect(conversion.status()).toBe(200);
    expect(conversion.headers()["content-type"]).toContain("video/webm");
    expect((await conversion.body()).length).toBeGreaterThan(5000);
    if (format === formats[formats.length - 1]) {
      await page.getByLabel("选择案件视频文件").setInputFiles({
        name: "converted.webm", mimeType: "video/webm", buffer: await conversion.body(),
      });
      await page.getByRole("button", { name: "播放视频", exact: true }).click();
      await expect.poll(async () => page.locator("video").evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(.1);
      expect(await page.locator("video").evaluate((v: HTMLVideoElement) => v.error?.code ?? 0)).toBe(0);
    }
  }
});

test("all builtin tracking clips decode without errors", async ({ page }, info) => {
  await page.goto("/vision");
  for (let index = 0; index < 5; index++) {
    await page.locator(".vision-library-grid > button").nth(index).click();
    await expect.poll(async () => page.locator("video").evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThanOrEqual(2);
    await page.getByRole("button", { name: "播放视频", exact: true }).click();
    await expect.poll(async () => page.locator("video").evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(.15);
    expect(await page.locator("video").evaluate((v: HTMLVideoElement) => ({ error: v.error?.message ?? null, finite: Number.isFinite(v.duration) }))).toEqual({ error: null, finite: true });
    await page.getByRole("button", { name: "暂停视频", exact: true }).click();
  }
  await page.screenshot({ path: `${artifacts}/library-${info.project.name}.png`, fullPage: true, animations: "disabled" });
});

test("bounded requests and responsive playback under sustained inference", async ({ page }, info) => {
  test.skip(info.project.name !== "chromium");
  let active = 0, peak = 0, requests = 0;
  page.on("request", (r) => { if (r.url().includes("/frames?")) { active++; requests++; peak = Math.max(peak, active); } });
  const completed = (r: { url(): string }) => { if (r.url().includes("/frames?")) active--; };
  page.on("requestfinished", completed);
  page.on("requestfailed", completed);
  await page.goto("/vision");
  await page.locator("video").evaluate((v: HTMLVideoElement) => { v.loop = true; });
  await page.getByLabel("处理帧率上限").selectOption("12");
  await page.getByRole("button", { name: "开始追踪", exact: true }).click();
  await expect(page.locator(".vision-overlay g[data-label=face]")).toHaveCount(1);
  const gaps = await page.evaluate(() => new Promise<number[]>((resolve) => {
    const start = performance.now();
    let previous = start;
    const values: number[] = [];
    function tick(now: number) {
      values.push(now - previous);
      previous = now;
      if (now - start >= 10_000) resolve(values);
      else requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }));
  await page.getByRole("button", { name: "停止追踪", exact: true }).click();
  const ordered = [...gaps].sort((a, b) => a - b);
  const report = { duration_ms: gaps.reduce((a, b) => a + b, 0), animation_frames: gaps.length,
    ui_frame_gap_p95_ms: ordered[Math.ceil(ordered.length * .95) - 1],
    max_ui_frame_gap_ms: Math.max(...gaps), max_inflight_inference: peak, requests };
  expect(report.ui_frame_gap_p95_ms).toBeLessThan(80);
  expect(peak).toBe(1);
  expect(requests).toBeGreaterThan(50);
  await writeFile(`${artifacts}/smoothness.json`, JSON.stringify(report, null, 2));
});

test("hard refresh does not exhaust tracking sessions", async ({ page, request }, info) => {
  test.skip(info.project.name !== "chromium");
  const baseline = (await (await request.get(`${backend}/vision/status`)).json()).active_sessions;
  await page.goto("/vision");
  for (let index = 0; index < 10; index++) {
    await page.getByRole("button", { name: "开始追踪", exact: true }).click();
    await expect(page.locator(".vision-overlay g[data-label=face]")).toHaveCount(1);
    const count = (await (await request.get(`${backend}/vision/status`)).json()).active_sessions;
    expect(count).toBeLessThanOrEqual(baseline + 1);
    await page.reload();
  }
  await expect.poll(async () => (await (await request.get(`${backend}/vision/status`)).json()).active_sessions).toBeLessThanOrEqual(baseline);
});
