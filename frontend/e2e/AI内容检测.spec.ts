import { readFile } from "node:fs/promises";
import { expect, test, type Page, type Response } from "@playwright/test";
import { evidenceReport, exportableResult, reportMarkdown, type Result } from "../lib/aigc-analysis";
import { noOverflow, openWithEngine, samples } from "./local-engine";

const GENERATED_CLIP = "/aigc-benchmarks/stall-gen2-1087.mp4";
const SORA_CLIPS = ["/aigc-frontier/gb-sora2-01.mp4", "/aigc-frontier/gb-sora2-02.mp4"];
const PORTRAIT = "public/aigc-benchmarks/hidf-c01276_c01230.jpg"; // 图片在仓库里，不用另外装

/** 编一份检测结果：不跑模型，也能核对报告怎么写、记录怎么存。 */
function madeUp(id: string, scores = [1, .9, .8, .4, .1, 0]): Result {
  return {
    id, engine: "general", complete: true, created: "2026-09-09T00:00:00Z",
    source: { id, kind: "video", title: `${id}.mp4`, label: "fake", repository: "本地上传", path: "blob:private", original: "blob:private",
      sha256: "", preview_sha256: "", revision: "", source: "", engine: "general", license: "使用者提供", category: "待检测" },
    sha256: "a".repeat(64), duration: 6,
    model: { id: "general", name: "pinned-model", sha256: "b".repeat(64), license: "MIT", revision: "fixed", scope: "visual", source: "" },
    sampling: { requested: scores.length, strategy: "uniform_midpoints", preview_sha256: "c".repeat(64), preview_is_derived: true },
    frames: scores.map((score, i) => ({ synthetic_score: score, processing_ms: 12, frame_sha256: "d".repeat(64),
      model_sha256: "b".repeat(64), interpretation: "uncalibrated_model_score_not_authenticity_probability", band: "", engine: "general", time: i + .5, thumbnail: "data:private" })),
  };
}

/** 切到某个视图。样本库和批量任务的按钮后面带数字，只认开头。 */
function openTab(page: Page, name: "单项分析" | "批量任务" | "复核记录" | "样本库") {
  return page.getByRole("group", { name: "分析工作区视图" }).getByRole("button", { name: new RegExp(`^${name}`) }).click();
}

/** 在样本库里搜到这一份，选上它。 */
async function pick(page: Page, id: string) {
  await openTab(page, "样本库");
  const library = page.getByRole("region", { name: "公开基准样本" });
  await library.getByRole("button", { name: "全部样本" }).click();
  await library.getByLabel("搜索AI基准").fill(id);
  await expect(library.getByRole("article")).toHaveCount(1);
  await library.getByRole("button", { name: /^打开样本/ }).click();
}

const conclusion = (page: Page) => page.getByRole("complementary", { name: "检验结论报告" });
const sampled = (page: Page) => page.getByRole("group", { name: "采样帧列表" }).getByRole("button");

async function analyze(page: Page) {
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(conclusion(page)).toHaveAttribute("data-result-ready", "true", { timeout: 60_000 });
}

/** 点一个会下载文件的按钮，拿到文件内容。 */
async function download(page: Page, button: string) {
  const saving = page.waitForEvent("download");
  await page.getByRole("button", { name: button, exact: true }).click();
  return readFile(await (await saving).path());
}

const startsRun = (answer: Response) => answer.request().method() === "POST" && answer.url().endsWith("/vision/forensics/runs");
const runs: Promise<string>[] = [];

test.beforeEach(({ page }) => {
  page.on("pageerror", (error) => { throw error; });
  page.on("response", (answer) => {
    if (startsRun(answer) && answer.ok()) runs.push(answer.json().then(({ id }) => `${answer.url()}/${id}`));
  });
});

