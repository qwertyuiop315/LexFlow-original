import { test, expect } from "@playwright/test";

test.skip(process.env.LEXFLOW_P21_E2E !== "1", "仅限隔离库");
test("长文检索跨段命中，回查原文和完整纳入上限", async ({ page }, info) => {
  await page.goto("/counsel/studio");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const evidence = "补充协议另行约定，支付１０万元。";
  const raw =
    "📄日常往来。".repeat(6500) + evidence + "材料附件。".repeat(4200);
  await page.getByLabel("导入资料").setInputFiles({
    name: "长文演练.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(raw),
  });
  await expect(page.getByPlaceholder("资料标题")).toHaveValue("长文演练.txt");
  await page.getByLabel(/已获授权并复核/).check();
  await button("保存资料").click();
  await page.getByLabel(/长文演练.txt/).check();
  await button("起草与导出").click();
  await page
    .getByPlaceholder("本次任务与提示词")
    .fill("请核对补充合同是否约定付款100000元");
  await page.getByLabel("取材方式", { exact: true }).selectOption("hybrid");
  await page.getByLabel("资料预算", { exact: true }).selectOption("12000");
  await button("预览上下文").click();
  await expect(page.locator("pre:visible")).toContainText(evidence);
  await page.locator("summary").filter({ hasText: "长文演练.txt" }).click();
  await page
    .getByRole("button", { name: /日期或金额同值/ })
    .first()
    .click();
  await expect(page.locator("mark:visible")).toContainText(evidence);
  await page.getByLabel("在本份原文中查找").fill("支付１０万元");
  await button("下一处").click();
  await expect(page.locator("mark:visible")).toHaveText("支付１０万元");
  await page.screenshot({
    path: info.outputPath("retrieval.png"),
    fullPage: true,
  });
  await page.getByLabel("取材方式", { exact: true }).selectOption("full");
  await expect(page.getByLabel(/已核对用途/)).toHaveCount(0);
  await button("预览上下文").click();
  await expect(
    page.getByRole("alert").filter({ hasText: "超过当前" }),
  ).toContainText("超过当前");
  await page.getByLabel("取材方式", { exact: true }).selectOption("head");
  await button("预览上下文").click();
  await expect(page.locator("pre:visible")).toContainText("日常往来");
  await expect(page.locator("pre:visible")).not.toContainText(evidence);
});
