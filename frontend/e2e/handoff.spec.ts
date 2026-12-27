import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import jsQR from "jsqr";
import { DEPOSIT_CASE } from "./deposit-case";
import { Phone } from "./phone";

const [draft] = DEPOSIT_CASE.drafts;

/** 打开页面，填好手机连得到的地址，像手机那样从屏幕上认出二维码，再把材料加密交过去。 */
async function handOver(page: Page, request: APIRequestContext) {
  const opening = page.waitForRequest((sent) => sent.method() === "POST" && sent.url().endsWith("/pocket/handoffs"));
  await page.goto("/handoff");
  const server = (await opening).url().replace("/pocket/handoffs", "");
  await page.getByLabel("手机会连到这个地址").fill(server);

  const link = await scan(page);
  expect(link.s).toBe(server);
  const phone = new Phone(link.i, link.k);
  const url = `${link.s}/pocket/handoffs/${link.i}`;
  const answer = await request.put(`${url}/case`, {
    data: { phone_key: phone.publicKey, sealed: phone.seal(JSON.stringify(DEPOSIT_CASE)) },
  });
  expect(answer.status()).toBe(200);
  const headers = { Authorization: `Bearer ${(await answer.json()).phone_token}` };
  return {
    server,
    phone,
    /** 手机去取意见。结束以后取不到，返回空。 */
    async readAdvice() {
      const box = await request.get(`${url}/advice`, { headers });
      return box.ok() ? (await box.json()).advice.map((one: Parameters<Phone["open"]>[0]) => JSON.parse(phone.open(one))) : null;
    },
    end: () => request.delete(url, { headers }),
  };
}

async function scan(page: Page) {
  const picture = await page.locator(".hf-qr").screenshot();
  const pixels = await page.evaluate(async (png) => {
    const image = new Image();
    image.src = `data:image/png;base64,${png}`;
    await image.decode();
    const pen = Object.assign(document.createElement("canvas"), { width: 400, height: 400 }).getContext("2d")!;
    pen.drawImage(image, 0, 0, 400, 400);
    return Array.from(pen.getImageData(0, 0, 400, 400).data);
  }, picture.toString("base64"));
  const code = jsQR(Uint8ClampedArray.from(pixels), 400, 400);
  expect(code, "屏幕上的二维码要认得出来").not.toBeNull();
  return Phone.read(code!.data);
}

async function openMaterials(page: Page, phone: Phone) {
  await expect(page.locator(".hf-code .sr-only")).toHaveText(phone.checkCode.split("").join(" "));
  await expect(page.getByText(DEPOSIT_CASE.title)).toHaveCount(0); // 没核对之前什么都不显示
  await page.getByRole("button", { name: "一样，打开材料" }).click();
  await expect(page.getByRole("heading", { name: DEPOSIT_CASE.title })).toBeVisible();
}

/** 浏览器里存下的全部内容，密钥对象除外。 */
function stored(page: Page) {
  return page.evaluate(async () => {
    const opened = indexedDB.open("lexflow-handoff");
    await new Promise((resolve) => { opened.onsuccess = resolve; });
    const all = opened.result.transaction("handoffs").objectStore("handoffs").getAll();
    await new Promise((resolve) => { all.onsuccess = resolve; });
    opened.result.close();
    return { handoffs: all.result, local: { ...localStorage }, session: { ...sessionStorage } };
  });
}

