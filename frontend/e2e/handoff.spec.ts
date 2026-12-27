import { createHash, randomBytes } from "node:crypto";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import jsQR from "jsqr";
import { LIKENESS_CASE } from "./likeness-case";
import { Phone } from "./phone";

const [draft] = LIKENESS_CASE.drafts;
const [video] = LIKENESS_CASE.materials;

/** 同一件事，这次视频连原文件一起交。 */
function withOriginal(content: Buffer) {
  const sha256 = createHash("sha256").update(content).digest("hex");
  const attached = { ...video, sha256, attachment: { type: "video/mp4", bytes: content.length } };
  return { ...LIKENESS_CASE, materials: [attached, ...LIKENESS_CASE.materials.slice(1)] };
}

/** 打开页面，填好手机连得到的地址，像手机那样从屏幕上认出二维码，再把材料加密交过去。 */
async function handOver(page: Page, request: APIRequestContext, packet = LIKENESS_CASE) {
  const opening = page.waitForRequest((sent) => sent.method() === "POST" && sent.url().endsWith("/pocket/handoffs"));
  await page.goto("/handoff");
  const server = (await opening).url().replace("/pocket/handoffs", "");
  await page.getByLabel("手机会连到这个地址").fill(server);

  const link = await scan(page);
  expect(link.s).toBe(server);
  const phone = new Phone(link.i, link.k);
  const url = `${link.s}/pocket/handoffs/${link.i}`;
  const answer = await request.put(`${url}/case`, {
    data: { phone_key: phone.publicKey, sealed: phone.seal(JSON.stringify(packet)) },
  });
  expect(answer.status()).toBe(200);
  const headers = { Authorization: `Bearer ${(await answer.json()).phone_token}` };
  return {
    server,
    phone,
    /** 手机传一份原文件。 */
    async sendFile(material: string, content: Buffer) {
      const sent = await request.put(`${url}/files/${material}`, { headers, data: phone.sealFile(material, content) });
      expect(sent.status()).toBe(204);
    },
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
  // 每个点只传一个字：黑白就够认了，把六十多万个数字传回来要好几秒。
  const dots = await page.evaluate(async (png) => {
    const image = new Image();
    image.src = `data:image/png;base64,${png}`;
    await image.decode();
    const pen = Object.assign(document.createElement("canvas"), { width: 400, height: 400 }).getContext("2d")!;
    pen.drawImage(image, 0, 0, 400, 400);
    return Array.from(new Uint32Array(pen.getImageData(0, 0, 400, 400).data.buffer), (pixel) => (pixel & 255) > 127 ? "1" : "0").join("");
  }, picture.toString("base64"));
  const pixels = Uint32Array.from(dots, (dot) => dot === "1" ? 0xffffffff : 0xff000000);
  const code = jsQR(new Uint8ClampedArray(pixels.buffer), 400, 400);
  expect(code, "屏幕上的二维码要认得出来").not.toBeNull();
  return Phone.read(code!.data);
}

async function openMaterials(page: Page, phone: Phone) {
  await expect(page.locator(".hf-code .sr-only")).toHaveText(phone.checkCode.split("").join(" "));
  await expect(page.getByText(LIKENESS_CASE.title)).toHaveCount(0); // 没核对之前什么都不显示
  await page.getByRole("button", { name: "一样，打开材料" }).click();
  await expect(page.getByRole("heading", { name: LIKENESS_CASE.title })).toBeVisible();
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

/** 转成的案件移入回收站：留在列表里，跑多了会把别的测试要找的案件挤到第二页。 */
async function discard(request: APIRequestContext, server: string, path: string | null) {
  expect((await request.delete(`${server}/cases/${path!.split("/").pop()}`)).ok()).toBe(true);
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
  await expect(page.locator("#hf-proof")).toContainText("1 / 3 件有材料");

  // 手机查到了什么、哪里不能信，都要看得到。
  const clip = page.getByRole("article", { name: "带货视频" });
  await expect(clip.getByRole("region", { name: "手机初查" })).toContainText("有 AI 线索");
  await expect(clip).toContainText("催你马上办");
  await expect(clip).toContainText("没有带原文件过来，工作台没法复核");
  await expect(page.getByRole("article", { name: "评论区" })).toContainText("这是截图，不是原文件");

  // 改稿子：看得到差别；不写原因不让发。
  await page.getByRole("button", { name: "改这份" }).click();
  await page.getByLabel(`改「${draft.title}」`).fill(draft.text.replace("尽快", "在三天内"));
  await expect(page.locator(".hf-diff del")).toHaveText("尽快");
  await expect(page.locator(".hf-diff ins")).toHaveText("在三天内");
  await page.getByLabel("想说的话").fill("可以先发通知。【自然人_001】的账号主页也要录下来。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "为什么这样改" })).toBeVisible();
  await page.getByLabel("为什么改").fill("写明期限，平台不好拖");

  // 法条从手机也有的法规库里挑；要补的材料点一下就列进去，也可以自己写。
  await page.getByRole("searchbox", { name: "搜法条" }).fill("消费者权益保护法 欺诈");
  await page.getByRole("checkbox", { name: /《消费者权益保护法》第五十五条/ }).check();
  await page.getByRole("button", { name: "账号主页截图" }).click();
  const requests = page.getByLabel("还要补的材料");
  await expect(requests).toHaveValue("账号主页截图");
  await requests.fill("账号主页截图\n发布页面的录屏\n");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 1 次了" })).toBeVisible();

  await page.getByLabel("想说的话").fill("再补一句：先别删原视频。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 2 次了" })).toBeVisible();
  expect(await readAdvice()).toEqual([
    {
      schema_version: 2,
      comment: "可以先发通知。【自然人_001】的账号主页也要录下来。",
      laws: ["consumer-55"],
      reviews: [],
      draft_edits: [{ id: draft.id, text: draft.text.replace("尽快", "在三天内"), reason: "写明期限，平台不好拖" }],
      evidence_requests: ["账号主页截图", "发布页面的录屏"],
    },
    { schema_version: 2, comment: "再补一句：先别删原视频。", laws: [], reviews: [], draft_edits: [], evidence_requests: [] },
  ]);
  expect(bodies.join()).not.toMatch(/带货|通知|自然人/); // 服务器一个字的内容也没见到

  // 转成案件是唯一会把内容存到工作台的一步，点之前要说清楚。
  await page.getByRole("button", { name: "转成案件" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("不再加密");
  await page.getByRole("alertdialog").getByRole("button", { name: "转成案件" }).click();
  const created = page.getByRole("link", { name: "打开转成的案件" });
  await expect(created).toHaveAttribute("href", /^\/content-matters\/\d+$/); // 脸被用了，直接落到内容核验任务
  await discard(request, server, await created.getAttribute("href"));

  await page.getByRole("button", { name: "结束", exact: true }).click();
  await page.getByRole("button", { name: "结束并删掉" }).click();
  await expect(page.getByRole("heading", { name: "都删掉了" })).toBeVisible();
  expect(await readAdvice()).toBeNull();
  expect((await stored(page)).handoffs).toEqual([]);
});

test("原文件：传完自动解开核对；没装模型的如实说，不让点复核", async ({ page, request }) => {
  await page.route("**/vision/aigc/status", (route) => route.fulfill({ json: { engines: [{ id: "general", bytes: 343361413, ready: true }, { id: "community", bytes: 0, ready: false }] } }));
  await page.route("**/vision/forensics/audio/status", (route) => route.fulfill({ status: 503, json: { detail: "本地视觉引擎未启用。" } }));
  await page.route("**/v1/ai-origin/capabilities", (route) => route.fulfill({ json: { available: false } }));
  const content = randomBytes(3_000_000);
  const { phone, sendFile } = await handOver(page, request, withOriginal(content));
  await openMaterials(page, phone);
  const clip = page.getByRole("article", { name: "带货视频" });
  await expect(clip).toContainText("手机还在传原文件");
  await sendFile(video.id, content);
  await expect(clip).toContainText("核对过，和手机上的是同一个文件");
  const kept = await clip.locator("video").evaluate(async (player: HTMLVideoElement) => {
    const digest = await crypto.subtle.digest("SHA-256", await (await fetch(player.src)).arrayBuffer());
    return Array.from(new Uint8Array(digest));
  });
  expect(Buffer.from(kept).toString("hex")).toBe(createHash("sha256").update(content).digest("hex"));

  await expect(clip).toContainText("这台工作台没装这个模型，没法复核");
  await expect(clip).toContainText("本地视觉引擎未启用");
  await expect(clip).toContainText("来源分析服务没启动，没法复核");
  await expect(clip.getByRole("button", { name: "用工作台复核" })).toBeDisabled();
});

test("原文件和手机记的指纹对不上，就不能拿来复核", async ({ page, request }) => {
  const { phone, sendFile } = await handOver(page, request, withOriginal(randomBytes(500)));
  await openMaterials(page, phone);
  await sendFile(video.id, randomBytes(500));
  const clip = page.getByRole("article", { name: "带货视频" });
  await expect(clip).toContainText("指纹对不上，不是同一个文件");
  await expect(clip.getByRole("button", { name: "用工作台复核" })).toHaveCount(0);
});

test("深度复核：两边不一样要写明，勾选的证据卡和改过的结论送回手机", async ({ page, request }) => {
  const content = randomBytes(2000);
  const packet = withOriginal(content);
  packet.materials[0].inspection = { ...video.inspection!, verdict: "nothing" };
  const archived: unknown[] = [], deleted: string[] = [];
  await pretendModels(page, content, archived, deleted);
  const { server, phone, sendFile, readAdvice } = await handOver(page, request, packet);
  await openMaterials(page, phone);
  await sendFile(video.id, content);
  const clip = page.getByRole("article", { name: "带货视频" });
  await clip.getByRole("button", { name: "用工作台复核" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("存进这台工作台");
  await page.getByRole("alertdialog").getByRole("button", { name: "存进来，开始复核" }).click();

  const desk = clip.getByRole("region", { name: "工作台复核" });
  await expect(desk).toContainText("两边不一样：手机说「没看出 AI 痕迹」，工作台说「有 AI 线索」");
  await expect(desk).toContainText("中位数是 0.97 分和 0.91 分，都偏高");
  await expect(desk).toContainText("来源分析服务正忙"); // 没跑成的写明原因，不影响别的
  await expect(clip.getByRole("region", { name: "手机初查" })).toContainText("中位数是 0.91 分"); // 手机的依据还在旁边

  // 勾上的证据卡撑不起结论，要提醒：求助人只看得到这几张。
  const unsupported = desk.getByText("只凭勾上的这几张，得出的是「没法判断」");
  await desk.getByRole("checkbox", { name: /写进意见：每 4 秒左右听一段/ }).check();
  await expect(unsupported).toBeVisible();
  await desk.getByRole("checkbox", { name: /写进意见：抽了 2 帧/ }).check();
  await expect(unsupported).toBeHidden();

  await page.getByLabel("想说的话").fill("单凭模型说明不了，先固定发布页面。");
  await desk.getByLabel("复核结论").selectOption("declared");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "复核结论为什么这样改" })).toBeVisible();
  await desk.getByLabel("为什么改成这个结论").fill("发布页面自己标了 AI 生成");
  await expect(page.locator(".hf-advice footer")).toContainText("「带货视频」的复核（写明是 AI 生成，2 张证据卡）");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 1 次了" })).toBeVisible();

  // 手机解开看到复核结论；没有变化的复核，下一次不再重复发。
  await page.getByLabel("想说的话").fill("还有一句。");
  await page.getByRole("button", { name: "加密发回手机" }).click();
  await expect(page.getByRole("status").filter({ hasText: "发回 2 次了" })).toBeVisible();
  const [first, second] = await readAdvice();
  expect(first.reviews).toEqual([{
    material: video.id,
    sha256: createHash("sha256").update(content).digest("hex"),
    verdict: "declared",
    note: "发布页面自己标了 AI 生成",
    engine: ["甲（11111111）", "乙（22222222）", "丙（33333333）"],
    cards: [
      expect.objectContaining({ id: "desk-picture", basis: "model", details: expect.arrayContaining(["工作台检测记录 run-picture"]) }),
      expect.objectContaining({ id: "desk-voice", basis: "model", details: expect.arrayContaining(["工作台检测记录 run-voice"]) }),
    ],
  }]);
  expect(second.reviews).toEqual([]);

  await page.getByRole("button", { name: "转成案件" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("复核过的原文件和检测记录一起带过去");
  await page.getByRole("alertdialog").getByRole("button", { name: "转成案件" }).click();
  const path = await page.getByRole("link", { name: "打开转成的案件" }).getAttribute("href");
  const filed = { case_id: Number(path!.split("/").pop()), purpose: "手机移交材料的复核" };
  await expect.poll(() => archived).toEqual([{ run: "run-picture", ...filed }, { run: "run-voice", ...filed }]);

  // 结束时请服务器把复核存下的原文件删掉，归档过的由服务器留着。
  await page.getByRole("button", { name: "结束", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "结束并删掉" }).click();
  await expect(page.getByRole("heading", { name: "都删掉了" })).toBeVisible();
  expect(deleted).toEqual(["run-picture", "run-voice"]);
  await discard(request, server, path);
});

/** 扮演装好了模型的工作台：看画面的两个模型都偏高，声音的分数只供参考，来源分析没跑成。 */
async function pretendModels(page: Page, content: Buffer, archived: unknown[], deleted: string[]) {
  const picture = {
    id: "run-picture", kind: "video", state: "complete", result_sha256: "ab".repeat(32),
    model: { components: [{ id: "general", name: "甲", revision: "1".repeat(40) }, { id: "community", name: "乙", revision: "2".repeat(40) }] },
    cross_check: { band: "high", samples: 2, agreement_samples: 2, opposed_samples: 0, models: { general: { median: 0.97 }, community: { median: 0.91 } } },
    frames: [0, 2].map((time) => ({ time, model_scores: { general: 0.97, community: 0.91 } })),
  };
  const voice = {
    id: "run-voice", kind: "audio", state: "complete", result_sha256: "cd".repeat(32), model: { name: "丙", revision: "3".repeat(40) },
    summary: { band: "high", median: 0.93, high: 1, low: 0, uncertain: 0, coverage: 1 },
    segments: [{ start: 0, end: 4, score: 0.93, excluded_reason: "" }],
  };
  await page.route("**/vision/aigc/status", (route) => route.fulfill({ json: { engines: [{ id: "general", bytes: 343361413, ready: false }, { id: "community", bytes: 87395610, ready: false }] } }));
  await page.route("**/vision/forensics/audio/status", (route) => route.fulfill({ json: { models: [{ installed: true }] } }));
  await page.route("**/v1/ai-origin/capabilities", (route) => route.fulfill({ json: { available: true } }));
  await page.route("**/v1/ai-origin/materials", (route) => route.fulfill({ status: 409, json: { detail: "来源分析服务正忙" } }));
  await page.route("**/vision/forensics/runs", (route) => {
    const body = route.request().postDataBuffer()!;
    expect(body.includes(content), "送去分析的就是手机交来的那个文件").toBe(true);
    return route.fulfill({ status: 202, json: { ...(body.includes('name="engine"') ? picture : voice), state: "running" } });
  });
  for (const run of [picture, voice]) {
    await page.route(`**/vision/forensics/runs/${run.id}`, (route) => {
      if (route.request().method() !== "DELETE") return route.fulfill({ json: run });
      deleted.push(run.id);
      return route.fulfill({ status: 409, json: { detail: "这条检测记录已经归档到案件，不能单独删除。" } });
    });
    await page.route(`**/vision/forensics/runs/${run.id}/archive`, (route) => {
      archived.push({ run: run.id, ...route.request().postDataJSON() });
      return route.fulfill({ status: 201, json: { id: 1 } });
    });
  }
}

test("刷新以后接着办，存下来的只有密文", async ({ page, request }) => {
  const { phone } = await handOver(page, request);
  await openMaterials(page, phone);
  await page.getByLabel("想说的话").fill("写到一半的意见");
  await expect.poll(async () => (await stored(page)).handoffs[0].draft).toBeTruthy();
  await page.waitForTimeout(600); // 等最后几个字也存好
  expect(JSON.stringify(await stored(page))).not.toMatch(/带货|意见|自然人/);

  await page.reload();
  await expect(page.getByRole("heading", { name: LIKENESS_CASE.title })).toBeVisible();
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
