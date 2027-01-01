import { readFile } from "node:fs/promises";
import { expect, test, type APIResponse, type Locator } from "@playwright/test";

const base="/api/software-comparisons/cases/1";
const initial=[
  "def dispatch(quantity, unit):",
  "    value = quantity * unit + 173",
  "    premium = value // 29",
  "    subtotal = premium * 19 + value",
  "    return subtotal - quantity * 41",
].join("\n");
const delivered=initial.replace("dispatch","invoice").replaceAll("quantity","count");
const repeated=Array.from({length:12},(_,i)=>initial.replace("dispatch","settlement_"+i)).join("\n\n");

async function checked(response:APIResponse){
  expect(response.ok(),response.url()+" "+response.status()).toBeTruthy();
  return response.json();
}

test("演变位置逐项复核，脱敏交付，删索引后从案内回查及撤回",async({page},info)=>{
  test.skip(process.env.LEXFLOW_P5_E2E!=="1","仅在独立演示库中验证 S28");
  test.setTimeout(120_000);
  page.setDefaultTimeout(15_000);
  const name="追踪内部-"+info.project.name+"-"+Date.now();
  const api=page.request;
  const indexId=(await checked(await api.post(base+"/indexes",{data:{name,consent:true}}))).id;
  const url=base+"/indexes/"+indexId;
  const evo=url+"/evolution";
  const artifacts:number[]=[];
  let deleted=false;
  const stage=async(side:string,batch:string,path:string,content:string)=>{
    await checked(await api.post(url+"/stage",{multipart:{side,batch,paths:JSON.stringify([path]),
      files:{name:path.split("/").pop()!,mimeType:"text/plain",buffer:Buffer.from(content)}}}));
  };
  async function trace(path:string,data:unknown){
    // Other projects can share a demo server with one active trace slot.
    let value:Awaited<ReturnType<typeof checked>>;
    const response=await api.post(path,{data});
    if(response.status()!==429)return checked(response);
    await expect.poll(async()=>{
      const next=await api.post(path,{data});
      if(next.status()===429)return false;
      value=await checked(next);
      return true;
    },{timeout:15000}).toBe(true);
    return value;
  }
  const panel=page.getByRole("region",{name:"全仓检索",exact:true});
  const review=panel.getByRole("region",{name:"本案演变复核",exact:true});
  const button=(name:string,scope:Locator=review)=>scope.getByRole("button",{name,exact:true});
  const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  const download=async(label:string,kind:string,id:number)=>{
    const pending=page.waitForEvent("download");
    await button(label).click();
    const file=await pending;
    expect(file.suggestedFilename()).toBe("LexFlow-S28-"+id+"-"+kind+".json");
    return JSON.parse(await readFile(await file.path(),"utf8"));
  };
  try{
    await stage("A","早期版本","source/fees.py",initial);
    await stage("B","交付甲","v1/invoice.py",delivered);
    await stage("B","交付乙","v2/repeated.py",repeated);
    const catalog=await checked(await api.get(evo));
    const versions:Record<string,string>=Object.fromEntries(catalog.versions.map((v:{label:string;id:string})=>[v.label,v.id]));
    const {revision}=catalog;
    const source=(await checked(await api.get(evo+"/files",{params:{revision,version:versions["早期版本"]}}))).items[0];
    const plan={title:name,revision,file_id:source.file_id,digest:source.digest,start:1,end:5,nodes:[
      {id:versions["早期版本"]},
      {id:versions["交付甲"],kind:"delivery",parents:[versions["早期版本"]]},
      {id:versions["交付乙"],kind:"release",parents:[versions["交付甲"]]},
    ]};
    const {sha}=await trace(evo+"/trace",plan);
    await trace(evo+"/save/"+sha,plan);
    // A separate record proves that deletion does not silently copy unretained sources.
    const temporary=await trace(base+"/histories",{index_id:indexId,sha,retained:false,
      selected:[{version:versions["交付甲"],position:0}]});
    artifacts.push(temporary.id);
    await page.goto("/software-comparison");
    await page.getByLabel("关联案件").selectOption("1");
    await button("管理本案索引",panel).click();
    await panel.getByRole("combobox",{name:"本案索引",exact:true}).selectOption(indexId);
    await expect(panel.getByRole("heading",{name,exact:true})).toBeVisible();
    await button("打开版本演变",panel).click();
    await panel.getByText("已保存追踪 · 1 份",{exact:true}).click();
    await button("回看记录",panel).click();
    const timeline=panel.getByRole("region",{name:"片段演变结果"});
    const picks=timeline.getByRole("checkbox",{name:/^选入复核/});
    await expect(picks).toHaveCount(13);
    await expect(timeline.getByRole("checkbox",{name:/^选入复核.*早期版本/})).toHaveCount(0);
    const archive=button("加入本案演变复核",timeline);
    const retain=timeline.getByRole("checkbox",{name:/独立留存锚点/});
    await expect(retain).not.toBeChecked();
    await expect(archive).toBeDisabled();
    for(let i=0;i<12;i++)await picks.nth(i).check();
    await expect(picks.last()).toBeDisabled();
    await button("清空所选位置",timeline).click();
    await picks.first().check();
    await picks.last().check();
    await retain.check();
    await fits();
    const created=page.waitForResponse(r=>r.url().endsWith("/software-comparisons/cases/1/histories")&&r.request().method()==="POST");
    await archive.click();
    const response=await created;
    expect(response.ok()).toBeTruthy();
    const record=await response.json();
    artifacts.push(record.id);
    expect(response.request().postDataJSON()).toEqual({index_id:indexId,sha,retained:true,
      selected:[{version:versions["交付甲"],position:0},{version:versions["交付乙"],position:11}]});
    await expect(review).toContainText("证据 #"+record.id+" · S28 · "+name);
    await expect(button("下载脱敏复核单")).toBeDisabled();
    const reviewer=review.getByRole("textbox",{name:"演变复核人"});
    const note=review.getByRole("textbox",{name:"演变复核理由与限制"});
    const save=button("保存演变复核决定");
    await reviewer.fill("内部复核员");
    await note.fill("限定为交付版本中所选两处的对应观察");
    await review.getByRole("combobox",{name:"来源解释"}).selectOption("expression");
    await expect(save).toBeDisabled();
    await button("查看原文并复验").click();
    await expect(review.getByLabel("锚点原文")).toContainText("dispatch");
    await expect(review.getByLabel("目标原文")).toContainText("invoice");
    await review.getByRole("checkbox",{name:/已核对第 1 处/}).check();
    await expect(save).toBeDisabled();
    await button("查看下一处原文").click();
    await expect(review.getByLabel("目标原文")).toContainText("settlement_11");
    await review.getByRole("checkbox",{name:/已核对第 2 处/}).check();
    const issue=review.getByRole("combobox",{name:"关联本案争点"});
    if(await issue.count()){
      await issue.selectOption({index:1});
      await expect(save).toBeDisabled();
      await review.getByRole("combobox",{name:"证明方向"}).selectOption("supports");
    }
    await fits();
    await save.click();
    const link=review.getByRole("link",{name:"引用演变到律师初稿"});
    await expect(link).toHaveAttribute("href","/counsel?case=1&evidence="+record.id);
    const result=await download("下载脱敏复核单","public",record.id);
    expect(result.statement.schema).toBe("lexflow.history.statement.v1");
    expect(result.statement.positions).toHaveLength(2);
    expect(JSON.stringify(result)).not.toMatch(/追踪内部|内部复核员|交付甲|所选两处|\.py|settlement_|dispatch|invoice/);
    expect(JSON.stringify(result)).not.toContain(source.digest);
    const report=await download("下载内部明细","report",record.id);
    expect(report.reviews.at(-1).checked).toEqual([0,1]);
    expect(report.report.hits[1].path).toBe("v2/repeated.py");
    await button("删除索引",panel).click();
    const dialog=page.getByRole("alertdialog");
    await expect(dialog).toContainText("#"+record.id);
    await dialog.getByRole("button",{name:"确认删除",exact:true}).click();
    await expect(panel.getByRole("heading",{name,exact:true})).toHaveCount(0);
    deleted=true;
    await page.goto("/software-comparison?case=1&history="+record.id);
    await expect(review.getByRole("combobox",{name:"演变证据记录"})).toHaveValue(String(record.id));
    await button("查看原文并复验").click();
    await expect(review.getByLabel("目标原文")).toContainText("invoice");
    await expect(link).toBeVisible();
    await reviewer.fill("复核员乙");
    await note.fill("需补充版本来源");
    await review.getByRole("combobox",{name:"演变复核决定"}).selectOption("rejected");
    await save.click();
    await dialog.getByRole("button",{name:"确认撤回采纳"}).click();
    await expect(review).toContainText("已排除或撤回");
    await expect(link).toHaveCount(0);
    await expect(button("下载脱敏复核单")).toBeDisabled();
    await expect(review).toContainText("内部复核员");
    await review.getByRole("combobox",{name:"演变证据记录"}).selectOption(String(temporary.id));
    await expect(review).toContainText("未独立留存源码");
    await expect(button("查看原文并复验")).toHaveCount(0);
    await review.getByText(/原件摘要及补交复验/).click();
    const uploads=review.locator('input[type="file"]');
    await expect(uploads).toHaveCount(2);
    for(const [i,text] of Array.from([initial,delivered].entries())){
      await uploads.nth(i).setInputFiles({name:"check"+i+".py",mimeType:"text/plain",buffer:Buffer.from(text)});
    }
    await button("仅复验本次原件").click();
    await expect(review).toContainText("演变区间与归档一致");
    await expect(button("查看原文并复验")).toHaveCount(0);
    await fits();
  }finally{
    for(const id of artifacts)await api.delete("/api/evidence-artifacts/"+id);
    if(!deleted)await api.delete(url);
  }
});
