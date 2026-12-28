import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { chromium, expect, test, type Page, type Request, type TestInfo } from "@playwright/test";
import ffmpeg from "ffmpeg-static";
import { VISION_SAMPLES } from "../lib/local-vision";
import { noOverflow, openWithEngine, samples } from "./local-engine";

const INTERVIEW = "/open-source-forensics/idforge/face_rvc_textmismatch_1.webm";
const INTERVIEW_MP4 = "/vision-previews/idforge-face-rvc-1.mp4";
const CLIPS = VISION_SAMPLES.flatMap(({ path, previewPath }) => [path, previewPath!]);

const overlay = (page: Page) => page.getByLabel("实时目标标记");
const boxes = (page: Page, label: "face" | "person") => overlay(page).locator(`g[data-label=${label}]`);
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const isFrame = (sent: { url(): string }) => sent.url().includes("/frames?");

/** 点一个会下载文件的按钮，拿到文件内容。 */
async function download(page: Page, button: string) {
  const saving = page.waitForEvent("download");
  await press(page, button);
  return readFile(await (await saving).path());
}

/** 数这一页一共送出去多少帧，同时在路上的最多有几帧。 */
function countFrames(page: Page) {
  const frames = { sent: 0, most: 0 };
  let active = 0;
  const finished = (request: Request) => { if (isFrame(request)) active--; };
  page.on("request", (request) => { if (isFrame(request)) { frames.sent++; frames.most = Math.max(frames.most, ++active); } });
  page.on("requestfinished", finished);
  page.on("requestfailed", finished);
  return frames;
}

test.beforeEach(({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

test("追踪内置视频：框住人脸和人物，一次只送一帧，暂停就不送，导出的记录写明模型", async ({ page }) => {
  const frames = countFrames(page);
  await openWithEngine(page, "/vision");
  samples(...CLIPS);
  await expect(page.getByRole("heading", { level: 1, name: "视频证据定位" })).toBeVisible();
  await press(page, "开始追踪");
  await expect(boxes(page, "face")).toHaveCount(1);
  await expect(boxes(page, "person")).toHaveCount(1);
  await expect(overlay(page)).toHaveAttribute("viewBox", "0 0 640 360");
  await expect.poll(() => frames.sent).toBeGreaterThan(5);
  await press(page, "暂停视频");
  const paused = frames.sent;
  await page.waitForTimeout(450);
  expect(frames.sent).toBeLessThanOrEqual(paused + 1); // 暂停那一刻可能正好有一帧在路上
  expect(frames.most, "上一帧没回来，不送下一帧").toBe(1);

  await expect(page.getByRole("region", { name: "目标出现时间轴" }).getByRole("button")).not.toHaveCount(0);
  const targets = page.getByRole("complementary", { name: "目标索引" }).getByRole("button");
  expect(await targets.count()).toBeLessThanOrEqual(6); // 一个人不该断成很多条轨迹
  const light = await page.getByLabel("目标追踪视频").evaluate((video: HTMLVideoElement) => {
    const pen = Object.assign(document.createElement("canvas"), { width: 80, height: 45 }).getContext("2d")!;
    pen.drawImage(video, 0, 0, 80, 45);
    return pen.getImageData(0, 0, 80, 45).data.reduce((sum, value, index) => index % 4 === 3 ? sum : sum + value, 0);
  });
  expect(light, "视频画面不能是黑的").toBeGreaterThan(10_000);
  await noOverflow(page);

  const record = JSON.parse((await download(page, "导出记录")).toString());
  expect(record.observations.length).toBeGreaterThan(3);
  expect(record.engine.models[0].sha256).toHaveLength(64);
});

test("固定关键帧、导出标记图；换视频就清空，离开页面就停", async ({ page }) => {
  const frames = countFrames(page);
  await openWithEngine(page, "/vision");
  const [interview] = samples(INTERVIEW, ...CLIPS);
  await press(page, "开始追踪");
  await expect(boxes(page, "face")).toHaveCount(1);
  await press(page, "停止追踪");
  await press(page, "固定关键帧");
  await press(page, "查看关键帧 1");
  expect((await download(page, "导出标记图")).length).toBeGreaterThan(10_000);
  await press(page, "关闭关键帧预览");

  await page.getByRole("button", { name: /人物特写 · 唇形基准/ }).click();
  await expect(overlay(page)).toHaveAttribute("data-count", "0");
  await expect(page.getByRole("button", { name: "查看关键帧 1" })).toHaveCount(0);

  await page.getByLabel("选择案件视频文件").setInputFiles(interview);
  await expect(page.getByRole("heading", { name: "face_rvc_textmismatch_1.webm" })).toBeVisible();
  await press(page, "开始追踪");
  await expect(boxes(page, "face")).toHaveCount(1);
  await page.goto("/");
  const left = frames.sent;
  await page.waitForTimeout(500);
  expect(frames.sent).toBeLessThanOrEqual(left + 1);
});

test("搜索内置视频、切换检测模式、重置参数", async ({ page }) => {
  await page.goto("/vision");
  const clips = page.getByRole("region", { name: "追踪视频样本库" }).getByRole("button");
  await expect(clips).toHaveCount(5);
  await page.getByLabel("搜索追踪素材").fill("CHUG");
  await expect(clips).toHaveCount(2);
  await noOverflow(page);
  await press(page, "人脸");
  await expect(page.getByRole("slider", { name: "物体置信度阈值" })).toBeDisabled();
  await press(page, "重置");
  await expect(page.getByRole("slider", { name: "物体置信度阈值" })).toBeEnabled();
});

test("追踪接口：别的网站来的请求拒绝", async ({ page, request }) => {
  const api = await openWithEngine(page, "/vision", "engine");
  const foreign = { headers: { Origin: "https://untrusted.example" } };
  expect((await request.post(api.replace(/\/vision$/, "/sessions"), foreign)).status()).toBe(404);
  expect((await request.post(`${api}/sessions`, foreign)).status()).toBe(403);
});

test("追踪接口：不合格的帧、关掉的会话都拒绝", async ({ page, request }) => {
  const api = await openWithEngine(page, "/vision");
  const { session_id } = await (await request.post(`${api}/sessions`)).json();
  const frame = `${api}/sessions/${session_id}/frames?timestamp=0&sequence=0`;
  expect((await request.post(frame, { data: "not-an-image" })).status()).toBe(422);
  expect((await request.post(`${frame}&confidence=8`, { data: "x" })).status()).toBe(422);
  expect((await request.post(frame, { data: Buffer.alloc(1_600_000) })).status()).toBe(413);
  expect((await request.delete(`${api}/sessions/${session_id}`)).status()).toBe(204);
  expect((await request.post(frame, { data: "x" })).status()).toBe(410);
});

test("摄像头没给权限，告诉使用者可以改用本地视频", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: () => Promise.reject(new DOMException("Denied", "NotAllowedError")),
    });
  });
  await page.goto("/vision");
  await page.getByText("高级设置 · 实验").click();
  await press(page, "开启摄像头");
  await expect(page.getByRole("alert").filter({ hasText: "摄像头权限未获允许" })).toBeVisible();
});

