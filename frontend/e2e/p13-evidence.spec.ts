import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P13_E2E !== "1", "仅限隔离测试库中的案件反馈演练");
const query = "合同约定的违约金是多少？";
const docs: [string,string] = ["附录📎。双方约定违约金为30万元。", "判决书判令支付违约金为20万元。"];

test("选取材料、核对原句与错误修订、逐次授权和撤销本案反馈", async ({page, request},info)=>{
  test.setTimeout(90000);
  const sample=await fixture(request,docs);
  const panel=page.getByRole("region",{name:"案件记忆"});
  const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
  const open=async()=>{ await button(/^案件记忆/).click(); await button("证据核对").click(); };
  try {
    await checked(await request.post(sample.root+"/dossier/build",{data:{revision:"empty"}}));
    await page.goto(sample.path); await open();
    await panel.getByLabel("核对问题").fill(query);
    await button("查找核对材料").click();
    await expect(panel.getByText(/已选 2 段/)).toBeVisible();
    const second=panel.getByRole("checkbox",{name:/片段 #2/});
    await second.uncheck();
    await expect(panel.getByText(/已选 1 段/)).toBeVisible();
    await button("生成并核对").click();
    const answer=panel.getByRole("article",{name:"核对结果"});
    await expect(answer).toContainText("待人工复核");
    await expect(answer).toContainText("原文摘录");
    await answer.getByRole("button",{name:"查看上下文"}).click();
    await expect(answer.locator("mark")).toHaveText("双方约定违约金为30万元");
    const edit=panel.getByLabel("人工修订答案");
    await edit.fill("20万元[E1]"); await button("核对修订").click();
    await expect(answer).toContainText("已拦截");
    await expect(answer).not.toContainText("20万元");
    await expect(button("保存本案反馈")).toHaveCount(0);
    await edit.fill("30万元[E1]"); await button("核对修订").click();
    await expect(answer).toContainText("人工修订");
    await expect(button("保存本案反馈")).toBeDisabled();
    await panel.getByLabel(/我已复核/).check();
    await edit.fill("30万元[E1]。"); await button("核对修订").click();
    await expect(button("保存本案反馈")).toBeDisabled();
    await panel.getByLabel(/我已复核/).check();
    await answer.getByRole("button",{name:"查看上下文"}).click();
    await expect(answer.locator("mark")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
    await panel.getByRole("region",{name:"证据核对"}).screenshot({path:info.outputPath("review.png")});
    await button("保存本案反馈").click();
    await expect(panel.getByText("已保存本案核对反馈。",{exact:false})).toBeVisible();
    await page.reload(); await open();
    await panel.getByText(query,{exact:true}).click();
    await expect(panel).toContainText("30万元[E1]。");
    await button(/^撤销并清除反馈/).click();
    await page.getByRole("button",{name:"保留反馈"}).click();
    await button(/^撤销并清除反馈/).click();
    await page.getByRole("button",{name:"确认撤销并清除"}).click();
    await expect(panel).toContainText("已撤销并清除本案核对反馈。");
    expect((await checked(await request.get(sample.root+"/dossier"))).feedback_count).toBe(0);
  } finally {await sample.cleanup();}
});

test("撤回脱敏副本后隐藏反馈正文并保留清除入口",async ({page,request})=>{
  const sample=await fixture(request,docs);
  try {
    const root=sample.root+"/dossier";
    const {revision}=await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
    await checked(await request.post(root+"/evidence/feedback",{data:{revision,query,passages:[1],confirmed:true,answer:"材料不足"}}));
    await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
    await page.goto(sample.path);
    const panel=page.getByRole("region",{name:"案件记忆"});
    await panel.getByRole("button",{name:/^案件记忆/}).click();
    await expect(panel).toContainText("记忆已失效");
    await expect(panel).not.toContainText(query);
    await panel.getByRole("button",{name:/^撤销并清除反馈/}).click();
    await page.getByRole("button",{name:"确认撤销并清除"}).click();
    await expect(panel).toContainText("已撤销并清除本案核对反馈。");
    expect((await checked(await request.get(root))).feedback_count).toBe(0);
  } finally {await sample.cleanup();}
});

test("跨窗口撤回后丢弃迟到的候选回答", async ({page,request})=>{
  const sample=await fixture(request,docs);
  const panel=page.getByRole("region",{name:"案件记忆"});
  try {
    await checked(await request.post(sample.root+"/dossier/build",{data:{revision:"empty"}}));
    await page.goto(sample.path);
    await panel.getByRole("button",{name:/^案件记忆/}).click();
    await panel.getByRole("button",{name:"证据核对"}).click();
    await panel.getByLabel("核对问题").fill(query);
    await panel.getByRole("button",{name:"查找核对材料"}).click();
    await page.route("**/dossier/evidence/check",async route=>{
      const response=await route.fetch();
      expect(response.ok()).toBeTruthy();
      await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
      await route.fulfill({response});
    });
    await panel.getByRole("button",{name:"生成并核对"}).click();
    await expect(panel.getByRole("alert")).toBeVisible();
    await expect(panel.getByRole("article",{name:"核对结果"})).toHaveCount(0);
    await expect(panel.locator("blockquote")).toHaveCount(0);
  } finally {await sample.cleanup();}
});
