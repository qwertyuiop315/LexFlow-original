import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P16_E2E !== "1", "仅限隔离测试库中的图谱演练");

for(const revoke of [false,true]) {
  test(revoke ? "授权撤回后丢弃迟到的图谱" : "按合同和主体筛选图谱并回查两审原文",async ({page,request},info)=>{
    test.setTimeout(90000);
    const sample=await fixture(request,["《设备采购合同》一审判令甲方向乙方支付违约金30万元。《设备采购合同》二审改判甲方向乙方支付违约金20万元。","《材料采购合同》一审判令丙方向乙方支付违约金50万元。"]);
    const root=sample.root+"/dossier";
    const panel=page.getByRole("region",{name:"案件记忆"});
    const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
    try {
      const {revision}=await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
      await page.goto(sample.path);
      await button(/^案件记忆/).click(); await button("证据核对").click();
      await panel.getByLabel("核对问题").fill("一审判令与二审改判支付的违约金相差多少万元？");
      await button("查找核对材料").click();
      await expect(panel.getByText(/已选 2 段/)).toBeVisible();
      if(revoke) await page.route("**/dossier/evidence/graph",async route=>{
        const response=await route.fetch();
        expect(response.ok()).toBeTruthy();
        await checked(await request.post(`/api/redactions/${sample.redaction}/cancel`));
        await route.fulfill({response});
      });
      await button("查看事实关系图谱").click();
      const graph=panel.getByRole("article",{name:"事实关系图谱"});
      if(revoke){
        await expect(panel.getByRole("alert")).toBeVisible();
        await expect(graph).toHaveCount(0);
        await expect(panel.locator("blockquote")).toHaveCount(0);
      }else{
        await expect(graph.locator("blockquote")).toHaveCount(3);
        await graph.getByLabel("图谱主体").selectOption("丙方");
        await expect(graph.locator("blockquote")).toHaveText(/50万元/);
        await button("重置图谱").click();
        await graph.getByLabel("图谱合同").selectOption("《设备采购合同》");
        await button(/审级对照/).click();
        await expect(graph.locator("blockquote")).toHaveCount(2);
        await graph.getByRole("button",{name:"查看上下文"}).first().click();
        await expect(graph.locator("mark")).toContainText("30万元");
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
        await graph.screenshot({path:info.outputPath("event-graph.png")});
        await panel.getByRole("checkbox",{name:/片段 #2/}).uncheck();
        await expect(graph).toHaveCount(0);
        expect((await checked(await request.get(root))).revision).toBe(revision);
      }
    }finally{await sample.cleanup();}
  });
}