// 检测会把原件存进工作台，测完删掉。没跑完的要等它跑完才删得掉：后端一次只跑一份，不等的话下一条测试会被挡住。
test.afterEach(async ({ request }) => {
  for (const run of await Promise.all(runs.splice(0))) {
    await request.delete(run);
    await expect.poll(async () => (await request.get(run)).status(), { timeout: 60_000 }).toBe(404);
  }
});

test("报告只看分数、不看样例标签；有分歧、没跑完都照实写", () => {
  const result = madeUp("contract-test");
  expect(evidenceReport(result)).toEqual(evidenceReport({ ...result, source: { ...result.source, label: "real" } }));
  expect(evidenceReport(result).title).toBe("片段信号存在分歧");
  expect(evidenceReport({ ...result, complete: false }).band).toBe("pending");
  expect(evidenceReport(madeUp("low", Array(6).fill(.1))).title).toBe("未检出稳定合成信号");
  expect(evidenceReport(madeUp("high", Array(6).fill(.95))).high).toBe(6);
  const written = reportMarkdown(result);
  for (const line of [result.model.sha256, `原件 SHA-256：${result.sha256}`, "未检测音频", "来源记录（不参与推理）"]) expect(written).toContain(line);
  const exported = exportableResult(result);
  expect(exported.source.original).toBe("");
  expect(exported.frames.every((frame) => !("thumbnail" in frame))).toBe(true);
});

test("检测内置视频：每帧分数和公布的记录一致，能看帧、导出、下载报告", async ({ page, request }, info) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", { value: () => { throw new Error("检测文件不该用摄像头"); } });
  });
  const api = await openWithEngine(page, "/aigc");
  samples(GENERATED_CLIP);
  await expect(page.getByRole("heading", { level: 1, name: "AI / 深伪检测" })).toBeVisible();
  await expect(page.getByText("检测引擎就绪")).toBeVisible();
  await pick(page, "stall-gen2-1087");
  await page.getByLabel("视频采样").selectOption("6");
  await analyze(page);
  await expect(sampled(page)).toHaveCount(6);
  await expect(conclusion(page)).not.toContainText("%"); // 分数没校准过，不能写成百分比

  const record = JSON.parse((await download(page, "导出AI分析记录")).toString());
  const published = (await (await request.get("/aigc-showcase/all-tests.json")).json()).records.find((one: { id: string }) => one.id === "stall-gen2-1087");
  expect(record).toMatchObject({
    complete: true, sha256: published.sha256, source: { label: "fake" }, model: { sha256: expect.stringMatching(/^[0-9a-f]{64}$/) },
    sampling: { requested: 6, decoder: "opencv-original-v2", preview_sha256: published.sha256, preview_is_derived: false },
  });
  record.frames.forEach((frame: Result["frames"][number], index: number) => {
    expect(frame.interpretation).toBe("uncalibrated_model_score_not_authenticity_probability");
    expect(frame.frame_sha256, "抽到的要是同一帧画面").toBe(published.frames[index].frame_sha256);
    for (const model of ["general", "community"] as const) {
      expect(Math.abs(frame.model_scores![model] - published.frames[index].model_scores[model]), `第 ${index + 1} 帧 ${model}`).toBeLessThan(0.000002);
    }
  });

  const viewer = page.getByRole("group", { name: "检验画面与采样定位" });
  await conclusion(page).getByRole("button", { name: /^SigLIP 最高分/ }).click();
  await expect(viewer.getByRole("img", { name: /^检验采样帧/ })).toBeVisible();
  await expect(viewer.getByRole("status")).toContainText(/SigLIP \d\.\d{3} · Community \d\.\d{3}/);
  await page.getByRole("button", { name: "原始画面", exact: true }).click();
  await expect(page.getByLabel("AI分析视频")).toBeVisible();

  expect((await download(page, "下载检验报告")).subarray(0, 5).toString()).toBe("%PDF-");
  const report = await (await request.get(`${api}/forensics/runs/${record.id}/report?format=txt`)).text();
  for (const line of ["SigLIP", `原件 SHA-256：${record.sha256}`, "本次未检测音频"]) expect(report).toContain(line);

  await noOverflow(page);
  const overlap = await page.getByRole("region", { name: "待检原件" }).locator("..").evaluate((board) => {
    const boxes = Array.from(board.children, (child) => child.getBoundingClientRect());
    return boxes.some((a, i) => boxes.some((b, j) => i < j && Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
      && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
  });
  expect(overlap, "原件、时间线和结论不能互相盖住").toBe(false);
  if (info.project.name === "desktop-chromium") {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.reload();
    await expect(page.getByRole("button", { name: "分析 AI 线索", exact: true })).toBeInViewport({ ratio: 1 });
  }
});

