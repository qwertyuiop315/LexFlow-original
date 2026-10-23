import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { evidenceReport, exportableResult, reportMarkdown, type Result } from "../lib/aigc-analysis";

test("report is label-independent, distinguishes disagreement and incomplete records", async ({}, info) => {
  test.skip(info.project.name !== "chromium");
  const base: Result = {
    id: "contract-test", engine: "general", complete: true, created: "2026-09-09T00:00:00Z",
    source: { id: "x", kind: "video", title: "test.mp4", label: "fake", repository: "本地上传", path: "blob:private", original: "blob:private",
      sha256: "", preview_sha256: "", revision: "", source: "", engine: "general", license: "使用者提供", category: "待检测" },
    sha256: "a".repeat(64), duration: 6,
    model: { id: "general", name: "pinned-model", sha256: "b".repeat(64), license: "MIT", revision: "fixed", scope: "visual", source: "" },
    sampling: { requested: 6, strategy: "uniform_midpoints", preview_sha256: "c".repeat(64), preview_is_derived: true },
    frames: [1, .9, .8, .4, .1, 0].map((score, i) => ({ synthetic_score: score, processing_ms: 12, frame_sha256: "d".repeat(64),
      model_sha256: "b".repeat(64), interpretation: "uncalibrated_model_score_not_authenticity_probability", band: "", engine: "general", time: i + .5, thumbnail: "data:private" })),
  };
  expect(evidenceReport(base)).toEqual(evidenceReport({ ...base, source: { ...base.source, label: "real" } }));
  expect(evidenceReport(base).title).toBe("片段信号存在分歧");
  expect(evidenceReport({ ...base, complete: false }).band).toBe("pending");
  expect(evidenceReport({ ...base, frames: base.frames.map((f) => ({ ...f, synthetic_score: .1 })) }).title).toBe("未检出稳定合成信号");
  expect(evidenceReport({ ...base, frames: base.frames.map((f) => ({ ...f, synthetic_score: .95 })) }).high).toBe(6);
  expect(reportMarkdown(base)).toContain(base.model.sha256);
  const exported = exportableResult(base);
  expect(exported.source.original).toBe("");
  expect(exported.frames.every((f) => !("thumbnail" in f))).toBe(true);
});

test("V2 workspace, actual inference, report export and evidence navigation", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/aigc");
  await expect(page.locator(".forensic-studio")).toHaveAttribute("data-workspace-version", "2");
  await expect(page.getByText("2026.09 · 检验工作台 V2", { exact: true })).toBeVisible();
  await expect(page.locator(".forensic-studio")).toHaveAttribute("data-engine-ready", "true");
  await page.getByLabel("视频采样").selectOption("6");
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
  await expect(page.locator(".forensic-evidence-metrics")).not.toContainText("%");
  const rawDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出AI分析记录", exact: true }).click();
  const result = JSON.parse(await readFile((await (await rawDownload).path())!, "utf8"));
  expect(result.sampling.decoder).toBe("opencv-original-v1");
  expect(result.sampling.preview_sha256).toBe(result.sha256);
  expect(result.sampling.preview_is_derived).toBe(false);
  const split = JSON.parse(await readFile("../artifacts/aigc-revision/split.json", "utf8"));
  const group = split.rows.find((r: { id: string }) => r.id === result.source.id).split;
  const reference = JSON.parse(await readFile(`../artifacts/aigc-revision/siglip-${group}-original.json`, "utf8"));
  const expected = reference.results.find((r: { id: string }) => r.id === result.source.id);
  result.frames.forEach((frame: { synthetic_score: number }, i: number) => expect(Math.abs(frame.synthetic_score - expected.scores[i])).toBeLessThan(0.000002));
  await page.locator(".forensic-peak").click();
  await expect(page.locator(".forensic-selected-frame")).toBeVisible();
  await expect(page.locator(".forensic-frame-readout")).toContainText("模型分数");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载检验报告", exact: true }).click();
  const markdown = await readFile((await (await download).path())!, "utf8");
  expect(markdown).toContain("SigLIP");
  expect(markdown).toContain("原件 SHA-256");
  expect(markdown).toContain("未检测音频");
  expect(markdown).toContain("来源记录（不参与推理）");
  await page.getByRole("button", { name: "原始画面", exact: true }).click();
  await expect(page.getByLabel("AI分析视频", { exact: true })).toBeVisible();
  await page.evaluate(() => { document.documentElement.style.scrollBehavior = "auto"; window.scrollTo({ top: 0, behavior: "instant" }); });
  await page.screenshot({ path: `../artifacts/aigc-revision/after-${info.project.name}.png`, fullPage: false, animations: "disabled" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
  const overlap = await page.locator(".forensic-workspace").evaluate((el) => {
    const boxes = Array.from(el.children).map((child) => child.getBoundingClientRect());
    return boxes.some((a, i) => boxes.some((b, j) => i < j && Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
      && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
  });
  expect(overlap).toBe(false);
  await page.getByLabel("搜索检验素材", { exact: true }).fill("gb-real-10");
  await expect(page.locator(".forensic-source-list > button")).toHaveCount(1);
  await page.locator(".forensic-source-list > button").click();
  await expect(page.locator(".aigc-reference > strong")).toHaveText("真实来源对照");
  if (info.project.name === "chromium") {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto("/aigc");
    await expect(page.getByRole("button", { name: "分析 AI 线索", exact: true })).toBeInViewport({ ratio: 1 });
    await page.screenshot({ path: "../artifacts/aigc-revision/wide-desktop.png", fullPage: false, animations: "disabled" });
  }
  expect(errors).toEqual([]);
});

test("uploaded image names do not affect scores, long filenames fit", async ({ page }, info) => {
  test.skip(info.project.name !== "chromium");
  const buffer = await readFile(path.resolve("public/aigc-benchmarks/hidf-c01276_c01230.jpg"));
  await page.goto("/aigc");
  const scores: number[] = [];
  for (const name of ["real-camera.jpg", `${"AI-generated-unverified-".repeat(6)}.jpg`]) {
    await page.getByLabel("上传AI分析文件").setInputFiles({ name, buffer, mimeType: "image/jpeg" });
    await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
    await expect(page.locator(".aigc-verdict > span")).toHaveText("MODEL OUTPUT");
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "导出AI分析记录", exact: true }).click();
    const result = JSON.parse(await readFile((await (await download).path())!, "utf8"));
    scores.push(result.summary_score);
    expect(result.source.label).toBe("unknown");
    expect(result.frames).toHaveLength(1);
    expect(result.report.count).toBe(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2)).toBe(false);
  }
  expect(scores[0]).toBe(scores[1]);
});
