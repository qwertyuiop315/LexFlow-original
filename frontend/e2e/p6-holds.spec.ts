import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import {expect,test,type APIRequestContext} from "@playwright/test";
import {setupHistory} from "./p6-fixture";

async function adoptLaw(request:APIRequestContext, caseId:number, issueId:number, previous=0){
  const base="/api/cases/"+caseId+"/software-research";
  const overview=await request.get(base);
  expect(overview.ok()).toBe(true);
  const {basis}=(await overview.json()).issues.find((i:{issue_id:number})=>i.issue_id===issueId);
  const search={basis,query:"软件开发者可供选用的表达方式有限"};
  const response=await request.post(base+"/"+issueId+"/search",{data:search});
  expect(response.ok()).toBe(true);
  const passage=(await response.json()).items.find((s:{id:string})=>s.id==="sw-29");
  const adopted=await request.post(base+"/"+issueId+"/reviews",{data:{
    ...search,source_id:passage.id,version_key:passage.version_key,previous,
    reviewer:"复核岗",note:"仅限演练，核查不同实现的限制。",direction:"supports",confirmed:true,
  }});
  expect(adopted.ok(),await adopted.text()).toBe(true);
  return (await adopted.json()).id as number;
}

test("撤回后保留手改全文，按新证据与新研究重核，重新出稿留档",async({page})=>{
  test.skip(process.env.LEXFLOW_P6_E2E!=="1","只在独立验收库写入");
  test.setTimeout(120000);
  const f=await setupHistory(page.request);
  const button=(name:string|RegExp)=>page.getByRole("button",{name,exact:typeof name==="string"});
  const choose=page.getByRole("checkbox",{name:"用于本次起草"});
  const evidence=page.getByRole("region",{name:"已采纳证据"}).getByRole("checkbox");
  const editor=page.getByLabel("初稿正文");
  const approve=page.getByRole("checkbox",{name:/我已复核以上对外稿/});
  const saved=page.getByText(/^版本 #\d+ · 已保存$/);
  const scope=page.getByRole("region",{name:"待重核稿对照"});
  const mark="本段为手工修订，约定通过演练系统回复。";
  try{
    const law=await adoptLaw(page.request,f.caseId,f.issueId);
    const start="/counsel?case="+f.caseId+"&evidence="+f.artifactId;
    await page.goto(start);
    await expect(evidence).toBeChecked();
    await button("打开争点研究").click();
    await choose.check();
    await page.getByLabel("初稿类型").selectOption("letter");
    for(const [name,value] of [["委托方","演练甲"],["相对方","演练乙"],["事实陈述","双方展示的软件功能接近。"],["委托目标或具体请求","请提供开发记录。"]]){
      await page.getByLabel(name,{exact:true}).fill(value);
    }
    await button("生成律师建议").click();
    await button(/^确认方向并起草/).click();
    await expect(editor).toHaveValue(/S28/);
    await expect(editor).toHaveValue(/第二十九条/);
    const original=(await editor.inputValue()).replaceAll(/【待[^】]+】/g,"（演练）");
    await editor.fill(original);
    await button("保存到本案").click();
    await expect(saved).toBeVisible();
    const first=(await saved.innerText()).split(" · ")[0];
    const text="\n"+original+"\n\n"+mark+"\n";
    await editor.fill(text);
    await button("出稿前检查").click();
    await approve.check();
    await f.withdraw();
    const denied=page.waitForResponse(r=>r.url().endsWith("/counsel/release")&&r.status()===409);
    await button("导出对外稿 Word").click();
    await denied;
    await expect(page.getByText("证据版本 · 需重核",{exact:true})).toBeVisible();
    await expect(editor).toHaveValue(text);
    await expect(approve).toHaveCount(0);
    await expect(button("导出对外稿 Word")).toBeDisabled();
    const response=page.waitForResponse(r=>r.url().endsWith("/holds")&&r.request().method()==="POST");
    await button("暂存待重核稿").click();
    const pending=await (await response).json();
    expect(pending.text).toEqual(text);
    expect("approved" in pending).toBe(false);
    expect(pending.available.selections).toEqual([]);
    expect(pending.available.research).toEqual([]);
    expect(pending.impacts.map((i:{kind:string})=>i.kind)).toEqual(["evidence","research"]);
    await expect(page.getByText("待重核稿 #"+pending.id+" · 已暂存",{exact:true})).toBeVisible();

    // Editing after explicit preservation must still activate dirty-state guards.
    await editor.fill(text+"这句仍未保存。");
    await page.getByLabel("选择案件").selectOption("");
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await button("取消").click();
    await expect(editor).toHaveValue(text+"这句仍未保存。");
    await editor.fill(text);
    const review=await f.approve();
    expect(review).not.toBe(f.reviewId);
    await adoptLaw(page.request,f.caseId,f.issueId,law);
    await page.reload();
    await page.getByText("本案待重核稿",{exact:true}).click();
    await button("打开待重核稿").click();
    await expect(scope).toBeVisible();
    await expect(evidence).not.toBeChecked();
    await expect(page.getByLabel("初稿类型")).toBeDisabled();
    await expect(editor).toHaveCount(0);
    await expect(scope.getByLabel("待重核原文")).toContainText(mark);
    for(const ref of pending.impacts){
      expect(ref.lines.length).toBeGreaterThan(0);
      for(const n of ref.lines){
        const affected=scope.locator("#hold-line-"+n);
        await expect(affected).toHaveAttribute("data-impact","true");
        await expect(affected).toContainText(text.split("\n")[n-1]);
      }
    }
    await evidence.check();
    await button("打开争点研究").click();
    await expect(choose).not.toBeChecked();
    await choose.check();
    await button("核对新材料").click();
    const accept=button("保留全文继续编辑");
    await expect(accept).toBeDisabled();
    await expect(scope.getByText(/新材料　证据/)).toContainText("复核 #"+review);
    await scope.getByRole("checkbox",{name:/我已核对本次选材/}).check();
    await accept.click();
    await expect(editor).toHaveValue(text);
    await expect(approve).toHaveCount(0);
    await expect(button("导出对外稿 Word")).toBeDisabled();
    await expect(scope.getByText(/正文第 .*证据/).first()).toBeVisible();
    await button("保存到本案").click();
    await expect(saved).toBeVisible();
    expect(await saved.innerText()).not.toContain(first+" ·");
    await button("出稿前检查").click();
    await expect(page.getByLabel("对外稿预览")).toContainText(mark);
    await approve.check();
    const download=page.waitForEvent("download");
    await button("导出对外稿 Word").click();
    const received=await download;
    const digest=createHash("sha256").update(await readFile(await received.path())).digest("hex");
    await expect(page.getByLabel("出稿留档结果")).toContainText(digest);
    await page.getByRole("link",{name:"查看台账",exact:true}).click();
    await expect(button("收起出稿台账")).toBeVisible();

    // The original formal version remains readable and can itself enter the hold flow.
    await page.getByText("本案初稿历史",{exact:true}).click();
    const row=page.locator("article").filter({has:page.getByText("律师函 · "+first,{exact:true})});
    await row.getByRole("button",{name:"查看原文"}).click();
    await button("转存为待重核稿").click();
    await expect(scope.getByLabel("待重核原文")).not.toContainText(mark);
    await expect(scope.getByLabel("待重核原文")).toContainText("S28");
    await expect(button("导出对外稿 Word")).toHaveCount(0);
    await button("退出重核").click();
    await expect(scope).toHaveCount(0);
    await page.goto(start+"&ledger=1");
    await expect(evidence).not.toBeChecked();
    await expect(page.getByText(/入口所指证据未通过/)).toHaveCount(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  }finally{
    await f.cleanup();
  }
});
