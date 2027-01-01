import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P8_E2E !== "1", "仅在隔离验收库上创建和清理案件记忆演练材料");

test("按案建记忆、核对交付差异、回查脱敏引文、重开问答与清除", async ({ page, request }) => {
  const sample = await fixture(request);
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  const panel = page.getByRole("region", { name: "案件记忆" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  const open = async () => button(/^案件记忆/).click();
  const question = "补充协议约定的交付日期";
  try {
    await page.goto(sample.path);
    await open();
    await button("建立案件记忆").click();
    await expect(panel.getByText("2 份材料")).toBeVisible();
    await panel.getByLabel("本案问题").fill(question);
    await button("查本案").click();
    await expect(panel.getByText(question, { exact: true })).toBeVisible();
    await button("查看上下文").first().click();
    await expect(panel.getByText("脱敏副本上下文")).toBeVisible();
    await expect(panel).toContainText("补充协议");
    await expect(panel.locator("mark")).toHaveText(/2026年4月15日/);
    await button("相关主体").click();
    await panel.getByText(/^甲方 · 1 段/).click();
    await button("查看片段 #1").click();
    await expect(panel.getByText("脱敏副本上下文")).toBeVisible();
    await button("时间线").click();
    await panel.getByLabel("筛选时间线").fill("交付");
    await expect(panel).toContainText("2026-03-10");
    await expect(panel).toContainText("2026-04-15");
    await button(/^差异核对/).click();
    await panel.getByLabel("差异 1 核对结果").selectOption("reviewed");
    await panel.getByLabel("差异 1 核对说明").fill("已比对两份约定，请另核生效条件。");
    await button("保存核对").first().click();
    await expect(panel.getByText("已保存核对结果。")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
    await page.reload();
    await open();
    await expect(panel.getByText(question, { exact: true })).toBeVisible();
    await button(/^差异核对/).click();
    await expect(panel.getByLabel("差异 1 核对说明")).toHaveValue("已比对两份约定，请另核生效条件。");
    await button("清除记忆").click();
    await page.getByRole("button", { name: "保留记忆" }).click();
    await expect(button("清除记忆")).toBeVisible();
    await button("清除记忆").click();
    await page.getByRole("button", { name: "确认清除记忆" }).click();
    await expect(button("建立案件记忆")).toBeVisible();
    const after = await checked(await request.get(sample.root + "/dossier"));
    expect(after.status).toBe("empty");
    expect(after.turns).toEqual([]);
    expect((await checked(await request.get(sample.root + "/workspace"))).documents).toHaveLength(2);
    expect(errors).toEqual([]);
  } finally { await sample.cleanup(); }
});

test("脱敏授权撤回后，刷新记忆隐藏旧引文和问答", async ({ page, request }) => {
  const sample = await fixture(request);
  const panel = page.getByRole("region", { name: "案件记忆" });
  try {
    await page.goto(sample.path);
    await panel.getByRole("button", { name: /^案件记忆/ }).click();
    await panel.getByRole("button", { name: "建立案件记忆" }).click();
    await panel.getByLabel("本案问题").fill("交付日期");
    await panel.getByRole("button", { name: "查本案" }).click();
    await expect(panel.getByText("交付日期", { exact: true })).toBeVisible();
    await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
    await panel.getByRole("button", { name: "刷新记忆" }).click();
    await expect(panel.getByRole("button", { name: "重建案件记忆" })).toBeVisible();
    await expect(panel).not.toContainText("2026年4月15日");
    await expect(panel.getByText("交付日期", { exact: true })).toHaveCount(0);
    await expect(panel.getByLabel("本案问题")).toHaveCount(0);
  } finally { await sample.cleanup(); }
});
