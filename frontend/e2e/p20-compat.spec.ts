import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("跨版本语法诊断保留可靠函数并随报告导出", async ({ page }) => {
  await page.goto("/software-comparison");
  const source = "int calc(int x) { return x * 3 + 4; }\nint broken( {";
  for (const side of ["A", "B"]) {
    await page.getByLabel(`选择作品 ${side}`, { exact: true }).setInputFiles({
      name: `${side}.cpp`, mimeType: "text/plain", buffer: Buffer.from(source),
    });
  }
  await page.getByRole("button", { name: "开始比较", exact: true }).click();
  await page.getByRole("button", { name: "查看代码对应" }).click();
  const panel = page.getByRole("region", { name: "语法兼容与解析覆盖" });
  await panel.locator("summary").first().click();
  await expect(panel).toContainText("部分解析 1");
  await expect(panel.getByText(/A\.cpp.*1 个已解析函数.*异常行 2/)).toBeVisible();
  await page.getByRole("button", { name: "报告交付" }).click();
  const output = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载报告" }).click();
  const text = await readFile(await (await output).path(), "utf8");
  expect(text).toContain("异常行 2");
  expect(text).not.toContain("int broken(");
});
