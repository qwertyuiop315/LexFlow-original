import { expect, test } from "@playwright/test";

test.skip(process.env.LEXFLOW_P20_E2E !== "1", "仅限隔离库");

test("写作偏好须经授权、独立验证和手动启用，支持回滚与撤销", async ({
  page,
}) => {
  await page.goto("/counsel/studio");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const region = page.getByRole("region", { name: "写作偏好学习" });
  await button("个人偏好学习").click();
  async function add(name: string, dev = false) {
    await region.getByLabel("样本用途").selectOption(dev ? "dev" : "train");
    await region.getByLabel("脱敏原稿").fill(`核对${name}，补充说明。`);
    await region
      .getByLabel("脱敏修改稿")
      .fill(`一、核对${name}。\n二、补充说明。`);
    const submit = button(dev ? "添加验证样本" : "添加训练样本");
    await expect(submit).toBeDisabled();
    await region.getByLabel(/已获授权/).check();
    await region.getByLabel(/已逐字核对/).check();
    await submit.click();
    await expect(region.getByLabel("脱敏原稿")).toHaveValue("");
  }
  await add("合同");
  await add("清单");
  await expect(button("训练新版本")).toBeDisabled();
  await add("图纸", true);
  await button("训练新版本").click();
  await expect(region).toContainText("按序号分点陈述");
  await expect(region).toContainText("写作偏好未启用");
  await button("启用 V1").click();
  await expect(region).toContainText("已启用 V1");
  await add("票据");
  await button("训练新版本").click();
  await button("启用 V2").click();
  await button("回滚至 V1").click();
  await expect(region).toContainText("已启用 V1");
  await page.reload();
  await button("个人偏好学习").click();
  await expect(region).toContainText("已启用 V1");
  await region.getByText(/管理样本/).click();
  await button("撤销样本").last().click();
  await button("确认撤销").click();
  await expect(region).toContainText("写作偏好未启用");
  await expect(button("删除版本")).toHaveCount(0);
});
