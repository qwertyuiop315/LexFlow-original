import { test, expect } from "@playwright/test";

test.skip(
  process.env.LEXFLOW_FIRM_E2E !== "1" || !process.env.LEXFLOW_FIRM_SETUP,
  "仅限全新律所测试库，单进程执行",
);
test("律所管理员授权、独立会话登录、变更权限与收回", async ({
  page,
  browser,
}, info) => {
  test.setTimeout(90000);
  const name = info.project.name.startsWith("desktop") ? "律师甲" : "律师乙";
  const member = await browser.newPage({
    baseURL: info.project.use.baseURL,
    viewport: info.project.use.viewport,
  });
  try {
    await page.goto("/counsel/studio");
    const b = (label: string) =>
      page.getByRole("button", { name: label, exact: true });
    await expect(page.getByLabel("账号", { exact: true })).toBeVisible();
    const fresh = await b("创建管理员").isVisible();
    if (fresh)
      await page.getByLabel("初始化码").fill(process.env.LEXFLOW_FIRM_SETUP!);
    else await page.getByLabel("账号", { exact: true }).fill("admin");
    await page
      .getByLabel("密码", { exact: true })
      .fill("test-suite-fixture-only");
    await b(fresh ? "创建管理员" : "登录或激活").click();
    await page.getByText("成员、空间与权限管理").click();
    await page.getByPlaceholder("成员账号").fill(name);
    await b("生成激活码").click();
    const code = await page.getByRole("status").locator("pre").textContent();
    await b("隐藏激活码").click();
    await page.getByPlaceholder("团队空间名称").fill("协作" + name);
    await b("创建团队空间").click();
    await member.goto("/counsel/studio");
    await member.getByLabel("账号", { exact: true }).fill(name);
    await member
      .getByLabel("密码", { exact: true })
      .fill("member-fixture-passphrase");
    await member.getByLabel("激活码", { exact: true }).fill(code!);
    await member.getByRole("button", { name: "登录或激活" }).click();
    const rooms = member.getByLabel("选择资料库");
    await expect(rooms).toBeVisible();
    await expect(rooms.locator("option")).toHaveCount(1);
    const refocus = () =>
      member.evaluate(() => {
        window.dispatchEvent(new Event("focus"));
      });
    await page.getByLabel("授权成员").selectOption({ label: name });
    await b("保存授权").click();
    await expect(page.getByText(`${name} · 协作${name} · 只读`)).toBeVisible();
    await refocus();
    await expect(rooms.locator("option")).toHaveCount(2);
    await member
      .getByLabel("选择资料库")
      .selectOption({ label: `协作${name} · 只读` });
    await expect(member.getByText(/你可查阅及本地整理资料/)).toBeVisible();
    await expect(member.getByPlaceholder("资料标题")).not.toBeVisible();
    await page.getByLabel("权限级别").selectOption("editor");
    await b("保存授权").click();
    await expect(
      page.getByText(`${name} · 协作${name} · 协作编辑`),
    ).toBeVisible();
    await refocus();
    await expect(member.getByPlaceholder("资料标题")).toBeVisible();
    await member.getByPlaceholder("资料标题").fill("共享测试");
    await member.getByPlaceholder(/粘贴正文/).fill("测试共享内容");
    await member.getByRole("button", { name: "保存资料" }).click();
    await expect(member.getByText("共享测试", { exact: false })).toBeVisible();
    await member.screenshot({
      path: info.outputPath("firm.png"),
      fullPage: true,
    });
    page.once("dialog", (d) => d.accept());
    await b("撤销授权").last().click();
    await expect(
      page.getByText(`${name} · 协作${name} · 协作编辑`),
    ).toHaveCount(0);
    await refocus();
    await expect(rooms.locator("option")).toHaveCount(1);
    await expect(member.getByLabel("切换空间")).toBeVisible();
    await expect(member.getByText("共享测试", { exact: false })).toHaveCount(0);
  } finally {
    await member.close();
  }
});
