import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type APIResponse } from "@playwright/test";

// Requires a disposable backend with no live model keys and local fallback enabled.
test.skip(process.env.LEXFLOW_P7_E2E !== "1", "仅在本地备用解析的隔离验收库中运行");

async function checked(response: APIResponse) {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

async function fixture(request: APIRequestContext, long = true) {
  const title = "分段验收-" + randomUUID();
  const fact_text = Array.from({ length: long ? 390 : 1 }, (_, i) =>
    `第${i + 1}项记录。甲方提出代码归档申请，乙方计划在验收前将补充材料入库，双方尚未确认版本。`
  ).join("\n") + "补充协议最后一页约定交付日期顺延至月底。";
  const { id } = await checked(await request.post("/api/ai-cases", { multipart: { title, fact_text } }));
  const root = "/api/cases/" + id;
  const cleanup = async () => {
    await checked(await request.delete(root));
    await checked(await request.delete(root + "/permanent", { data: { confirmation_title: title, operation_id: randomUUID() } }));
  };
  try {
    const [redaction] = await checked(await request.get(root + "/redactions"));
    await checked(await request.post(`/api/redactions/${redaction.id}/quick-apply`));
    return { path: `/cases/${id}?step=fact_review`, root, cleanup };
  } catch (e) {
    await cleanup();
    throw e;
  }
}

test("长材料预估、预算暂停、重载续读并提示备用结果", async ({ page, request }) => {
  const sample = await fixture(request);
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  const paths: string[] = [];
  page.on("request", req => { if (req.method() === "POST") paths.push(new URL(req.url()).pathname); });
  try {
    await page.goto(sample.path);
    const panel = page.getByRole("region", { name: "分段整理" });
    await expect(panel.getByRole("button", { name: "开始分段整理" })).toBeVisible();
    expect(paths.some(path => path.endsWith("/run") || path.endsWith("/start"))).toBeFalsy();
    const length = panel.getByLabel("每段字符上限");
    await length.fill("511");
    await expect(panel.getByText(/每段上限须为/)).toBeVisible();
    await length.fill("4200");
    await panel.getByRole("button", { name: "重新估算" }).click();
    await expect(panel.getByRole("button", { name: "开始分段整理" })).toBeVisible();
    const calls = panel.getByLabel("总调用上限");
    const planned = await calls.inputValue();
    expect(Number(planned)).toBeGreaterThan(2);
    await calls.fill("1");
    await panel.getByRole("button", { name: "开始分段整理" }).click();
    await expect(panel.getByText("已达预算")).toBeVisible();
    await expect(panel.getByRole("status")).toContainText("已处理 1 /");
    await page.reload();
    await expect(panel.getByText("已达预算")).toBeVisible();
    await expect(panel.getByRole("button", { name: "继续整理" })).toBeDisabled();
    await calls.fill(planned);
    await panel.getByRole("button", { name: "继续整理" }).click();
    await expect(panel.getByText("需补充核验")).toBeVisible({ timeout: 15000 });
    await expect(panel.getByText(/备用解析仅提供摘录/)).toBeVisible();
    await expect(panel.getByText(/100%/)).toBeVisible();
    await expect(page.getByRole("list", { name: "事实清单" })).toContainText("交付日期顺延");
    const { facts } = await checked(await request.get(sample.root + "/workspace"));
    expect(facts.length).toBeGreaterThan(12);
    await page.getByText(/^查看提取时的脱敏引文/).click();
    await expect(page.getByText(/以下为整理时的副本/)).toBeVisible();
    expect(paths.filter(path => path.endsWith("/start"))).toHaveLength(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
    expect(errors).toEqual([]);
  } finally { await sample.cleanup(); }
});

test("暂停保留进度，取消时需要确认且不写入部分草稿", async ({ page, request }) => {
  const sample = await fixture(request);
  let release!: () => void;
  const ready = new Promise<void>(resolve => { release = resolve; });
  try {
    await page.route("**/reading/*/step", async route => { await ready; await route.continue(); }, { times: 1 });
    await page.goto(sample.path);
    const panel = page.getByRole("region", { name: "分段整理" });
    await panel.getByRole("button", { name: "开始分段整理" }).click();
    await panel.getByRole("button", { name: "暂停整理" }).click();
    release();
    await expect(panel.getByText("已暂停", { exact: true })).toBeVisible();
    await page.reload();
    await expect(panel.getByText("已暂停", { exact: true })).toBeVisible();
    await panel.getByRole("button", { name: "取消任务" }).click();
    await page.getByRole("button", { name: "确认取消任务" }).click();
    await expect(panel.getByText("已取消", { exact: true })).toBeVisible();
    const { facts } = await checked(await request.get(sample.root + "/workspace"));
    expect(facts).toHaveLength(0);
  } finally { release(); await sample.cleanup(); }
});

test("短材料沿用单次事实整理", async ({ page, request }) => {
  const sample = await fixture(request, false);
  try {
    const run = page.waitForResponse(r => r.url().endsWith("/run") && r.request().method() === "POST");
    await page.goto(sample.path);
    expect((await run).ok()).toBeTruthy();
    await expect(page.getByRole("list", { name: "事实清单" })).toBeVisible();
    await expect(page.getByRole("region", { name: "分段整理" })).toHaveCount(0);
    await page.getByText("查看材料预检").click();
    await page.getByRole("button", { name: "事实较多，改用分段整理" }).click();
    await expect(page.getByLabel("总调用上限")).toBeVisible();
    await page.getByRole("button", { name: "返回单次整理" }).click();
  } finally { await sample.cleanup(); }
});

test("复核后的按案反馈可撤回，不删除事实", async ({ page, request }) => {
  const sample = await fixture(request, false);
  try {
    const run = page.waitForResponse(r => r.url().endsWith("/run") && r.request().method() === "POST");
    await page.goto(sample.path);
    expect((await run).ok()).toBeTruthy();
    const before = await checked(await request.get(sample.root + "/workspace"));
    const first = before.facts[0];
    await checked(await request.post("/api/facts/" + first.id + "/review", {
      data: { action: "接受", human_fact: first.ai_fact, reason: "人工复核演练" },
    }));
    await page.reload();
    await page.getByRole("list", { name: "事实清单" }).getByText(first.ai_fact, { exact: true }).first().click();
    await page.getByText(/^本案纠错反馈/).click();
    const consent = page.getByRole("button", { name: "开启本案反馈" });
    await expect(consent).toBeDisabled();
    await page.getByLabel("我同意仅在本案记录纠错反馈").check();
    await consent.click();
    await page.getByLabel(/纠错原因/).selectOption("wording");
    await page.getByRole("button", { name: "保存反馈" }).click();
    await expect(page.getByText("当前版本已记录 1 条。", { exact: false })).toBeVisible();
    await page.getByRole("button", { name: "撤回授权并清除反馈" }).click();
    await page.getByRole("button", { name: "确认撤回并清除" }).click();
    await expect(consent).toBeDisabled();
    const after = await checked(await request.get(sample.root + "/improvement"));
    expect(after.enabled).toBeFalsy();
    expect(after.items).toEqual([]);
    expect((await checked(await request.get(sample.root + "/workspace"))).facts).toHaveLength(before.facts.length);
  } finally { await sample.cleanup(); }
});
