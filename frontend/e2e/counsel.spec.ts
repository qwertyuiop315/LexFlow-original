import { expect, test } from "@playwright/test";

test("诉状核验、案内版本和两种独立的 Word", async ({page}, info)=>{
  test.skip(process.env.LEXFLOW_P0_E2E!=="1","仅在独立预置案件库执行有写入的验收");
  test.setTimeout(90000);
  const name=info.project.name+"-"+Date.now();
  const button=(name:string|RegExp)=>page.getByRole("button",{name,exact:typeof name==="string"});
  const source="int award(int price, int fee) {\n   int base = price - fee;\n   int extra = base / 7;\n   return (base + extra) * 11 - fee;\n}";
  await page.goto("/software-comparison");
  await page.getByLabel("关联案件").selectOption({index:1});
  for(const side of ["A","B"]){
    await page.getByLabel("选择作品 "+side,{exact:true}).setInputFiles({
      name:side+name+".c",mimeType:"text/plain",
      buffer:Buffer.from(side==="A"?source:source.replace("   return","   log(base);\n   return")),
    });
  }
  await page.getByRole("checkbox",{name:/改写定位/}).check();
  await button("比较并归档").click();
  await button("证据复核").click();
  await page.getByLabel("复核意见",{exact:true}).fill("已逐行核实插入位置。");
  await button("采纳当前解释").click();
  await page.getByRole("link",{name:"去写律师建议"}).click();
  await page.getByLabel("初稿类型").selectOption("claim");
  await expect(page.getByRole("checkbox",{name:/引用技术观测/})).toBeChecked();
  await page.getByLabel("委托方",{exact:true}).fill("甲公司");
  await page.getByLabel("相对方",{exact:true}).fill("乙公司");
  await page.getByLabel("事实陈述").fill("委托人提交了两份文件。");
  await page.getByLabel("委托目标或具体请求").fill("请求核实来源。");
  await button("生成律师建议").click();
  await button(/^确认方向并起草/).click();
  const editor=page.getByLabel("初稿正文");
  await expect(editor).toHaveValue(/近似对应 1 段/);
  const original=await editor.inputValue();
  await editor.fill(original.replace("近似对应 1 段","近似对应 8 段"));
  await button("出稿前检查").click();
  await expect(page.getByText("文书结构 · 通过")).toBeVisible();
  await expect(page.getByText("技术事实 · 数值或指标不符")).toBeVisible();
  await expect(button("导出对外稿 Word")).toBeDisabled();
  await editor.fill(original);
  await button("保存到本案").click();
  const saved=page.getByText(/^版本 #\d+ · 已保存$/);
  await expect(saved).toBeVisible();
  const first=(await saved.innerText()).split(" · ")[0];
  const final=original.replaceAll(/【待[^】]+】/g,"（示例）");
  await editor.fill(final);
  await button("另存新版本").click();
  await expect(saved).toBeVisible();
  const second=(await saved.innerText()).split(" · ")[0];
  expect(first).not.toEqual(second);
  await page.reload();
  // The helper text mentions the same words before the case request resolves.
  await page.getByText("本案初稿历史",{exact:true}).click();
  const version=(label:string)=>page.locator("article").filter({has:page.getByText("民事起诉状 · "+label,{exact:true})});
  await expect(version(first)).toBeVisible();
  await version(first).getByRole("button",{name:"恢复此版"}).click();
  await expect(editor).toHaveValue(original);
  const internal=page.waitForEvent("download");
  await button("检查并导出 Word").click();
  expect((await internal).suggestedFilename()).toMatch(/内部初稿\.docx$/);
  await expect(button("导出对外稿 Word")).toBeDisabled();
  await version(second).getByRole("button",{name:"恢复此版"}).click();
  await expect(editor).toHaveValue(final);
  await button("出稿前检查").click();
  const preview=page.getByLabel("对外稿预览");
  await expect(preview).toContainText("近似对应 1 段");
  await expect(preview).not.toContainText("证据 #");
  const confirmation=page.getByRole("checkbox",{name:/我已复核以上对外稿/});
  await expect(button("导出对外稿 Word")).toBeDisabled();
  await confirmation.check();
  await expect(button("导出对外稿 Word")).toBeEnabled();
  await editor.fill(final+"\n另一表述");
  await expect(button("导出对外稿 Word")).toBeDisabled();
  await editor.fill(final);
  await button("出稿前检查").click();
  await confirmation.check();
  const external=page.waitForEvent("download");
  await button("导出对外稿 Word").click();
  expect((await external).suggestedFilename()).toMatch(/对外稿\.docx$/);
  await expect(button("导出对外稿 Word")).toBeDisabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
});
