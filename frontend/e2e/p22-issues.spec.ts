import { expect, test } from "@playwright/test";

test("证据关联按争点保存，读取和版本冲突显式提示", async ({page})=>{
  const id = process.env.LEXFLOW_P22_CASE_ID || "1";
  const path = "**/cases/"+id;
  const evidence = {id:11, name:"交付记录", category:"往来", strength:"medium",
    fact_to_prove:"第一次提交",source_document:"附件一",notes:""};
  let failRead = true;
  let stale = false;
  let saved = {direction:"none",note:"",basis:"a".repeat(64)};
  const positions = (issue:number)=>({
    issue_id:issue, issue_title:issue===8?"交付时间":"项目范围",
    supports:Number(issue===8 && saved.direction==="supports" && !stale),
    refutes:1+Number(issue===8 && saved.direction==="refutes" && !stale),
    pending:Number(issue===8 && (stale || saved.direction==="pending")),
    suggestion:"核对原始文件", missing_evidence:[],
    positions:[{evidence_id:11,stale, ...(issue===9?{direction:"none",note:"",basis:"c".repeat(64)}:
      stale?{direction:"pending",note:"",basis:"b".repeat(64)}:saved)}],
    matches:[{artifact_id:77,name:"已复核函数",direction:"refutes",note:"另有更早版本"}],
  });
  await page.route(path+"/evidences",route=>route.fulfill({json:[evidence]}));
  await page.route(path+"/evidence-proof-chain",route=>route.fulfill({json:[{
    fact_id:23, fact_category:"日期",fact_text:"去年交付",
    supporting_evidence:[],strong_evidence_count:2,linked_issues:[],
  }]}));
  await page.route(path+"/evidence-gaps", route=>failRead?
    route.fulfill({status:500,json:{detail:"暂时无法读取关联"}}):
    route.fulfill({json:[positions(8),positions(9)]}));
  await page.route(path+"/evidence-gaps/8/11", async route=>{
    if(route.request().method()==="OPTIONS") return route.fulfill({status:204});
    expect(route.request().method()).toBe("PUT");
    const body = route.request().postDataJSON();
    if(stale && body.basis!=="b".repeat(64)) return route.fulfill({status:409,json:{detail:"材料或争点已更新，请刷新后复核"}});
    saved = body;
    stale = false;
    return route.fulfill({json:{saved:true}});
  });
  await page.goto("/cases/"+id+"?step=materials");
  const panel = page.getByRole("region",{name:"案件资料与记录"});
  await panel.getByRole("button",{name:"证据链",exact:true}).click();
  await expect(panel.getByRole("alert")).toContainText("读取失败");
  await expect(panel).not.toContainText("暂无证据");
  failRead=false;
  await panel.getByRole("button",{name:"重新读取"}).click();
  const editor = panel.getByRole("group",{name:"交付记录的争点关联"});
  const issue = panel.getByRole("combobox",{name:"关联争点"});
  const direction = editor.getByRole("combobox",{name:"关联方向"});
  const comment = editor.getByRole("textbox",{name:"关联备注"});
  const submit = editor.getByRole("button",{name:"保存关联"});
  await expect(direction).toHaveValue("none");
  await expect(panel.getByRole("link",{name:"查看区间与复核记录"}))
    .toHaveAttribute("href","/software-comparison?case="+id+"&match=77");
  await direction.selectOption("supports");
  await comment.fill("对照签收页");
  await submit.click();
  await expect(panel).toContainText("支持 1");
  expect(saved).toEqual({basis:"a".repeat(64),direction:"supports",note:"对照签收页"});
  await issue.selectOption("9");
  await expect(direction).toHaveValue("none");
  await issue.selectOption("8");
  await expect(comment).toHaveValue("对照签收页");

  stale=true;
  await direction.selectOption("refutes");
  await submit.click();
  await expect(panel.getByRole("alert")).toContainText("请刷新后复核");
  await panel.getByRole("button",{name:"重新读取"}).click();
  await expect(editor).toContainText("旧关联待核实");
  await expect(direction).toHaveValue("pending");
  await expect(comment).toHaveValue("");
  await comment.fill("时间不同，待复核");
  await submit.click();
  await expect(panel).toContainText("已保存为待核实");
  await direction.selectOption("refutes");
  await submit.click();
  await expect(panel).toContainText("反向 2");
  await direction.selectOption("none");
  await editor.getByRole("button",{name:"解除关联"}).click();
  await page.getByRole("alertdialog").getByRole("button",{name:"解除关联"}).click();
  await expect(panel).toContainText("已解除关联");
  expect(saved).toEqual({direction:"none",note:"",basis:"b".repeat(64)});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  await panel.getByRole("button",{name:"证明链",exact:true}).click();
  await expect(panel).toContainText("自动匹配仅提供事实核查线索");
  await expect(panel).not.toContainText("证明链完整");
});
