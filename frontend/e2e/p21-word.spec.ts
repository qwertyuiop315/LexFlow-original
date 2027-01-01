import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { test, expect } from "@playwright/test";

test.skip(
  process.env.LEXFLOW_P21_E2E !== "1" || !process.env.LEXFLOW_PYTHON,
  "仅限隔离库",
);
test("多节 Word 版式与跨片段变量通过网页导入和导出", async ({ page }, info) => {
  const python = process.env.LEXFLOW_PYTHON!;
  const cwd = resolve(process.cwd(), "../backend");
  const buffer = execFileSync(
    python,
    [
      "-c",
      `import sys;sys.path.insert(0,'tests');from test_p21_word import raw,letter;sys.stdout.buffer.write(raw(letter('PAGE')))`,
    ],
    { cwd },
  );
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.goto("/counsel/studio");
  await button("模板与提示词").click();
  await button("新建或导入模板").click();
  await page
    .getByLabel(/导入模板（Word/)
    .setInputFiles({
      name: "分节测试.docx",
      mimeType:
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      buffer,
    });
  await button("保存并导入").click();
  const summary = page.getByLabel("Word 版式摘要");
  await expect(summary).toContainText("2 节");
  await expect(summary).toContainText("2 处图片");
  await page.getByText("查看各部分的编辑行号").click();
  await page.screenshot({ path: info.outputPath("word.png"), fullPage: true });
  await button("起草与导出").click();
  for (const k of ["单位", "编号", "委托人", "正文编辑"])
    await page.getByLabel(k, { exact: true }).fill("复核" + k);
  const file = page.waitForEvent("download");
  await button("导出 Word").click();
  const path = await (await file).path();
  execFileSync(
    python,
    [
      "-c",
      `from docx import Document
import sys
d=Document(sys.argv[1]);assert len(d.sections)==2 and len(d.tables)==1
assert d.sections[0].page_width<d.sections[0].page_height and d.sections[1].page_width>d.sections[1].page_height
assert d.tables[0].cell(1,1).text=='复核编号' and '复核委托人' in d.paragraphs[1].text
assert '复核单位' in d.sections[0].first_page_header.paragraphs[0].text`,
      path!,
    ],
    { cwd },
  );
});
