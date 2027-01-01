import { test, expect } from "@playwright/test";

test("软件改写定位、归档采纳、律师函逐行核对与 Word 导出", async ({ page }, info) => {
  test.skip(process.env.LEXFLOW_P0_E2E !== "1", "只在独立的已预置案件的本地测试库中执行");
  test.setTimeout(65000);
  const unique = info.project.name + "-" + Date.now();
  const source = "int calc(int gross, int fee) {\n    int net = gross - fee;\n    int bonus = net / 13;\n    return (net + bonus) * 7 - fee;\n}";
  const noOverflow = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  const click = async (name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" }).click();
  await page.goto("/software-comparison");
  await page.getByLabel("关联案件").selectOption({index: 1});
  for (const [side, value] of [["A",source],["B",source.replace("    return","    trace(net);\n    return")]]) {
    await page.getByLabel("选择作品 " + side, {exact:true}).setInputFiles({
      name: side + unique + ".c", mimeType: "text/plain", buffer: Buffer.from(value),
    });
  }
  await page.getByRole("checkbox",{name:/改写定位/}).check();
  await click("比较并归档");
  await click("查看代码对应");
  const alignment = page.getByRole("region",{name:"改写定位",exact:true});
  await expect(alignment.getByText(/1 段近似对应/)).toBeVisible();
  await expect(alignment.locator('[data-edit="insert"]')).toContainText("trace(net)");
  await noOverflow();
  await click("证据复核");
  await page.getByLabel("复核意见", {exact:true}).fill("核查了双侧原文，插入日志另列。");
  await click("采纳当前解释");
  await page.getByRole("link",{name:"去写律师建议"}).click();
  await page.getByLabel("初稿类型").selectOption("letter");
  await expect(page.getByRole("checkbox",{name:/引用技术观测/})).toBeChecked();
  await page.getByLabel("委托方",{exact:true}).fill("甲公司");
  await page.getByLabel("相对方",{exact:true}).fill("乙公司");
  await page.getByLabel("事实陈述").fill("委托人提交了两份文件。");
  await page.getByLabel("委托目标或具体请求").fill("请求核实来源。");
  await click("生成律师建议");
  await click(/^确认方向并起草/);
  const editor = page.getByLabel("初稿正文");
  await expect(editor).toHaveValue(/近似对应 1 段/);
  const original = await editor.inputValue();
  await click("阅读预览");
  await click(/^1，查看证据 #\d+ · S25$/);
  const panel = page.getByRole("region",{name:"技术事实与出处"});
  await expect(panel).toContainText("A" + unique + ".c:");
  await expect(panel).toContainText("B" + unique + ".c:");
  await noOverflow();
  const [archive] = await Promise.all([page.waitForEvent("popup"),panel.getByRole("link",{name:"回查比对报告"}).click()]);
  await archive.getByRole("button",{name:"查看代码对应"}).click();
  await expect(archive.getByText(/归档仅保留位置和摘要/)).toBeVisible();
  await archive.close();
  await click("逐段编辑");
  const section = page.getByRole("textbox", {name: "第 1 段", exact:true});
  await section.fill("致 乙公司代表");
  await click("编辑正文");
  await expect(editor).toHaveValue(/乙公司代表/);
  await editor.fill(original.replace("近似对应 1 段","近似对应 8 段"));
  await click("出稿前检查");
  await expect(page.getByText(/原值 1段，正文 8段/)).toBeVisible();
  await click(/^定位第 \d+ 行$/);
  await expect(editor).toBeFocused();
  await editor.fill(original);
  const download = page.waitForEvent("download");
  await click("检查并导出 Word");
  const doc = await download;
  expect(doc.suggestedFilename()).toMatch(/\.docx$/);
  expect(await doc.failure()).toBeNull();
});
