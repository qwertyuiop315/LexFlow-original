import { test, expect } from "@playwright/test";

test.skip(process.env.LEXFLOW_P20_E2E !== "1", "仅限隔离库");
test("独立空间、资料复核、提示词、勾选历史与本地导出", async ({
  page,
}, info) => {
  await page.goto("/counsel/studio");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.getByPlaceholder("新工作空间名称").fill("交付复核");
  await button("新建空间").click();
  await expect(button("删除空间")).toBeVisible();
  await page
    .getByLabel("导入资料")
    .setInputFiles({
      name: "记录.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("合同约定分期交付。"),
    });
  await expect(page.getByPlaceholder("资料标题")).toHaveValue("记录.txt");
  await page.getByLabel("资料用途").selectOption("本案材料");
  await page.getByLabel(/已获授权并复核/).check();
  await button("保存资料").click();
  await page.getByLabel(/记录.txt/).check();
  await page.screenshot({
    path: info.outputPath("studio.png"),
    fullPage: true,
  });
  await button("模板与提示词").click();
  if (!(await page.getByPlaceholder(/如，先列/).isVisible()))
    await page.getByText("分层提示词与写作风格").click();
  await page.getByPlaceholder(/如，先列/).fill("列明待核事项。");
  await button("保存提示词").click();
  await button("起草与导出").click();
  await page.getByPlaceholder("本次任务与提示词").fill("交付复核摘要");
  await page.getByLabel(/保存本次任务/).check();
  await button("预览上下文").click();
  const plan = page.locator("pre:visible");
  await expect(plan).toContainText("分期交付");
  await expect(plan).toContainText("列明待核事项");
  await page.getByLabel(/已核对用途/).check();
  await button("本地整理").click();
  await expect(page.getByLabel("正文编辑")).toHaveValue(/分期交付/);
  const dl = page.waitForEvent("download");
  await button("导出 Word").click();
  expect((await dl).suggestedFilename()).toMatch(/docx$/);
  await page.getByLabel("正文编辑").fill("仍需核对交付时间。");
  await button("学习我的修改").click();
  await button("带入本次原稿和修改稿").click();
  await expect(page.getByLabel("脱敏修改稿")).toHaveValue("仍需核对交付时间。");
  await page.reload();
  await page.getByLabel("切换空间").selectOption({ label: "交付复核" });
  await expect(page.getByLabel(/记录.txt/)).not.toBeChecked();
  await expect(page.getByText(/工作空间 · 交付复核摘要/)).toHaveCount(0);
  await page.getByLabel("查看历史数据").check();
  await expect(page.getByLabel(/工作空间 · 交付复核摘要/)).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    ),
  ).toBeLessThanOrEqual(1);
});

test("律师导入、修改、设为默认并导出无正文的固定表单", async ({
  page,
}, info) => {
  await page.goto("/counsel/studio");
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("模板与提示词");
  await click("新建或导入模板");
  await page
    .getByLabel(/导入模板（Word/)
    .setInputFiles({
      name: "交接单.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("接收材料 {{材料名称}}"),
    });
  await expect(page.getByLabel("模板名称")).toHaveValue("交接单");
  await click("保存模板");
  await click("编辑模板");
  await page.getByLabel("模板正文").fill("已接收 {{材料名称}}");
  await click("保存模板");
  await click("设为默认");
  await expect(
    page.getByText("已设为默认模板。", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await click("起草与导出");
  await page.getByLabel("材料名称").fill("合同");
  await page.getByText("查看套用效果").click();
  await expect(page.locator("pre:visible")).toContainText("已接收 合同");
  await page.screenshot({
    path: info.outputPath("template.png"),
    fullPage: true,
  });
  const dl = page.waitForEvent("download");
  await click("导出 Word");
  expect((await dl).suggestedFilename()).toBe("交接单.docx");
});
