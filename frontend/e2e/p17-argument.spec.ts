import {expect,test} from "@playwright/test";
import {checked,fixture} from "./dossier-fixture";

test.skip(process.env.LEXFLOW_P17_E2E!=="1","仅使用隔离库");
test("逐句核对保留反向材料并拦截改写的金额", async({page,request},info)=>{
  test.setTimeout(90000);
  const sample=await fixture(request,["甲方已支付货款30万元。","乙方否认收到货款30万元。"]);
  const root=sample.root+"/dossier";
  const panel=page.getByRole("region",{name:"案件记忆"});
  const button=(name:string|RegExp)=>panel.getByRole("button",{name,exact:typeof name==="string"});
  try {
    await checked(await request.post(root+"/build",{data:{revision:"empty"}}));
    await page.goto(sample.path); await button(/^案件记忆/).click(); await button("证据核对").click();
    await panel.getByLabel("核对问题").fill("甲方是否已支付货款？");await button("查找核对材料").click();
    await expect(panel.getByText(/已选 2 段/)).toBeVisible();await button("论证与逐句核对").click();
    const region=panel.getByRole("article",{name:"论证与逐句核对"});
    await button("摘录 S1").click();await button("摘录 S2").click();
    const field=region.getByLabel("脱敏草稿");const draft=await field.inputValue();
    const first=draft.startsWith("甲方");
    await region.getByLabel("S1 材料用途").selectOption(first?"support":"oppose");
    await region.getByLabel("S2 材料用途").selectOption(first?"oppose":"support");
    await field.fill(draft.replace("30万元","40万元"));await button("整理论证并核对草稿").click();
    await expect(region.getByText(/第 1 句 · 数字或日期/)).toBeVisible();
    await expect(region.getByText(/第 2 句 · 原文匹配/)).toBeVisible();
    await expect(region.getByText(/暂缓形成意见/)).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
    await region.screenshot({path:info.outputPath("argument.png")});
    await field.fill(draft);await expect(region.getByText(/第 1 句/)).toHaveCount(0);
    await panel.getByRole("checkbox",{name:/片段 #2/}).uncheck();await expect(region).toHaveCount(0);
  }finally{await sample.cleanup();}
});
