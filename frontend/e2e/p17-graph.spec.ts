import { expect, test } from "@playwright/test";
import { checked, fixture } from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P17_E2E !== "1", "仅限隔离测试库中的图谱演练");

test("跨材料给付须逐组确认并复核两份副本",async ({page,request},info)=>{
  test.setTimeout(90000);
  const sample=await fixture(request,["《设备采购合同》2025年3月4日甲方已向乙方支付第一期货款30万元。","《设备采购合同》2025年3月4日甲方未向乙方支付第一期货款30万元。"]);
  const root=sample.root+"/dossier";
  const panel=page.getByRole("region",{name:"案件记忆"});
  const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
  try {
    await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
    await page.goto(sample.path);
    await button(/^案件记忆/).click(); await button("证据核对").click();
    await panel.getByLabel("核对问题").fill("设备采购合同第一期货款是否已经支付？");
    await button("查找核对材料").click();
    await expect(panel.getByText(/已选 2 段/)).toBeVisible();
    await button("查看事实关系图谱").click();
    await button(/跨材料核对 · 1 组/).click();
    const review=panel.getByRole("region",{name:"跨材料核对"});
    await expect(review.locator("blockquote")).toHaveCount(2);
    await expect(review.getByText(/履行表述相反/)).toHaveCount(0);
    await expect(button("确认并跨材料核对")).toBeDisabled();
    await review.getByRole("checkbox").check();
    await button("确认并跨材料核对").click();
    await expect(review.getByText(/履行表述相反/)).toBeVisible();
    await expect(review.getByText(/两处原文所列日期相同/)).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
    await review.screenshot({path:info.outputPath("cross-graph.png")});
    await button("查看事实关系图谱").click();
    await button(/跨材料核对 · 1 组/).click();
    await expect(review.getByRole("checkbox")).not.toBeChecked();
  }finally{await sample.cleanup();}
});
