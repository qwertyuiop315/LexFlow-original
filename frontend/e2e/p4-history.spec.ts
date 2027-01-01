import {expect,test} from "@playwright/test";

test("全仓选取原文、跨交付追踪和材料变动后的历史回看",async({page},info)=>{
  test.skip(process.env.LEXFLOW_P4_E2E!=="1","仅用独立演示库");
  test.setTimeout(90_000);
  page.setDefaultTimeout(12000);
  const name="演变-"+info.project.name+"-"+Date.now();
  const source=[
    "def dispatch(quantity, unit):",
    "    value = quantity * unit + 173",
    "    premium = value // 29",
    "    subtotal = premium * 19 + value",
    "    return subtotal - quantity * 41",
  ].join("\n");
  const root="/api/software-comparisons/cases/1/indexes";
  const created=await page.request.post(root,{data:{name,consent:true}});
  expect(created.ok()).toBeTruthy();
  const base=root+"/"+(await created.json()).id;
  const add=async (batch:string,path:string,text:string,side:string)=>{
    const res=await page.request.post(base+"/stage",{multipart:{batch,side,paths:JSON.stringify([path]),
      files:{name:"fees.py",mimeType:"text/plain",buffer:Buffer.from(text)}}});
    expect(res.ok()).toBeTruthy();
  };
  const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  try{
    await add("初版","src/fees.py",source,"A");
    await add("交付","lib/calc.py",source.replace("dispatch","invoice").replaceAll("quantity","count"),"B");
    const panel=page.getByRole("region",{name:"全仓检索",exact:true});
    const desk=panel.getByRole("region",{name:"版本演变",exact:true});
    const button=(name:string)=>panel.getByRole("button",{name,exact:true});
    const open=async()=>{
      await page.goto("/software-comparison");
      await page.getByLabel("关联案件").selectOption("1");
      await button("管理本案索引").click();
      await panel.getByRole("combobox",{name:"本案索引",exact:true}).selectOption(base.split("/").pop()!);
      await expect(panel.getByRole("heading",{name,exact:true})).toBeVisible();
    };
    await open();
    await button("打开版本演变").click();
    await expect(desk.getByLabel("选取第 5 行")).toBeVisible();
    await button("选取第 1 行").click();await button("选取第 5 行").click();
    const versions=desk.getByRole("combobox",{name:"材料类型",exact:true});
    await versions.nth(0).selectOption("release");
    await versions.nth(1).selectOption("delivery");
    await desk.getByLabel("记录说明").nth(1).fill("演练交付单");
    await desk.getByText("前序版本 · 选中 0 个",{exact:true}).last().click();
    await desk.locator("details[open]").getByRole("checkbox",{name:"作品 A · 初版",exact:true}).check();
    await button("追踪片段").click();
    const result=desk.getByRole("region",{name:"片段演变结果"});
    await expect(result).toContainText("函数改名候选",{timeout:15000});
    await expect(result).toContainText("路径变化");
    await expect(result).toContainText("演练交付单");
    await button("对照原文").last().click();
    await expect(result.getByLabel("版本原文")).toContainText("invoice");
    await expect(result.getByLabel("所选原文")).toContainText("dispatch");
    await fits();
    const download=page.waitForEvent("download");
    await button("导出演变 JSON").click();
    expect((await download).suggestedFilename()).toMatch(/^LexFlow-history-.*\.json$/);
    await button("保存追踪记录").click();
    await expect(desk).toContainText("已保存到本机索引");
    await button("开始全仓检索").click();
    await button("追踪 A 片段").first().click({timeout:30000});
    await expect(desk.getByLabel("筛选文件")).toHaveValue("src/fees.py");
    await button("预览并核验").first().click();
    await button("追踪 B 片段").first().click();
    await expect(desk.getByLabel("筛选文件")).toHaveValue("lib/calc.py");
    await add("交付","lib/calc.py",source,"B");
    await open();
    await button("打开版本演变").click();
    await desk.getByText(/已保存追踪 · 1 份/).click();
    await button("回看记录").click();
    await expect(result).toContainText("仅供回看");
    await expect(button("对照原文")).toHaveCount(0);
    await fits();
  }finally{
    await page.request.delete(base);
  }
});
