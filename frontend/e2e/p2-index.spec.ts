import { execFileSync } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

const source = Array.from({length:11},(_,i)=>[
  "def compute_"+i+"(qty, price):",
  "    subtotal = qty * price + "+(1000+i),
  "    tax = subtotal * "+(250+i)+" - price",
  "    total = subtotal * "+(85+i)+" + tax",
  "    return total + qty // "+(13+i),
].join("\n")).join("\n\n");

function archive() {
  const buffer = execFileSync(process.env.LEXFLOW_PYTHON || "python", ["-c", [
    "import io,sys,zipfile",
    "out=io.BytesIO()",
    "with zipfile.ZipFile(out,'w') as z:",
    "    z.writestr('before/order.py',sys.stdin.buffer.read())",
    "sys.stdout.buffer.write(out.getvalue())",
  ].join("\n")],{input:source});
  return {name:"original.zip",mimeType:"application/zip",buffer};
}

test("全仓检索保留同案索引，跨批找回移动的函数并核验原文",async({page},info)=>{
  test.skip(process.env.LEXFLOW_P2_E2E!=="1","仅在独立的本地演示库执行");
  test.setTimeout(120_000);
  const name="P2-"+info.project.name+"-"+Date.now();
  const panel=page.getByRole("region",{name:"全仓检索",exact:true});
  const button=(label:string)=>panel.getByRole("button",{name:label,exact:true});
  const field=(label:string)=>panel.getByRole(["本案索引","材料归属","添加方式"].includes(label) ? "combobox" : "textbox",{name:label,exact:true});
  const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  const folder=await mkdtemp(join(tmpdir(),"lexflow-index-"));
  try {
    await writeFile(join(folder,"moved.py"),source);
    await writeFile(join(folder,"ignored.md"),"ignored");
    // The browser must split the directory without losing the final file.
    for(let i=0;i<240;i++) await writeFile(join(folder,"z"+i+".py"),"version = 42\n");
    await page.goto("/software-comparison");
    await expect(button("管理本案索引")).toBeDisabled();
    await page.getByLabel("关联案件").selectOption({index:1});
    await button("管理本案索引").click();
    await expect(field("本案索引")).toBeEnabled();
    await field("本案索引").selectOption("");
    await field("索引名称").fill(name);
    await expect(button("创建索引")).toBeDisabled();
    await panel.getByRole("checkbox",{name:"我同意在本机保存本案源码"}).check();
    await button("创建索引").click();
    await expect(panel.getByRole("heading",{name})).toBeVisible();

    await field("添加方式").selectOption("github");
    await expect(panel.getByLabel("公开仓库、分支或提交链接")).toBeVisible();
    await field("添加方式").selectOption("zip");
    await field("批次名称").fill("part-01");
    await panel.locator('input[accept=".zip"]').setInputFiles(archive());
    await button("加入批次").click();
    await expect(panel.getByText("作品 A · part-01",{exact:true})).toBeVisible();
    await expect(button("开始全仓检索")).toBeDisabled();
    await field("材料归属").selectOption("B");
    await field("添加方式").selectOption("directory");
    await field("批次名称").fill("part-27");
    await panel.locator('input[webkitdirectory]').setInputFiles(folder);
    await expect(panel).toContainText("可加入 241 份 · 跳过 1 份 · 分为 2 批");
    await button("加入批次").click();
    await expect(panel.getByText("作品 B · part-27-002",{exact:true})).toBeVisible({timeout:20000});
    await fits();

    await button("开始全仓检索").click();
    await expect(panel.getByText("检索完成",{exact:true})).toBeVisible({timeout:45000});
    await expect(panel).toContainText("跨批候选 · 11 项");
    await button("下一页").click();
    await expect(panel).toContainText("第 2 / 2 页");
    await button("上一页").click();
    await expect(panel).toContainText("第 1 / 2 页");
    const query=panel.getByRole("searchbox",{name:"批次、路径或函数名"});
    const state=panel.getByRole("combobox",{name:"核验状态"});
    await query.fill("compute_10");
    await state.selectOption("verified");
    await button("筛选候选").click();
    await expect(panel).toContainText("跨批候选 · 1 项");
    await expect(panel).toContainText("compute_10 · A / part-01");
    await query.fill("moved.py");
    await state.selectOption("empty");
    await button("筛选候选").click();
    await expect(panel).toContainText("没有符合条件的结果");
    await button("清空筛选").click();
    await expect(query).toHaveValue("");
    await expect(state).toHaveValue("all");
    await expect(panel).toContainText("跨批候选 · 11 项");
    await button("预览并核验").first().click();
    const preview=panel.getByRole("region",{name:"原件核验"});
    await expect(preview).toContainText("对应词元");
    await expect(preview).toContainText("before/order.py");
    await expect(preview).toContainText("moved.py");
    await expect(preview.locator("pre")).toHaveCount(2);
    await expect(preview.locator('[data-hit="true"]').first()).toBeVisible();
    if (process.env.LEXFLOW_P2_MODEL==="1") {
      await button("本地语义重排").first().click();
      await expect(panel).toContainText("jinaai/jina-embeddings-v2-base-code",{timeout:50000});
      await button("恢复指纹排序").click();
    }
    await fits();
    const [report]=await Promise.all([page.waitForEvent("download"),button("下载检索报告 JSON").click()]);
    expect(await report.failure()).toBeNull();
    expect(report.suggestedFilename()).toMatch(/\.json$/);

    await button("收起索引").click();
    await button("管理本案索引").click();
    await expect(field("本案索引")).toBeEnabled();
    await field("本案索引").selectOption({label:name+" · 检索完成"});
    await panel.getByText("追加或替换材料",{exact:true}).click();
    await field("材料归属").selectOption("B");
    await field("批次名称").fill("part-27");
    for(let i=0;i<240;i++) await rm(join(folder,"z"+i+".py"));
    await panel.locator('input[webkitdirectory]').setInputFiles(folder);
    await button("加入批次").click();
    await page.getByRole("alertdialog").getByRole("button",{name:"确认替换"}).click();
    await expect(panel.getByText("作品 B · part-27",{exact:true})).toBeVisible();
    await expect(panel.getByText("作品 B · part-27-002",{exact:true})).toHaveCount(0);
    await expect(panel.getByText("作品 B · part-27-001",{exact:true})).toHaveCount(0);
    await expect(button("下载检索报告 JSON")).toHaveCount(0);
    await button("移除作品 B批次 part-27").click();
    await page.getByRole("alertdialog").getByRole("button",{name:"确认移除"}).click();
    await expect(panel.getByText("作品 B · part-27",{exact:true})).toHaveCount(0);
    await button("删除索引").click();
    await page.getByRole("alertdialog").getByRole("button",{name:"确认删除"}).click();
    await expect(panel.getByRole("heading",{name})).toHaveCount(0);
    await fits();
  } finally {
    await rm(folder,{recursive:true,force:true});
  }
});