/** 另开一个带假摄像头的浏览器，打开追踪页。 */
async function withCamera(info: TestInfo, use: (page: Page) => Promise<void>) {
  const { baseURL, launchOptions } = info.project.use;
  const browser = await chromium.launch({ ...launchOptions, args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  try {
    const page = await browser.newPage({ baseURL });
    await page.goto("/vision");
    await page.getByText("高级设置 · 实验").click();
    await use(page);
  } finally { await browser.close(); }
}

test("视频放不出来，也能改用摄像头", async ({}, info) => {
  test.skip(info.project.name !== "desktop-chromium", "假摄像头只有 Chromium 有，跑一遍就够");
  await withCamera(info, async (camera) => {
    await camera.getByLabel("选择案件视频文件").setInputFiles({ name: "broken.mp4", mimeType: "video/mp4", buffer: Buffer.from("这不是视频") });
    await expect(camera.getByText("浏览器无法解码此视频")).toBeVisible();
    await press(camera, "开启摄像头");
    await expect(camera.getByRole("heading", { name: "实时摄像头" })).toBeVisible();
    await expect(camera.getByRole("button", { name: "关闭摄像头" })).toBeVisible();
    await expect(camera.getByText("浏览器无法解码此视频")).toHaveCount(0);
  });
});

test("关掉摄像头，采集真的停下来", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop-chromium", "假摄像头只有 Chromium 有，跑一遍就够");
  await openWithEngine(page, "/vision");
  await withCamera(info, async (camera) => {
    await press(camera, "开启摄像头");
    await expect(camera.getByRole("button", { name: "关闭摄像头" })).toBeVisible();
    await press(camera, "开始追踪");
    await camera.waitForResponse((answer) => isFrame(answer) && answer.status() === 200);
    const stream = await camera.getByLabel("目标追踪视频").evaluateHandle((video: HTMLVideoElement) => video.srcObject as MediaStream);
    await press(camera, "关闭摄像头");
    expect(await stream.evaluate((media) => media.getTracks().every((track) => track.readyState === "ended"))).toBe(true);
  });
});

test("各种格式的视频都能选，本机转成 WebM 后能播放", async ({ page, request }, info) => {
  const api = await openWithEngine(page, "/vision", "engine");
  const [webm, mp4] = samples(INTERVIEW, INTERVIEW_MP4);
  const ready = (await request.post(`${api}/transcode?extension=mp4`, { data: "x" })).status();
  test.skip(ready === 503, "后端没设 LEXFLOW_FFMPEG，转不了码");
  test.skip(!ffmpeg || !existsSync(ffmpeg), "没装 ffmpeg-static 的程序，做不出各种格式的文件");
  const formats = info.project.name === "desktop-chromium" ? ["mp4", "webm", "mov", "m4v", "mkv", "avi"] : ["mp4", "mov"];
  let converted: Buffer = Buffer.alloc(0);
  for (const format of formats) {
    const file = info.outputPath(`input.${format}`);
    const made = spawnSync(ffmpeg!, ["-y", "-hide_banner", "-loglevel", "error", "-i", format === "webm" ? webm : mp4,
      "-t", "1", "-map", "0:v:0", "-c", "copy", ...(format === "m4v" ? ["-f", "mp4"] : []), file], { encoding: "utf8" });
    expect(made.status, made.stderr).toBe(0);
    const buffer = await readFile(file);
    await page.getByLabel("选择案件视频文件").setInputFiles({ name: `input.${format}`, mimeType: "application/octet-stream", buffer });
    await expect(page.getByRole("heading", { name: `input.${format}` })).toBeVisible();
    const answer = await request.post(`${api}/transcode?extension=${format}`, {
      headers: { "Content-Type": "application/octet-stream" }, data: buffer, timeout: 60_000,
    });
    expect(answer.status(), format).toBe(200);
    expect(answer.headers()["content-type"]).toContain("video/webm");
    converted = await answer.body();
    expect(converted.length).toBeGreaterThan(5000);
  }
  await page.getByLabel("选择案件视频文件").setInputFiles({ name: "converted.webm", mimeType: "video/webm", buffer: converted });
  await playsOn(page);
});

/** 点播放，确认画面真的在走，再暂停。 */
async function playsOn(page: Page) {
  const video = page.getByLabel("目标追踪视频");
  await expect.poll(() => video.evaluate((one: HTMLVideoElement) => one.readyState)).toBeGreaterThanOrEqual(2);
  await press(page, "播放视频");
  await expect.poll(() => video.evaluate((one: HTMLVideoElement) => one.currentTime)).toBeGreaterThan(.15);
  expect(await video.evaluate((one: HTMLVideoElement) => ({ error: one.error?.message ?? null, finite: Number.isFinite(one.duration) }))).toEqual({ error: null, finite: true });
}

test("五段内置视频在页面上都能播放", async ({ page }) => {
  samples(...CLIPS);
  await page.goto("/vision");
  const clips = page.getByRole("region", { name: "追踪视频样本库" }).getByRole("button");
  for (let index = 0; index < 5; index++) {
    await clips.nth(index).click();
    await playsOn(page);
    await press(page, "暂停视频");
  }
});

test("速度：连续追踪十秒，页面不卡，单帧不超过 200 毫秒", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop-chromium", "量的是这台电脑的速度，跑一遍就够");
  const frames = countFrames(page);
  await openWithEngine(page, "/vision");
  samples(...CLIPS);
  await page.getByLabel("目标追踪视频").evaluate((video: HTMLVideoElement) => { video.loop = true; });
  await page.getByLabel("处理帧率上限").selectOption("12");
  await press(page, "开始追踪");
  await expect(boxes(page, "face")).toHaveCount(1);
  const gaps = await page.evaluate(() => new Promise<number[]>((resolve) => {
    const start = performance.now(), values: number[] = [];
    let previous = start;
    requestAnimationFrame(function tick(now) {
      values.push(now - previous);
      previous = now;
      if (now - start >= 10_000) resolve(values);
      else requestAnimationFrame(tick);
    });
  }));
  await press(page, "停止追踪");
  const record = JSON.parse((await download(page, "导出记录")).toString());
  expect(frames.sent, "十秒里送出的帧数").toBeGreaterThan(50);
  expect(gaps.sort((a, b) => a - b)[Math.ceil(gaps.length * .95) - 1], "页面刷新间隔 P95（毫秒）").toBeLessThan(80);
  expect(record.latency_p95_ms, "单帧耗时 P95（毫秒）").toBeLessThan(200);
});

test("反复刷新页面，不会占满追踪会话", async ({ page, request }, info) => {
  test.skip(info.project.name !== "desktop-chromium", "测的是后端的会话数，跑一遍就够");
  const api = await openWithEngine(page, "/vision");
  samples(...CLIPS);
  const sessions = async () => (await (await request.get(`${api}/status`)).json()).active_sessions;
  const before = await sessions();
  for (let index = 0; index < 10; index++) {
    await press(page, "开始追踪");
    await expect(boxes(page, "face")).toHaveCount(1);
    expect(await sessions()).toBeLessThanOrEqual(before + 1);
    await page.reload();
  }
  await expect.poll(sessions).toBeLessThanOrEqual(before);
});
