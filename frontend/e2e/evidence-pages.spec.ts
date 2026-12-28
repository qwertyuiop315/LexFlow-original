import { expect, test, type Page } from "@playwright/test";

const pages = [
  ["/ai-origin", "AI 生成来源分析"],
  ["/software-comparison", "软件作品技术比较"],
  ["/counsel", "律师建议与初稿"],
] as const;

function noOverflow(page: Page) {
  return expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBe(true);
}

test("three evidence pages open from the workspace and fit the viewport", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  for (const [path, title] of pages) {
    const menu = page.getByRole("button", { name: /^(打开导航|打开菜单|导航菜单)/ });
    await expect(page.getByRole("banner")).toBeVisible(); // 顶栏画出来以后，才看得出有没有菜单按钮
    if (path !== "/counsel") await page.locator(`main a[href="${path}"]`).first().click();
    else if (await menu.isVisible()) { await menu.click(); await page.locator(`a[href="${path}"]:visible`).first().click(); }
    else await page.locator(`header a[href="${path}"]`).first().click();
    await expect(page).toHaveURL(new RegExp(path));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    await noOverflow(page);
    if (path !== "/counsel") await page.goto("/");
  }
  expect(errors).toEqual([]);
});

test("the top bar fits narrow desktop widths", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop-chromium", "只有桌面布局显示顶栏标签");
  for (const width of [1081, 1110, 1111, 1220, 1221, 1360, 1361]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/counsel");
    await expect.poll(() => page.locator("header").first().evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  }
});

test("counsel turns a brief into advice, a draft and a Word file", async ({ page }) => {
  await page.goto("/counsel");
  await page.getByLabel("选择案件").selectOption({ index: 1 });
  await page.getByLabel("委托方", { exact: true }).fill("李某");
  await page.getByLabel("相对方").fill("刘某");
  await page.getByLabel("事实陈述").fill("李某发布图片，刘某在文章中使用该图片。");
  await page.getByLabel("委托目标或具体请求").fill("停止使用并赔偿损失。");
  await page.getByRole("button", { name: "生成律师建议" }).click();
  await page.getByRole("button", { name: /^确认方向并起草/ }).click();
  await expect(page.getByLabel("初稿正文")).toHaveValue(/李某/);
  await noOverflow(page);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "检查并导出 Word" }).click();
  expect(await (await download).failure()).toBeNull();
});
