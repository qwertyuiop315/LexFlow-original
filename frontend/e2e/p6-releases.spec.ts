import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { setupHistory } from "./p6-fixture";

test("出稿台账保留实际正文，按文件和撤回复核反查，登记送达及作废",async({page})=>{
  test.skip(process.env.LEXFLOW_P6_E2E!=="1","仅供独立演示库执行");
  test.setTimeout(120_000);
  page.setDefaultTimeout(15000);
  const f=await setupHistory(page.request);
  const button=(name:string)=>page.getByRole("button",{name,exact:true});
  const ledger=page.getByRole("region",{name:"对外出稿台账"});
  const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  const marker="请一并核对签收材料。";
  try{
    await page.goto("/counsel?case="+f.caseId+"&evidence="+f.artifactId);
    await expect(page.getByRole("region",{name:"已采纳证据"}).getByRole("checkbox")).toBeChecked();
    await button("打开出稿台账").click();
    await expect(ledger).toContainText("本案还没有对外出稿");
    await page.getByLabel("初稿类型").selectOption("claim");
    await page.getByLabel("委托方",{exact:true}).fill("演练甲");
    await page.getByLabel("相对方",{exact:true}).fill("演练乙");
    await page.getByLabel("事实陈述").fill("双方均提交了软件交付记录。");
    await page.getByLabel("委托目标或具体请求").fill("核实双方各自的开发记录。");
    await button("生成律师建议").click();
    await page.getByRole("button",{name:/^确认方向并起草/}).click();
    const text=page.getByLabel("初稿正文",{exact:true});
    await expect(text).toHaveValue(/S28/);
    const saved=(await text.inputValue()).replaceAll(/【待[^】]+】/g,"（示例）");
    await text.fill(saved);
    await button("保存到本案").click();
    await expect(page.getByText(/^版本 #\d+ · 已保存$/)).toBeVisible();
    await text.fill(saved.replace("软件交付记录。","软件交付记录。"+marker));
    await button("出稿前检查").click();
    await expect(page.getByRole("article",{name:"对外稿预览"})).toContainText(marker);
    await page.getByRole("checkbox",{name:/我已复核以上对外稿/}).check();
    const [file,response]=await Promise.all([
      page.waitForEvent("download"),
      page.waitForResponse(r=>r.url().endsWith("/counsel/release")&&r.request().method()==="POST"),
      button("导出对外稿 Word").click(),
    ]);
    const {release}=await response.json();
    const binary=await readFile(await file.path());
    const digest=createHash("sha256").update(binary).digest("hex");
    expect(release.docx_sha256).toBe(digest);
    const row=ledger.getByRole("article",{name:"出稿 #"+release.id,exact:true});
    await expect(row).toContainText("已生成");
    await expect(row).toContainText(digest);
    const sent:string[]=[];
    const monitor=(req:import("@playwright/test").Request)=>{
      if(req.url().includes("/releases"))sent.push(req.method()+" "+req.url());
    };
    page.on("request",monitor);
    const picker=ledger.locator('input[type="file"]');
    const local={name:"local-only-sensitive.docx",mimeType:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"};
    await picker.setInputFiles({...local,buffer:Buffer.concat([binary,Buffer.from("changed")])});
    await expect(ledger).toContainText("没有符合条件的出稿");
    await picker.setInputFiles({...local,buffer:binary});
    await expect(row).toBeVisible();
    await expect(ledger.getByLabel("Word 文件 SHA-256")).toHaveValue(digest);
    page.off("request",monitor);
    expect(sent.length).toBeGreaterThanOrEqual(2);
    for(const request of sent){
      expect(request).toContain("GET ");
      expect(request).toContain("docx_sha256=");
      expect(request).not.toContain(local.name);
    }
    await button("查看出稿与登记").click();
    const actual=row.getByRole("article",{name:"实际出稿正文"});
    await expect(actual).toContainText(marker);
    await expect(actual).not.toContainText("S28");
    await expect(row.getByRole("region",{name:"出稿时的引用"})).toContainText("复核 #"+f.reviewId);
    const submit=async(status:string,note:string)=>{
      await row.getByLabel("登记事项").selectOption(status);
      await row.getByLabel("登记人").fill("演练经办人");
      await row.getByLabel("登记说明").fill(note);
      if(status==="void"){
        await button("登记作废").click();
        await page.getByRole("alertdialog").getByRole("button",{name:"确认作废出稿"}).click();
      }else await button("保存登记").click();
      await expect(row.getByRole("region",{name:"人工登记历史"})).toContainText(note);
    };
    await expect(button("保存登记")).toBeDisabled();
    await submit("sent","纸件寄送记录");
    await expect(row).toContainText("已发送");
    await fits();

    // Leave the draft unmodified for navigation. The exported text must still be B.
    await text.fill(saved);
    await f.withdraw();
    // Follow the old approval specifically, rather than the withdrawal.
    await page.goto("/software-comparison?case="+f.caseId+"&history="+f.artifactId);
    const origin=page.getByRole("region",{name:"本案演变复核"});
    const back=origin.getByRole("link",{name:"反查复核 #"+f.reviewId+" 的出稿",exact:true});
    const destination="/counsel?case="+f.caseId+"&evidence="+f.artifactId+"&ledger=1&review="+f.reviewId;
    await expect(back).toHaveAttribute("href",destination);
    await page.goto(destination);
    await expect(ledger.getByLabel("证据编号")).toHaveValue(String(f.artifactId));
    await expect(ledger.getByLabel("证据复核号")).toHaveValue(String(f.reviewId));
    await expect(row).toContainText("依据有变化");
    await expect(row).toContainText("已撤回");
    await ledger.getByLabel("仅受影响").check();
    await button("筛选出稿").click();
    await expect(ledger).toContainText(/仅受影响\s+已列出 1 份/);
    await button("查看出稿与登记").click();
    await expect(actual).toContainText(marker);
    await expect(row).toContainText("纸件寄送记录");
    await expect(row).toContainText("补登以往发送或送达");
    await submit("delivered","补录当时签收情况");
    await expect(row).toContainText("本稿仍显示已送达");
    await submit("sent","补登较早的寄送凭据");
    await expect(ledger).toContainText("已登记出稿 #"+release.id+" · 已发送（当前状态仍为已送达）");
    await expect(row.locator('span[data-state="delivered"]')).toHaveText("已送达");
    await submit("void","原依据已撤回，停止使用此版");
    await expect(row).toContainText("已作废，登记已结束");
    await expect(button("保存登记")).toHaveCount(0);
    await fits();
    await page.reload();
    await expect(row).toContainText("已作废");
    await button("查看出稿与登记").click();
    await expect(row.getByRole("region",{name:"人工登记历史"})).toContainText("补录当时签收情况");
    await expect(row.getByLabel("登记人")).toHaveCount(0);
    await ledger.getByLabel("证据复核号").fill(String(f.reviewId+1));
    await button("筛选出稿").click();
    await expect(ledger).toContainText("没有符合条件的出稿");
    await button("清空筛选").click();
    await expect(row).toBeVisible();
    await ledger.getByLabel("争点编号").fill(String(f.issueId));
    await button("筛选出稿").click();
    await expect(ledger).toContainText("争点 #"+f.issueId+"　已列出 1 份");
    await ledger.getByLabel("法源复核号").fill("1");
    await button("筛选出稿").click();
    await expect(ledger).toContainText("没有符合条件的出稿");
    await button("清空筛选").click();
    await fits();
  }finally{
    await f.cleanup();
  }
});
