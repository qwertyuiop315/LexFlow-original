import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import { expect, test } from "@playwright/test";
import { scan } from "./qr";

/**
 * 真的手机应用和真的工作台对着走一遍，中间没有替身。
 *
 * 用 bash android/scripts/desk_check.sh 来跑，它会装好应用，再写明手机连得到的后端地址。
 */
const server = process.env.LEXFLOW_PHONE_SERVER;
const APP = "com.lexflow.pocket";
const REPORTS = `/sdcard/Android/media/${APP}/report`;

const adb = async (...command: string[]) => (await promisify(execFile)("adb", command)).stdout;
const report = (name: string) => adb("shell", `cat ${REPORTS}/${name} 2>/dev/null || true`);

test("手机上的一件事连同原文件交过来，复核完送回去，两边都删干净", async ({ page, request }, info) => {
  test.skip(!server, "要连着手机或模拟器才跑");
  test.setTimeout(20 * 60_000);

  await page.goto("/handoff");
  await page.getByLabel("手机会连到这个地址").fill(server!);
  const pairing = await scan(page);
  await adb("shell", `mkdir -p ${REPORTS}; rm -f ${REPORTS}/handoff-*`);
  let said = "";
  const phone = spawn("adb", ["shell", `am instrument -w -e class ${APP}.HandoffOnPhoneTest -e pairing '${pairing}' -e additionalTestOutputDir ${REPORTS} ${APP}.test/${APP}.PhoneRunner`]);
  phone.stdout.on("data", (text) => { said += text; });
  // 手机那边没走通时，把它说的话打印出来，不然只看得到这边在干等。
  const finished = new Promise<string>((resolve) => { phone.on("close", () => { if (!said.includes("OK (1 test)")) console.log(said); resolve(said); }); });

  // 两边屏幕上的四位数要一样。
  await expect(page.getByRole("button", { name: "一样，打开材料" })).toBeVisible({ timeout: 8 * 60_000 });
  const shown = (await page.locator(".hf-code .sr-only").innerText()).replaceAll(" ", "");
  await expect.poll(() => report("handoff-code.txt"), { timeout: 120_000 }).toBe(shown);
  await page.screenshot({ path: info.outputPath("desk-1-code.png") });
  await page.getByRole("button", { name: "一样，打开材料" }).click();

  // 原文件传完、指纹对得上，才能复核。
  const material = page.getByRole("article").filter({ has: page.getByRole("region", { name: "手机初查" }) }).first();
  await expect(material.getByRole("region", { name: "手机初查" })).toContainText("写明是 AI 生成");
  const desk = material.getByRole("region", { name: "工作台复核" });
  await desk.getByRole("button", { name: "用工作台复核" }).click({ timeout: 120_000 });
  await page.getByRole("alertdialog").getByRole("button", { name: "存进来，开始复核" }).click();
  await expect(desk.getByLabel("复核结论")).toHaveValue("declared", { timeout: 180_000 });
  await desk.getByRole("checkbox", { name: /写进意见：文件里写明是 AI 生成/ }).check(); // 一张都不勾，复核结论就不送
  await page.screenshot({ path: info.outputPath("desk-2-reviewed.png"), fullPage: true });

  await page.getByLabel("想说的话").fill("文件里写明了是 AI 生成。先把发布页面录屏存好，再给平台发通知。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 1 次了" })).toBeVisible();

  // 手机收到意见以后点结束，这边跟着清掉，服务器上什么都不剩。
  expect(await finished).toContain("OK (1 test)");
  await expect(page.getByRole("heading", { name: "这次移交已经结束" })).toBeVisible({ timeout: 60_000 });
  const session = /[?&]i=([^&]+)/.exec(pairing)![1];
  expect((await request.get(`${server!.replace("10.0.2.2", "127.0.0.1")}/pocket/handoffs/${session}`)).status()).toBe(404);
});