test("上传的文件：来源写未知，改了文件名分数也不变，人脸模型也能用", async ({ page }) => {
  await openWithEngine(page, "/aigc");
  const [clip] = samples("/aigc-benchmarks/stall-gen2-1087.webm");
  const upload = page.getByLabel("上传AI分析文件");
  const original = page.getByRole("region", { name: "待检原件" });
  await upload.setInputFiles({ name: "user-upload.webm", mimeType: "video/webm", buffer: await readFile(clip) });
  await expect(original.getByRole("heading", { name: "user-upload.webm" })).toBeVisible();
  await expect(original).toContainText("本地上传");
  await analyze(page);
  await expect(sampled(page)).toHaveCount(6);

  const scores: number[] = [];
  for (const name of ["real-camera.jpg", `${"AI-generated-unverified-".repeat(6)}.jpg`]) {
    await upload.setInputFiles({ name, mimeType: "image/jpeg", buffer: await readFile(PORTRAIT) });
    await expect(original.getByRole("heading", { name })).toBeVisible();
    await analyze(page);
    const record = JSON.parse((await download(page, "导出AI分析记录")).toString());
    expect(record).toMatchObject({ source: { label: "unknown", original: "" }, report: { count: 1 } });
    expect(record.frames).toHaveLength(1);
    scores.push(record.summary_score);
    await noOverflow(page);
  }
  expect(scores[0]).toBe(scores[1]);

  await page.getByLabel("检测模型").selectOption("face");
  await analyze(page);
  await expect(sampled(page)).toHaveCount(1);
});

test("检测到一半可以停，停了能重新来", async ({ page }) => {
  await openWithEngine(page, "/aigc");
  samples(GENERATED_CLIP);
  await pick(page, "stall-gen2-1087");
  await page.getByLabel("视频采样").selectOption("24");
  const started = page.waitForResponse(startsRun);
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await started;
  await page.getByRole("button", { name: "停止等待", exact: true }).click();
  await expect(page.getByText("已停止等待")).toBeVisible();
  await expect(page.getByRole("button", { name: "重新分析", exact: true })).toBeEnabled();
  await expect(conclusion(page)).toHaveAttribute("data-result-ready", "false");
});

test("不支持的文件、一次超过八个，当场拒绝", async ({ page }) => {
  await page.goto("/aigc");
  await page.getByLabel("上传AI分析文件").setInputFiles({ name: "content.txt", mimeType: "text/plain", buffer: Buffer.from("这不是视频") });
  await expect(page.getByRole("alert").filter({ hasText: "这里支持视频与图片" })).toBeVisible();
  await openTab(page, "批量任务");
  await page.getByLabel("批量上传分析文件").setInputFiles(Array.from({ length: 9 }, (_, i) => ({ name: `f${i}.mp4`, mimeType: "video/mp4", buffer: Buffer.from("video") })));
  await expect(page.getByRole("alert").filter({ hasText: "最多 8 项" })).toBeVisible();
  await expect(page.getByRole("region", { name: "队列" }).getByRole("article")).toHaveCount(0);
});

test("检测接口：不认识的模型、别的网站来的请求都拒绝", async ({ page, request }) => {
  const api = await openWithEngine(page, "/aigc", "engine");
  expect((await request.post(`${api}/aigc/frame?engine=unknown`, { data: "x" })).status()).toBe(422);
  expect((await request.post(`${api}/aigc/prepare`, { headers: { Origin: "https://untrusted.example" } })).status()).toBe(403);
});