test.beforeEach(({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

test("从扫码到结束走一遍", async ({ page, request }) => {
  const bodies: string[] = [];
  page.on("request", (sent) => bodies.push(sent.postData() ?? ""));
  const { server, phone, readAdvice } = await handOver(page, request);
  await openMaterials(page, phone);
  await expect(page.getByTitle("真名只在求助人手机上").first()).toHaveText("【自然人_001】");
  await expect(page.locator("#hf-proof")).toContainText("2 / 4 件有材料");

  // 改稿子：看得到差别；不写原因不让发。
  await page.getByRole("button", { name: "改这份" }).click();
  await page.getByLabel(`改「${draft.title}」`).fill(draft.text.replace("哪天方便", "能不能在 12 月 20 日前"));
  await expect(page.locator(".hf-diff del")).toHaveText("哪天方便");
  await expect(page.locator(".hf-diff ins")).toHaveText("能不能在 12 月 20 日前");
  await page.getByLabel("想说的话").fill("站不住。请【自然人_001】说清楚哪一面墙、脏成什么样。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "为什么这样改" })).toBeVisible();
  await page.getByLabel("为什么改").fill("把日子写具体，不好再往后拖");

  // 法条从手机也有的法规库里挑；要补的材料点一下就列进去，也可以自己写。
  await page.getByRole("searchbox", { name: "搜法条" }).fill("租赁条例 押金");
  await page.getByRole("checkbox", { name: /《住房租赁条例》第十条/ }).check();
  await page.getByRole("button", { name: "催押金的聊天" }).click();
  const requests = page.getByLabel("还要补的材料");
  await expect(requests).toHaveValue("催押金的聊天");
  await requests.fill("催押金的聊天\n退租那天的墙面照片\n");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 1 次了" })).toBeVisible();

  await page.getByLabel("想说的话").fill("再补一句：先别急着去法院。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 2 次了" })).toBeVisible();
  expect(await readAdvice()).toEqual([
    {
      schema_version: 1,
      comment: "站不住。请【自然人_001】说清楚哪一面墙、脏成什么样。",
      laws: ["rental-10"],
      draft_edits: [{ id: draft.id, text: draft.text.replace("哪天方便", "能不能在 12 月 20 日前"), reason: "把日子写具体，不好再往后拖" }],
      evidence_requests: ["催押金的聊天", "退租那天的墙面照片"],
    },
    { schema_version: 1, comment: "再补一句：先别急着去法院。", laws: [], draft_edits: [], evidence_requests: [] },
  ]);
  expect(bodies.join()).not.toMatch(/押金|墙面|自然人/); // 服务器一个字的内容也没见到

  // 转成案件是唯一会把内容存到工作台的一步，点之前要说清楚。
  await page.getByRole("button", { name: "转成案件" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("不再加密");
  await page.getByRole("alertdialog").getByRole("button", { name: "转成案件" }).click();
  const created = page.getByRole("link", { name: "打开转成的案件" });
  await expect(created).toHaveAttribute("href", /^\/cases\/\d+$/);
  // 移入回收站：留在列表里，跑多了会把别的测试要找的案件挤到第二页。
  expect((await request.delete(`${server}${await created.getAttribute("href")}`)).ok()).toBe(true);

  await page.getByRole("button", { name: "结束", exact: true }).click();
  await page.getByRole("button", { name: "结束并删掉" }).click();
  await expect(page.getByRole("heading", { name: "都删掉了" })).toBeVisible();
  expect(await readAdvice()).toBeNull();
  expect((await stored(page)).handoffs).toEqual([]);
});

test("刷新以后接着办，存下来的只有密文", async ({ page, request }) => {
  const { phone } = await handOver(page, request);
  await openMaterials(page, phone);
  await page.getByLabel("想说的话").fill("写到一半的意见");
  await expect.poll(async () => (await stored(page)).handoffs[0].draft).toBeTruthy();
  await page.waitForTimeout(600); // 等最后几个字也存好
  expect(JSON.stringify(await stored(page))).not.toMatch(/押金|意见|自然人/);

  await page.reload();
  await expect(page.getByRole("heading", { name: DEPOSIT_CASE.title })).toBeVisible();
  await expect(page.getByLabel("想说的话")).toHaveValue("写到一半的意见");
});

test("断网时写好的意见不会丢，连上再发", async ({ page, context, request }) => {
  const { phone, readAdvice } = await handOver(page, request);
  await openMaterials(page, phone);
  await page.getByLabel("想说的话").fill("断网时写好的意见");
  await context.setOffline(true);
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "连接不上" })).toBeVisible();
  await context.setOffline(false);
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 1 次了" })).toBeVisible();
  expect((await readAdvice()).map(({ comment }: { comment: string }) => comment)).toEqual(["断网时写好的意见"]);
});

test("数字不一样，就删掉材料重新来", async ({ page, request }) => {
  const { readAdvice } = await handOver(page, request);
  await page.getByRole("button", { name: "不一样" }).click();
  await expect(page.getByRole("heading", { name: "已经断开" })).toBeVisible();
  expect(await readAdvice()).toBeNull();
  await page.getByRole("button", { name: "重新扫码" }).click();
  await expect(page.getByRole("heading", { name: "用手机上的 LexFlow 扫这个码" })).toBeVisible();
});

test("手机那边先结束，电脑也收起来", async ({ page, request }) => {
  const { phone, end } = await handOver(page, request);
  await openMaterials(page, phone);
  expect((await end()).status()).toBe(204);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); // 回到这一页时会查一次
  await expect(page.getByRole("heading", { name: "这次移交已经结束" })).toBeVisible();
  expect((await stored(page)).handoffs).toEqual([]);
});

test("二维码过期，自动换一张", async ({ page, request }) => {
  const opening = page.waitForResponse((answer) => answer.request().method() === "POST" && answer.url().endsWith("/pocket/handoffs"));
  await page.goto("/handoff");
  const opened = await opening;
  const { session, desktop_token } = await opened.json();
  const again = page.waitForResponse((answer) => answer.request().method() === "POST" && answer.url() === opened.url());
  await request.delete(`${opened.url()}/${session}`, { headers: { Authorization: `Bearer ${desktop_token}` } });
  expect((await (await again).json()).session).not.toBe(session);
  await expect(page.getByText("正在等手机")).toBeVisible();
});
