import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P15_E2E !== "1", "仅限隔离测试库中的复算演练");

for (const revoke of [false,true]) {
  test(revoke ? "跨窗口撤回后丢弃复算结果" : "提取金额并确认两处原文，复算后改变单位清空结果", async ({page,request},info)=>{
    test.setTimeout(90000);
    const sample=await fixture(request,["合同约定违约金为30万元。","二审判决违约金为20万元。"]);
    const root=sample.root+"/dossier";
    const panel=page.getByRole("region",{name:"案件记忆"});
    const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
    try {
      const {revision}=await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
      await page.goto(sample.path);
      await button(/^案件记忆/).click(); await button("证据核对").click();
      await panel.getByLabel("核对问题").fill("合同约定与二审判决的违约金相差多少万元？");
      await button("查找核对材料").click();
      await expect(panel.getByText(/已选 2 段/)).toBeVisible();
      await button("提取事实与引文").click();
      const facts=panel.getByRole("article",{name:"事实与引文"});
      await facts.getByRole("checkbox",{name:/30万元/}).check();
      await facts.getByRole("checkbox",{name:/20万元/}).check();
      await facts.getByLabel("计算结果单位").selectOption("万元");
      await facts.getByLabel("运算方式").selectOption("subtract");
      const submit=button("按原文复算");
      await expect(submit).toBeDisabled();
      await facts.getByLabel(/我已核对两处原句/).check();
      if (revoke) {
        await page.route("**/dossier/evidence/calculate",async route=>{
          const response=await route.fetch();
          expect(response.ok()).toBeTruthy();
          await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
          await route.fulfill({response});
        });
      }
      await submit.click();
      if (revoke) {
        await expect(panel.getByRole("alert")).toBeVisible();
        await expect(facts).toHaveCount(0);
        await expect(panel.locator("blockquote")).toHaveCount(0);
      } else {
        await expect(facts.getByLabel("复算结果")).toContainText("10万元");
        await facts.getByRole("button",{name:"查看上下文"}).first().click();
        await expect(facts.locator("mark")).toContainText("违约金");
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
        await facts.screenshot({path:info.outputPath("fact-calc.png")});
        await facts.getByLabel("计算结果单位").selectOption("元");
        await expect(submit).toBeDisabled();
        await expect(facts.getByLabel("复算结果")).toHaveCount(0);
        await panel.getByRole("checkbox",{name:/片段 #2/}).uncheck();
        await expect(facts).toHaveCount(0);
        expect((await checked(await request.get(root))).revision).toBe(revision);
      }
    } finally {await sample.cleanup();}
  });
}
