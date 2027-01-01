import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("C++23 兼容适配保留原始行号并可筛选和导出", async ({ page }) => {
  await page.goto("/software-comparison");
  const source = [
    "struct Box { int n;",
    "constexpr int get(this Box const& self) {",
    "  if consteval { return self.n + 1; } else { return self.n; }",
    "}",
    "};",
  ].join("\r\n");
  for (const side of ["A", "B"]) {
    await page.getByLabel(`选择作品 ${side}`, { exact: true }).setInputFiles({
      name: `${side}.cpp`, mimeType: "text/plain", buffer: Buffer.from(source),
    });
  }
  await page.getByRole("button", { name: "开始比较", exact: true }).click();
  await page.getByRole("button", { name: "查看代码对应" }).click();
  const panel = page.getByRole("region", { name: "语法兼容与解析覆盖" });
  await panel.locator("summary").first().click();
  await expect(panel).toContainText("兼容适配 1 个文件");
  const filter = panel.getByRole("searchbox", { name: "作品 A 筛选源文件" });
  const result = panel.getByText(/A\.cpp.*第 2 行 C\+\+23 显式对象参数.*第 3 行 C\+\+23 常量求值分支/);
  await expect(result).toBeVisible();
  await filter.fill("Python");
  await expect(result).toHaveCount(0);
  await filter.fill("C++23");
  await expect(result).toBeVisible();
  await page.getByRole("button", { name: "报告交付" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载报告" }).click();
  const text = await readFile(await (await download).path(), "utf8");
  expect(text).toContain("第 3 行 C++23 常量求值分支");
});
