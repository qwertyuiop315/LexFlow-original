import { expect, test, type Page } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P10_E2E !== "1", "仅在隔离验收库上创建和清理学习样本");
// Exclude fixed app navigation from the panel-only screenshots.
const style = ".top,.rail {visibility:hidden !important}";
const ids = ["ZX101", "ZX102", "ZX103", "ZX104"];
const materials: [string, string] = [ids.map(id => `${id}待确认。`).join(""), ids.map(id => `${id}已签收。`).join("")];

async function openLearning(page: Page, path: string) {
  const panel = page.getByRole("region", { name: "案件记忆" });
  const controls = panel.getByRole("region", { name: "本案排序学习" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name, exact: typeof name === "string" });
  const confirm = (name: string) => page.getByRole("alertdialog").getByRole("button", { name }).click();
  const review = async (id: string) => {
    await panel.getByLabel("审查争点").fill(id);
    await button("本地审查").click();
    await expect(panel.locator("summary").filter({ hasText: id }).first()).toBeVisible();
  };
  await page.goto(path);
  await button(/^案件记忆/).click();
  await button("建立案件记忆").click();
  await button("协同审查").click();
  await expect(button("开启本案学习")).toBeDisabled();
  await controls.getByRole("checkbox").check();
  await expect(panel.getByLabel("本次允许模型复核")).not.toBeChecked();
  await button("开启本案学习").click();
  await expect(button("本地训练并评测")).toBeDisabled();
  return { panel, controls, button, confirm, review };
}

test("引文采纳与驳回生成偏好对，本地训练评测、晋级、回滚并撤回授权", async ({ page, request }, info) => {
  test.setTimeout(90000);
  const sample = await fixture(request, materials);
  try {
    const { panel, controls, button, confirm, review } = await openLearning(page, sample.path);
    for (const id of ids.slice(0, 3)) {
      await review(id);
      const group = panel.getByRole("article");
      await expect(group.first().locator("blockquote")).toHaveText(`${id}待确认。`);
      await group.first().getByRole("button", { name: "驳回" }).click();
      await expect(group.first().getByRole("button", { name: "驳回" })).toHaveAttribute("aria-pressed", "true");
      await group.nth(1).getByRole("button", { name: "采纳" }).click();
      await expect(group.nth(1).getByRole("button", { name: "采纳" })).toHaveAttribute("aria-pressed", "true");
    }
    await expect(controls).toContainText("偏好对 3");
    await button("本地训练并评测").click();
    await expect(button("晋级 V1")).toBeVisible();
    await expect(controls).toContainText("当前排序 · 基线");
    await expect(controls).toContainText("候选 100%");
    await controls.screenshot({ style, path: info.outputPath("candidate.png") });
    await button("晋级 V1").click();
    const dialog = page.getByRole("alertdialog");
    await expect(dialog).toHaveCSS("animation-name", "none");
    await confirm("确认切换");
    await expect(dialog).toHaveCount(0);
    await expect(controls).toContainText("当前排序 · V1");
    await review(ids[3]);
    await expect(panel.getByRole("article").first().locator("blockquote")).toHaveText("ZX104已签收。");
    await expect(panel.getByRole("article").first()).toContainText("基线第 2 组");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
    await panel.getByText("ZX104", { exact: true }).locator("..").screenshot({ style, path: info.outputPath("ranking.png") });
    await page.reload();
    await button(/^案件记忆/).click();
    await button("协同审查").click();
    await expect(controls).toContainText("当前排序 · V1");
    await button("回滚至基线").click();
    await confirm("确认切换");
    await expect(controls).toContainText("当前排序 · 基线");
    await button("回滚至 V1").click();
    await confirm("确认切换");
    await expect(controls).toContainText("当前排序 · V1");
    await button("本地训练并评测").click();
    await expect(controls).toContainText("V2 · 未达标");
    await expect(button("晋级 V2")).toHaveCount(0);
    await controls.screenshot({ style, path: info.outputPath("gate.png") });
    await button("撤回授权并清除学习记录").click();
    await confirm("确认撤回");
    await expect(button("开启本案学习")).toBeDisabled();
    await expect(panel.getByRole("button", {name: "采纳"})).toHaveCount(0);
    const state = await checked(await request.get(sample.root + "/dossier"));
    expect(state.learning).toMatchObject({ enabled: false, versions: [], positive: 0, negative: 0, active: 0 });
  } finally { await sample.cleanup(); }
});

test("可纠正、删除标签，材料撤回后仍可关闭学习", async ({ page, request }, info) => {
  const sample = await fixture(request);
  try {
    const { panel, controls, button, confirm, review } = await openLearning(page, sample.path);
    await review("交付日期");
    await expect(panel.getByRole("article").first()).toContainText("优先复核 · 差异待核对");
    await panel.getByRole("article").first().screenshot({ style, path: info.outputPath("priority.png") });
    await button("纠正").first().click();
    await expect(controls).toContainText("困难样本 1");
    await expect(controls).toContainText("负例 1");
    await button("删除标签").click();
    await expect(controls).toContainText("困难样本 0");
    await button("采纳").first().click();
    await expect(controls).toContainText("正例 1");
    await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
    await button("刷新记忆").click();
    await expect(panel.locator("blockquote")).toHaveCount(0);
    await expect(controls).toContainText("学习已停用");
    await button("撤回授权并清除学习记录").click();
    await confirm("确认撤回");
    await expect(controls).toHaveCount(0);
    await expect(button("重建案件记忆")).toBeVisible();
  } finally { await sample.cleanup(); }
});

test("历史标签可单独删除，另一窗口撤回后不恢复延迟提交的标注", async ({ page, request }) => {
  const sample = await fixture(request, materials);
  try {
    const { controls, button, confirm, review } = await openLearning(page, sample.path);
    await review(ids[0]);
    await button("采纳").first().click();
    await expect(controls).toContainText("正例 1");
    for (const id of ["缺失1", "缺失2", "缺失3", "缺失4", ids[1]]) await review(id);
    await controls.getByText("已移出报告列表的标签（1）").click();
    await button("删除历史标签").click();
    await confirm("确认删除");
    await expect(controls).toContainText("正例 0");
    await page.route("**/dossier/learning/label", async route => {
      const response = await route.fetch();
      const state = await checked(response);
      expect(state.learning.positive).toEqual(1);
      await checked(await request.post(sample.root + "/dossier/learning/consent", { data: { revision: state.revision, enabled: false, confirmed: true } }));
      await route.fulfill({ response });
    });
    await button("采纳").first().click();
    await expect(button("开启本案学习")).toBeDisabled();
  } finally { await sample.cleanup(); }
});
