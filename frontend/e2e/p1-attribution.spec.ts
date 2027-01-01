import { execFileSync } from "node:child_process";
import { test, expect } from "@playwright/test";

const shared = [
  "function computeTotal(order, coefficient) {",
  "  const subtotal = order.subtotal * coefficient;",
  "  const grand = order.base + subtotal;",
  "  return grand - order.rebate;",
  "}",
].join("\n");

function archive(side: string, suffix: string) {
  const upstream = side === "共同上游";
  const files = {
    "package.json": JSON.stringify(upstream ? {name: "money",version: "1.2.3"} : {name:"store",dependencies:{money:"^1.2.0"}}),
    "NOTICE": "Copyright 2025 Example Project",
    "src/order.js": shared + (upstream ? "" : "\nfunction balance(item) {\n  const rate = item.tax / 2;\n  return rate + item.extra;\n}"),
    ...(!upstream && {"package-lock.json":JSON.stringify({lockfileVersion:3,packages:{"":{dependencies:{money:"^1.2.0"}},"node_modules/money":{version:"1.2.3"}}})}),
    "LICENSE": "MIT License",
  };
  const buffer = execFileSync(process.env.LEXFLOW_PYTHON || "python", ["-c", [
    "import zipfile,io,json,sys",
    "data=io.BytesIO()",
    "with zipfile.ZipFile(data,'w') as z:",
    "    for path,content in json.load(sys.stdin).items(): z.writestr(path,content)",
    "    z.comment=sys.argv[1].encode()",
    "sys.stdout.buffer.write(data.getvalue())",
  ].join("\n"), suffix], {input:JSON.stringify(files)});
  return { name: suffix+".zip", mimeType:"application/zip", buffer };
}

test("核对依赖、三方归因、调整和重新采纳交付", async ({ page }, info) => {
  test.skip(process.env.LEXFLOW_P1_E2E !== "1", "仅在独立的本地演示库执行");
  test.setTimeout(75000);
  const click = (name: string) => page.getByRole("button",{name,exact:true}).click();
  const panel = page.getByRole("region",{name:"组件与共同上游"});
  const fits = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await page.goto("/software-comparison");
  await page.getByLabel("关联案件").selectOption({index:1});
  const roles = ["作品 A","作品 B","共同上游"];
  for (let i=0; i<roles.length; i++) {
    const role = roles[i];
    await page.getByLabel("选择"+role,{exact:true}).setInputFiles(archive(role,info.project.name+"-"+Date.now()+"-"+i));
  }
  await page.getByRole("checkbox",{name:/组件与上游归因/}).check();
  await click("比较并归档");
  await click("核对组件与来源");
  await expect(panel).toContainText("自动规则可扣 4 行");
  await expect(panel.locator("pre")).toHaveCount(3);
  await fits();
  await click("组件清单");
  await page.getByLabel("搜索组件").fill("money");
  await expect(panel).toContainText("1.2.3");
  await expect(panel).toContainText("未见安装文件");
  await click("许可与版权");
  await expect(panel).toContainText("Example Project");
  await fits();
  await click("证据复核");
  await page.getByLabel("复核意见",{exact:true}).fill("核对上游。");
  await click("采纳当前解释");
  await expect(page.getByRole("link",{name:"去写律师建议"})).toBeVisible();
  await click("架构与来源");
  await page.getByLabel("调整理由").fill("需要补充来源记录");
  await click("保留此区间");
  await expect(panel.getByRole("button",{name:"恢复自动扣除"})).toBeVisible();
  await expect(panel).toContainText("人工调整 1 次");
  await click("调整记录");
  await expect(panel).toContainText("需要补充来源记录");
  await fits();
  await click("报告交付");
  await expect(page.getByRole("button",{name:"下载案件交付包"})).toBeDisabled();
  await click("证据复核");
  await page.getByRole("button",{name:/查看其余/}).click();
  await expect(page.getByText(/共同源码 7 行，上游扣除 0 行，保留待核 7 行/).first()).toBeVisible();
  await click("采纳当前解释");
  await expect(page.getByRole("link",{name:"去写律师建议"})).toBeVisible();
  await click("报告交付");
  const [file] = await Promise.all([page.waitForEvent("download"),click("下载案件交付包")]);
  expect(await file.failure()).toBeNull();
  expect(file.suggestedFilename()).toMatch(/\.zip$/);
});
