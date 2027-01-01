import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P11_E2E !== "1", "仅在隔离验收库中测试跨案授权与撤销");
const style = ".top,.rail {visibility:hidden !important}";
type Sample = Awaited<ReturnType<typeof fixture>>;
const id = (sample: Sample) => Number(sample.root.split("/").pop());

async function update(request: APIRequestContext, sample: Sample, action: string, fields: object = {}) {
  const root = sample.root + "/dossier";
  const { revision } = await checked(await request.get(root));
  return checked(await request.post(`${root}/${action}`, { data: { revision, ...fields } }));
}

async function openPanel(page: Page, sample: Sample) {
  const panel = page.getByRole("region", { name: "案件记忆" });
  const transfer = panel.getByRole("region", { name: "跨案件排序学习" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  const confirm = (name: string) => page.getByRole("alertdialog").getByRole("button", { name, exact: true }).click();
  await page.goto(sample.path);
  await button(/^案件记忆/).click();
  await button("协同审查").click();
  await expect(transfer).toContainText(`本案 #${id(sample)}`);
  return { transfer, panel, button, confirm };
}

test("独立授权，撤销提供后接收保留，失效材料可撤销剩余授权", async ({ page, request }, info) => {
  test.setTimeout(90000);
  const sample = await fixture(request);
  const recipient = await fixture(request);
  try {
    await update(request, sample, "build");
    const { transfer, panel, button, confirm } = await openPanel(page, sample);
    await expect(button("允许提供特征")).toBeDisabled();
    await button("允许接收学习").click();
    await page.keyboard.press("Escape");
    await expect(transfer.getByLabel("来源案件编号")).toHaveCount(0);
    await panel.getByRole("region", { name: "本案排序学习" }).getByRole("checkbox").check();
    await button("开启本案学习").click();
    await button("允许提供特征").click();
    const recipients = transfer.getByLabel("接收案件编号");
    const days = transfer.getByLabel(/有效天数/);
    const apply = button("核对授权范围");
    for (const invalid of ["0", "1,2,2", "1,2,3,4,5,6,7,8,9", "-1", "2147483648", String(id(sample))]) {
      await recipients.fill(invalid);
      await expect(apply).toBeDisabled();
    }
    await recipients.fill(String(id(recipient)));
    for (const invalid of ["", "0", "1.5", "366", "1e2"]) {
      await days.fill(invalid);
      await expect(apply).toBeDisabled();
    }
    await days.fill("1");
    await apply.click();
    await expect(page.getByRole("alertdialog")).toContainText(`仅允许案件 ${id(recipient)}`);
    await expect(page.getByRole("alertdialog")).toContainText("自确认起 1 天有效");
    await confirm("确认授权");
    await expect(transfer).toContainText("提供特征 已授权 · 接收学习 关闭");
    await expect(transfer).toContainText(`仅限案件 ${id(recipient)}`);
    const oldExpiry = await transfer.locator("time").getAttribute("datetime");
    expect(Date.parse(oldExpiry!)).toBeGreaterThan(Date.now());
    await button("允许接收学习").click();
    await confirm("确认授权");
    await expect(transfer).toContainText("提供特征 已授权 · 接收学习 已授权");
    await expect(transfer.locator("time")).toHaveAttribute("datetime", oldExpiry!);
    await button("变更范围或续期").click();
    await expect(recipients).toHaveValue(String(id(recipient)));
    await days.fill("365");
    await transfer.screenshot({ style, path: info.outputPath("scope.png") });
    await apply.click();
    await expect(page.getByRole("alertdialog")).toContainText("依赖原授权的版本将失效");
    await confirm("确认授权");
    await expect(transfer.locator("time")).not.toHaveAttribute("datetime", oldExpiry!);
    const renewed = await checked(await request.get(sample.root + "/dossier"));
    expect(renewed.transfer).toMatchObject({ contribute: true, receive: true, recipients: [id(recipient)] });
    expect(Date.parse(renewed.transfer.expires_at) - Date.parse(oldExpiry!)).toBeGreaterThanOrEqual(364 * 86400000);
    await button("停止提供特征").click();
    await confirm("确认撤销");
    await expect(transfer).toContainText("提供特征 关闭 · 接收学习 已授权");
    await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
    await button("刷新记忆").click();
    await button("撤销全部跨案授权").click();
    await confirm("确认撤销");
    await expect(transfer).toHaveCount(0);
    await expect(button("重建案件记忆")).toBeVisible();
    const state = await checked(await request.get(sample.root + "/dossier"));
    expect(state.transfer).toMatchObject({ contribute: false, receive: false });
  } finally { await sample.cleanup(); await recipient.cleanup(); }
});

test("旧授权失效时不沿用原范围，可主动清除", async ({ page, request }) => {
  const sample = await fixture(request);
  try {
    await update(request, sample, "build");
    await update(request, sample, "learning/consent", { enabled: true, confirmed: true });
    // Emulate a migrated P11 grant. Only the first read is replaced, then use the real service.
    await page.route(`**${sample.root}/dossier`, async route => {
      const response = await route.fetch();
      const state = await response.json();
      state.transfer.expired = true;
      await route.fulfill({ response, json: state });
    }, { times: 1 });
    const { transfer, button, confirm } = await openPanel(page, sample);
    await expect(transfer).toContainText("原授权未限定接收范围");
    await button("允许提供特征").click();
    await expect(button("核对授权范围")).toBeDisabled();
    await button("取消编辑").click();
    await button("清除失效授权").click();
    await confirm("确认撤销");
    await expect(transfer).toContainText("提供特征 关闭");
  } finally { await sample.cleanup(); }
});

test("来源独立评测、手动晋级，授权撤销后回退基线并保留报告快照", async ({ page, request }, info) => {
  test.setTimeout(120000);
  const samples: Sample[] = [];
  try {
    for (const query of ["ZX101", "ZX102", "ZX103", "ZX104"]) {
      const sample = await fixture(request, [`${query}待确认。`, `${query}已签收。`]);
      samples.push(sample);
      await update(request, sample, "build");
      if (samples.length === 4) break;
      await update(request, sample, "learning/consent", { enabled: true, confirmed: true });
      const report = await update(request, sample, "agents", { mode: "local", query });
      expect(report.agent_reports[0].findings[0].refs[0].quote).toEqual(`${query}待确认。`);
      await update(request, sample, "learning/label", { report_index: 0, finding_index: 0, label: "reject" });
      await update(request, sample, "learning/label", { report_index: 0, finding_index: 1, label: "accept" });
    }
    const target = samples[3];
    const grant = { contribute: true, receive: false, confirmed: true, days: 7, recipients: [id(target)] };
    for (const donor of samples.slice(0, 3)) await update(request, donor, "transfer/consent", grant);
    const donors = samples.slice(0, 3).map(id);
    const { transfer, panel, button, confirm } = await openPanel(page, target);
    await button("允许接收学习").click();
    await confirm("确认授权");
    const source = transfer.getByLabel("来源案件编号");
    for (const invalid of ["1,2", "1,2,2", "1,2,3,4,5,6,7,8,9", "1,2,十", "1,2,2147483648", samples.map(id).join(",")]) {
      await source.fill(invalid);
      await expect(button("跨案训练并评测")).toBeDisabled();
    }
    await source.fill(donors.join("，"));
    await button("跨案训练并评测").click();
    await confirm("确认训练");
    await expect(transfer).toContainText("跨案 V1 · 待晋级");
    await expect(transfer).toContainText("跨案 100%");
    await expect(transfer).toContainText("3 个来源案");
    await expect(transfer).toContainText("最小变化为 +100 个百分点");
    await expect(transfer).not.toContainText("ZX101");
    await transfer.screenshot({ style, path: info.outputPath("candidate.png") });
    await button("晋级跨案 V1").click();
    await confirm("确认晋级");
    await expect(transfer).toContainText("跨案 V1 · 已晋级");
    const review = async () => {
      await panel.getByLabel("审查争点").fill("ZX104");
      await button("本地审查").click();
    };
    await review();
    await expect(panel.getByText("生成时排序 · 跨案 V1")).toBeVisible();
    await expect(panel.getByRole("article").first().locator("blockquote")).toHaveText("ZX104已签收。");
    await expect(panel.getByRole("article").first()).toContainText("基线第 2 组");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
    await update(request, samples[0], "transfer/consent", { contribute: false, receive: false, confirmed: true });
    await button("刷新记忆").click();
    await expect(transfer).toContainText("跨案 V1 · 已失效");
    await expect(transfer).not.toContainText("跨案 100%");
    await transfer.screenshot({ style, path: info.outputPath("invalid.png") });
    await review();
    await expect(panel.getByText("生成时排序 · 基线")).toBeVisible();
    await expect(panel.getByRole("article").first().locator("blockquote")).toHaveText("ZX104待确认。");
    await expect(panel.getByText("生成时排序 · 跨案 V1")).toHaveCount(1);
    await button("清除跨案版本").click();
    await confirm("确认清除版本");
    await expect(source).toHaveValue("");
    // The opposite preference already matches the baseline. A tie cannot be promoted.
    for (const sample of samples.slice(0, 3)) {
      await update(request, sample, "learning/label", { report_index: 0, finding_index: 0, label: "accept" });
      await update(request, sample, "learning/label", { report_index: 0, finding_index: 1, label: "reject" });
    }
    await update(request, samples[0], "transfer/consent", grant);
    await source.fill(donors.join(" "));
    await button("跨案训练并评测").click();
    await confirm("确认训练");
    await expect(transfer).toContainText("跨案 V2 · 未达标");
    await expect(transfer).toContainText("基线 100%");
    await expect(transfer).toContainText("跨案 100%");
    await expect(button("晋级跨案 V2")).toHaveCount(0);
    await transfer.screenshot({ style, path: info.outputPath("gate.png") });
    await button("停止接收学习").click();
    await confirm("确认撤销");
    await expect(transfer).toContainText("提供特征 关闭 · 接收学习 关闭");
  } finally {
    for (const sample of samples.reverse()) await sample.cleanup();
  }
});
