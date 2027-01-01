import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P14_E2E !== "1", "仅限隔离测试库中的联合时序核对演练");
const original = "合同约定A项目，甲方付款日期为2024年2月28日。";
const amendment = "补充协议将A项目，甲方付款日期由2024年2月28日顺延至2024年2月29日。";
const actual = "付款凭证显示A项目，甲方已于2024年3月2日付款。";

for (const conflict of [false, true]) {
  test(conflict ? "异议拦截日差计算但保留争议引文" : "比较约定、变更和履行，核对原句定位", async ({page,request},info)=>{
    test.setTimeout(90000);
    const sample=await fixture(request,[original+amendment,actual+(conflict ? "乙方不同意延期。" : "")]);
    const panel=page.getByRole("region",{name:"案件记忆"});
    const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
    try {
      const root=sample.root+"/dossier";
      const {revision}=await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
      await page.goto(sample.path);
      await button(/^案件记忆/).click(); await button("证据核对").click();
      await panel.getByLabel("核对问题").fill("付款日期是什么时候？");
      await button("查找核对材料").click();
      await expect(panel.getByText(/已选 2 段/)).toBeVisible();
      await button("联合核对时序").click();
      const result=panel.getByRole("article",{name:"联合核对结果"});
      await expect(result).toContainText(conflict ? "已拦截" : "晚 2 天");
      await expect(result.getByRole("listitem")).toHaveCount(conflict ? 4 : 3);
      if (conflict) {
        await expect(result).not.toContainText("晚 2 天");
        await expect(result).toContainText("待核异议");
      } else {
        const source=result.getByRole("listitem").nth(1);
        await source.getByRole("button",{name:"查看上下文"}).click();
        await expect(source.locator("mark")).toHaveText(amendment.slice(0,-1));
        await expect(result.getByText("计算依据",{exact:true})).toHaveCount(3);
      }
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
      await result.screenshot({path:info.outputPath(conflict ? "joint-conflict.png" : "joint-review.png")});
      await expect(button("保存本案反馈")).toHaveCount(0);
      await panel.getByLabel("时序核对事项").selectOption("交付");
      await expect(result).toHaveCount(0);
      await panel.getByRole("checkbox",{name:/片段 #2/}).uncheck();
      await expect(button("联合核对时序")).toBeDisabled();
      expect((await checked(await request.get(root))).revision).toBe(revision);
    } finally {await sample.cleanup();}
  });
}
