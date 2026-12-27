import { existsSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

/**
 * 打开要用本机模型的页面，返回后端检测接口的地址。
 * 页面一打开就会问引擎状态，照后端的回答判断：没开引擎、没装权重就跳过，并写明缺什么。
 * 只测接口怎么拒绝请求的，不需要权重，need 传 "engine"。
 */
export async function openWithEngine(page: Page, route: "/aigc" | "/vision", need: "engine" | "weights" = "weights") {
  const asking = page.waitForResponse((answer) => /\/vision\/(aigc\/)?status$/.test(answer.url()));
  await page.goto(route);
  const answer = await asking;
  test.skip(answer.status() === 503, "后端没开本机视觉引擎，要设 LEXFLOW_LOCAL_VISION=true");
  expect(answer.status()).toBe(200);
  const { models, engines } = await answer.json();
  const missing = (models ?? engines).filter((one: { bytes: number }) => !one.bytes).map((one: { name: string }) => one.name);
  test.skip(need === "weights" && missing.length > 0, `没装模型权重：${missing.join("、")}`);
  return answer.url().replace(/\/(aigc\/)?status$/, "");
}

/** 内置视频和录音不在仓库里，一份都没有就跳过。只缺其中几份是装坏了，照样算失败。返回它们在硬盘上的位置。 */
export function samples(...urls: string[]) {
  const files = urls.map((url) => path.resolve(`public${url}`));
  const missing = urls.filter((_, index) => !existsSync(files[index]));
  test.skip(missing.length === urls.length, `没装内置样例：${urls[0]}${urls.length > 1 ? ` 等 ${urls.length} 份` : ""}`);
  expect(missing, "这些内置样例缺了").toEqual([]);
  return files;
}

/** 页面不能比屏幕宽。 */
export function noOverflow(page: Page) {
  return expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBe(true);
}
