import { expect,test } from "@playwright/test";
import { setupHistory } from "./p6-fixture";

test("按争点保存复核集合，刷新后用于起草，撤回使集合停用",async({page})=>{
  test.skip(process.env.LEXFLOW_P6_E2E!=="1"||process.env.LEXFLOW_P8_E2E!=="1","需要一次性复核库");
  test.setTimeout(90000);
  const f=await setupHistory(page.request);
  const panel=page.getByRole("region",{name:"争点引用集合"});
  const button=(name:string)=>panel.getByRole("button",{name,exact:true});
  const evidence=page.getByRole("region",{name:"已采纳证据"}).getByRole("checkbox");
  try{
    await page.goto("/counsel?case="+f.caseId);
    await button("打开引用集合").click();
    await panel.getByText(/^争点 #/).click();
    await panel.getByRole("checkbox",{name:/支持证据/}).check();
    await button("保存引用集合").click();
    await expect(panel.getByText(/已保存集合/)).toBeVisible();
    await page.reload();
    await button("打开引用集合").click();
    await panel.getByRole("checkbox",{name:/使用集合/}).check();
    await expect(evidence).not.toBeChecked();
    // Simulate a delayed import while the user changes the external selection.
    await evidence.check();
    let release!: () => void;
    const gate=new Promise<void>(resolve=>{release=resolve;});
    await page.route("**/collections/resolve",async route=>{
      const response=await route.fetch();
      await gate;
      await route.fulfill({response});
    },{times:1});
    const pending=page.waitForRequest("**/collections/resolve");
    await button("核验并替换起草选择").click();
    await pending;
    try{await evidence.uncheck();}finally{release();}
    await expect(panel.getByRole("alert")).toContainText("已保留当前选择");
    await expect(evidence).not.toBeChecked();
    await button("核验并替换起草选择").click();
    await expect(evidence).toBeChecked();
    for(const [name,value] of [["委托方","甲方"],["相对方","乙方"],["事实陈述","双方提交了交付材料。"],["委托目标或具体请求","核对记录。"]]){
      await page.getByLabel(name,{exact:true}).fill(value);
    }
    await page.getByRole("button",{name:"生成律师建议",exact:true}).click();
    await page.getByRole("button",{name:/^确认方向并起草/}).click();
    await expect(page.getByLabel("初稿正文")).toHaveValue(/S28/);
    const editor=page.getByLabel("初稿正文");
    const edited=(await editor.inputValue())+"律师手动保留这一段。";
    await editor.fill(edited);
    await expect(button("核验并替换起草选择")).toBeDisabled();
    await f.withdraw();
    await button("刷新集合").click();
    await expect(panel.getByText(/^争点 #.*需重核/)).toBeVisible();
    await expect(panel.getByRole("checkbox",{name:/使用集合/})).toHaveCount(0);
    await expect(editor).toHaveValue(edited);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
  }finally{await f.cleanup();}
});
