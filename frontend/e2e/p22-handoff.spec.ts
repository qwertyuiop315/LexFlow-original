import { execFileSync } from "node:child_process";
import { expect, test } from "@playwright/test";

function snapshot(n:number) {
  const source="def fees(gross, fee):\n    net = gross - fee\n    premium = net // 13\n    return (net + premium) * 7 - fee\n";
  const buffer=execFileSync(process.env.LEXFLOW_PYTHON||"python",["-c",[
    "import io,sys,zipfile",
    "b,src=io.BytesIO(),sys.stdin.buffer.read()",
    "with zipfile.ZipFile(b,'w') as z:",
    "    for i in range("+n+"):z.writestr('part'+str(i)+'/fees.py',src)",
    "sys.stdout.buffer.write(b.getvalue())",
  ].join("\n")],{input:source});
  return {name:"batch.zip",mimeType:"application/zip",buffer};
}

test("第四个候选经过人工采纳和删除临时索引仍可复核并用于初稿",async({page},info)=>{
  test.skip(process.env.LEXFLOW_P2_E2E!=="1","只在独立演示案件中运行");
  test.setTimeout(90000);
  await page.goto("/software-comparison");
  const panel=page.getByRole("region",{name:"全仓检索",exact:true});
  const action=(name:string)=>panel.getByRole("button",{name,exact:true});
  const select=(name:string)=>panel.getByRole("combobox",{name,exact:true});
  const name="区间交付-"+info.project.name+"-"+Date.now();
  await page.getByLabel("关联案件").selectOption({index:1});
  await action("管理本案索引").click();
  await expect(select("本案索引")).toBeEnabled();
  await select("本案索引").selectOption("");
  await panel.getByRole("textbox",{name:"索引名称"}).fill(name);
  await panel.getByRole("checkbox",{name:"我同意在本机保存本案源码"}).check();
  await action("创建索引").click();
  await expect(panel.getByRole("heading",{name})).toBeVisible();
  for(const side of ["A","B"]){
    await select("材料归属").selectOption(side);
    await select("添加方式").selectOption("zip");
    await panel.getByRole("textbox",{name:"批次名称"}).fill(side+"01");
    await panel.locator('input[accept=".zip"]').setInputFiles(snapshot(side==="A"?1:4));
    await action("加入批次").click();
    await expect(panel.getByText("作品 "+side+" · "+side+"01",{exact:true})).toBeVisible();
  }
  await action("开始全仓检索").click();
  await action("预览并核验").nth(3).click();
  await expect(panel).toContainText("共 4 对候选 · 自动核验 1 对 · 按需核验 1 对 · 未核验 2 对");
  await expect(action("仅下载初始自动报告")).toBeVisible();
  await panel.getByRole("checkbox",{name:/独立留存 A/}).check();
  await action("加入本案复核").click();
  const review=page.getByRole("region",{name:"全仓区间复核"});
  // An older record may also have rank 4. Wait for this run's form.
  await expect(review).toContainText(name+" · 材料版本");
  await expect(review).toContainText("原指纹排序第 4 名");
  await review.getByRole("textbox",{name:"复核人",exact:true}).fill("测试复核人");
  await review.getByRole("textbox",{name:"复核理由与限制"}).fill("仅确认指定的对应区间");
  await action("保存复核决定").click();
  const link=review.getByRole("link",{name:"引用到律师初稿"});
  await expect(link).toBeVisible();
  await action("删除索引").click();
  await page.getByRole("alertdialog").getByRole("button",{name:"确认删除"}).click();
  await expect(panel.getByRole("heading",{name})).toHaveCount(0);
  await action("回看并复验").click();
  await expect(review).toContainText("原件 B · 复验一致");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  await link.click();
  await page.getByLabel("初稿类型").selectOption("claim");
  await page.getByLabel("委托方",{exact:true}).fill("甲公司");
  await page.getByLabel("相对方",{exact:true}).fill("乙公司");
  await page.getByLabel("事实陈述").fill("两份材料尚需核实。");
  await page.getByLabel("委托目标或具体请求").fill("确认对应情况。");
  await page.getByRole("button",{name:"生成律师建议"}).click();
  await page.getByRole("button",{name:/^确认方向并起草/}).click();
  const editor=page.getByLabel("初稿正文");
  await expect(editor).toHaveValue(/S27.*已定位对应区间 1 段/);
  await editor.fill((await editor.inputValue()).replace("区间 1 段","区间 8 段"));
  await page.getByRole("button",{name:"出稿前检查"}).click();
  await expect(page.getByText("技术事实 · 数值或指标不符")).toBeVisible();
});