test("检测接口：坏图片不给分数", async ({ page, request }) => {
  const api = await openWithEngine(page, "/aigc");
  expect((await request.post(`${api}/aigc/frame?engine=general`, { data: "bad-image" })).status()).toBe(422);
});

test("样本库：筛选、翻页、缩略图、列表视图", async ({ page }) => {
  await page.goto("/aigc");
  await openTab(page, "样本库");
  const library = page.getByRole("region", { name: "公开基准样本" });
  const cards = library.getByRole("article");
  await library.getByRole("button", { name: "全部样本" }).click();
  await expect(library).toContainText("141 份匹配样本");
  await expect(cards).toHaveCount(12);

  await library.getByLabel("筛选生成器").selectOption("Seedance 2.0");
  await expect(cards).toHaveCount(2);
  await cards.last().scrollIntoViewIfNeeded();
  await expect.poll(() => cards.locator("img").evaluateAll((images) => images.every((image) => (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await library.getByRole("button", { name: "清除筛选" }).click();
  await library.getByLabel("筛选样本集合").selectOption("2026 近期生成器");
  await expect(library).toContainText("22 份匹配样本");
  await library.getByRole("button", { name: "下一页样本" }).click();
  await expect(cards).toHaveCount(10);
  await library.getByRole("button", { name: "列表视图" }).click();
  await expect(library.getByRole("button", { name: "列表视图" })).toHaveAttribute("aria-pressed", "true");
  await expect(cards).toHaveCount(4); // 列表一页 18 份，第二页剩 4 份
  await library.getByLabel("筛选应用场景").selectOption("职场与访谈");
  await expect(cards).toHaveCount(2);
  await noOverflow(page);

  await library.getByRole("button", { name: "清除筛选" }).click();
  await library.getByLabel("筛选AI基准").selectOption("真实视频对照");
  await expect(library).toContainText("19 份匹配样本");
  await expect(library.getByRole("img", { name: "真实来源对照" })).toHaveCount(18);
  const first = cards.first().getByRole("button", { name: /^打开样本/ });
  const title = (await first.getAttribute("aria-label"))!.replace("打开样本 ", "");
  await first.click();
  await expect(page.getByRole("region", { name: "待检原件" }).getByRole("heading")).toHaveText(title);
});

test("批量检测两段视频，写下的复核意见刷新后还在", async ({ page }) => {
  await openWithEngine(page, "/aigc");
  samples(...SORA_CLIPS);
  await openTab(page, "样本库");
  const library = page.getByRole("region", { name: "公开基准样本" });
  await library.getByRole("button", { name: "全部样本" }).click();
  await library.getByLabel("筛选生成器").selectOption("Sora 2");
  await library.getByLabel("选择样本 Sora 2 / 01").check();
  await library.getByLabel("选择样本 Sora 2 / 02").check();
  await library.getByRole("button", { name: "加入队列（2）" }).click();
  await openTab(page, "批量任务");
  await page.getByRole("button", { name: "运行队列" }).click();
  await expect(page.getByRole("region", { name: "队列" }).locator("article[data-state=done]")).toHaveCount(2, { timeout: 60_000 });
  await page.getByRole("button", { name: "保存Sora 2 / 01复核记录" }).click();
  await expect(page.getByRole("status").filter({ hasText: "原件与检测结果已保存" })).toBeVisible();
  const batch = JSON.parse((await download(page, "导出批量结果")).toString());
  expect(batch.items).toEqual([1, 2].map((number) => expect.objectContaining({ title: `Sora 2 / 0${number}`, status: "done", result: expect.objectContaining({ complete: true }) })));

  const records = page.getByRole("region", { name: "服务端检测记录" });
  await openTab(page, "复核记录");
  await records.getByRole("button", { name: /gb-sora2-01\.mp4/ }).first().click();
  await records.getByText(/^人工复核与记录/).click();
  await records.getByLabel("复核人").fill("测试员");
  await records.getByLabel("复核决定").selectOption({ label: "需补充材料" });
  await records.getByLabel("复核意见").fill("先补发布页面的录屏");
  await records.getByRole("button", { name: "保存复核意见" }).click();
  await expect(records.getByRole("status").filter({ hasText: "已保存" })).toBeVisible();
  await page.reload();
  await openTab(page, "复核记录");
  await records.getByRole("button", { name: /gb-sora2-01\.mp4/ }).first().click();
  await records.getByText("人工复核与记录 （1 条）").click();
  await expect(records.getByRole("listitem")).toContainText("测试员 · 需补充材料");
  await expect(records.getByRole("listitem")).toContainText("先补发布页面的录屏");
  await noOverflow(page);
});

test("批量检测中途停下：做到一半的标成已停止，后面的留在队列里", async ({ page }) => {
  await openWithEngine(page, "/aigc");
  const files = samples("/aigc-benchmarks/stall-gen2-1087.webm", "/aigc-benchmarks/stall-gen2-1343.webm");
  await openTab(page, "批量任务");
  await page.getByLabel("批量上传分析文件").setInputFiles(files);
  await page.getByLabel("批量采样帧数").selectOption("24");
  const started = page.waitForResponse(startsRun);
  await page.getByRole("button", { name: "运行队列" }).click();
  await started;
  await page.getByRole("button", { name: "停止队列" }).click();
  const queue = page.getByRole("region", { name: "队列" });
  await expect(queue.locator("article[data-state=cancelled]")).toHaveCount(1);
  await expect(queue.locator("article[data-state=queued]")).toHaveCount(1);
});

test("旧版留在浏览器里的记录：能改、能对照，导出的表格不会变成公式", async ({ page }) => {
  const saved = [madeUp("旧记录一"), madeUp("旧记录二", Array(6).fill(.95))].map((result) => ({ id: result.id, result, status: "pending", note: "", updated: result.created }));
  await page.goto("/aigc");
  await page.evaluate((records) => localStorage.setItem("lexflow:aigc-review:v1", JSON.stringify(records)), saved);
  await openTab(page, "复核记录");
  await expect(page.getByRole("heading", { name: /^旧版复核记录/ })).toBeVisible();
  const records = page.getByRole("article");
  await expect(records).toHaveCount(2);
  await records.first().getByRole("button", { name: "复核", exact: true }).click();
  await page.getByLabel("编辑复核状态").selectOption("needs_source");
  await page.getByLabel("复核备注").fill("=2+2");
  await page.getByRole("button", { name: "保存复核", exact: true }).click();
  await page.getByLabel("对比旧记录一.mp4").check();
  await page.getByLabel("对比旧记录二.mp4").check();
  await expect(page.getByRole("region", { name: "结果对照" }).getByRole("heading")).toHaveText(["旧记录一.mp4", "旧记录二.mp4"]);
  expect((await download(page, "导出复核清单")).toString()).toContain("\"'=2+2\"");
  expect(await page.evaluate(() => localStorage.getItem("lexflow:aigc-review:v1"))).not.toContain("data:private"); // 画面不留在浏览器里

  await page.reload();
  await openTab(page, "复核记录");
  await expect(records).toHaveCount(2);
  await page.getByLabel("复核状态筛选").selectOption("needs_source");
  await expect(records).toHaveCount(1);
  await noOverflow(page);
});

test("浏览器里存坏的记录不会被覆盖", async ({ page }) => {
  await page.goto("/aigc");
  await page.evaluate(() => localStorage.setItem("lexflow:aigc-review:v1", "[{\"bad\":true}]"));
  await openTab(page, "复核记录");
  await expect(page.getByRole("alert").filter({ hasText: "不会覆盖" })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("lexflow:aigc-review:v1"))).toBe("[{\"bad\":true}]");
});
