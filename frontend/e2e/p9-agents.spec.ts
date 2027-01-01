import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

// Disposable backend only. Never configure live model credentials in the test database.
test.skip(process.env.LEXFLOW_P9_E2E !== "1", "仅在未配置模型的隔离库中验证协同审查");

test("协同审查按争点对照引文，重开可回查，保存差异核对后清除旧报告", async ({ page, request }, info) => {
  const sample = await fixture(request);
  const panel = page.getByRole("region", { name: "案件记忆" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  const question = "合同约定的交付日期是否变更？";
  try {
    await page.goto(sample.path);
    await button(/^案件记忆/).click();
    await button("建立案件记忆").click();
    await button("协同审查").click();
    await panel.getByLabel("审查争点").fill(question);
    const submitted = page.waitForRequest(req => req.url().endsWith("/dossier/agents"));
    await button("本地审查").click();
    expect((await submitted).postDataJSON()).toMatchObject({ mode: "local", query: question });
    await expect(panel.getByText(question, { exact: true })).toBeVisible();
    const pair = panel.getByRole("article").filter({ hasText: "差异对照" }).first();
    await expect(pair).toContainText("2026年3月10日");
    await expect(pair).toContainText("2026年4月15日");
    await panel.getByText("查看审查过程").click();
    await expect(panel.getByText("反证检索", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
    await panel.screenshot({ path: info.outputPath("review.png") });
    await page.reload();
    await button(/^案件记忆/).click();
    await button("协同审查").click();
    await pair.getByRole("button", { name: "查看上下文" }).first().click();
    await expect(pair.locator("mark")).toHaveText(/2026年/);
    await panel.screenshot({ path: info.outputPath("quotes.png") });
    await button(/^差异核对/).click();
    await expect(panel).toContainText("保存核对将清除");
    await panel.getByLabel("差异 1 核对结果").selectOption("distinct");
    await button("保存核对").first().click();
    await expect(panel.getByText("已保存核对结果。")).toBeVisible();
    await button("协同审查").click();
    await expect(panel).toContainText("尚无报告");
    await expect(panel.locator("blockquote")).toHaveCount(0);
  } finally { await sample.cleanup(); }
});

test("模型按问题单次授权，无依据时不调用，撤回后隐藏报告", async ({ page, request }, info) => {
  const sample = await fixture(request);
  const panel = page.getByRole("region", { name: "案件记忆" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  const consent = panel.getByLabel("本次允许模型复核");
  const query = panel.getByLabel("审查争点");
  try {
    await page.goto(sample.path);
    await button(/^案件记忆/).click();
    await button("建立案件记忆").click();
    await button("协同审查").click();
    await expect(consent).not.toBeChecked();
    await query.fill("交付日期");
    await consent.check();
    await expect(panel).toContainText("24 条脱敏引文");
    await query.fill("未找到的银行账号-A91842");
    await expect(consent).not.toBeChecked();
    await consent.check();
    await button("发送并审查").click();
    await expect(panel).toContainText("未调用模型");
    await expect(consent).not.toBeChecked();
    await panel.screenshot({ path: info.outputPath("empty.png") });
    await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
    await button("刷新记忆").click();
    await expect(button("重建案件记忆")).toBeVisible();
    await expect(panel).not.toContainText("A91842");
  } finally { await sample.cleanup(); }
});

test("审查响应在另一窗口清除记忆后送达，不显示旧报告", async ({ page, request }) => {
  const sample = await fixture(request);
  const panel = page.getByRole("region", { name: "案件记忆" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  try {
    await page.goto(sample.path);
    await button(/^案件记忆/).click();
    await button("建立案件记忆").click();
    await button("协同审查").click();
    await page.route("**/dossier/agents", async route => {
      const response = await route.fetch();
      const report = await checked(response);
      expect(report.agent_reports).toHaveLength(1);
      await checked(await request.post(sample.root + "/dossier/clear", { data: { revision: report.revision } }));
      await route.fulfill({ response });
    });
    await panel.getByLabel("审查争点").fill("交付日期");
    await button("本地审查").click();
    await expect(button("建立案件记忆")).toBeVisible();
    await expect(panel.locator("blockquote")).toHaveCount(0);
  } finally { await sample.cleanup(); }
});
