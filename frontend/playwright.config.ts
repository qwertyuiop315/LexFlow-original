import { defineConfig, devices } from "@playwright/test";

const externalBaseUrl = process.env.PLAYWRIGHT_BASE_URL;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  reporter: "line",
  webServer: externalBaseUrl ? undefined : [
    {
      command: [
        "rm -f /tmp/lexflow-e2e.db",
        "export DATABASE_URL=sqlite:////tmp/lexflow-e2e.db LEXFLOW_SEED_DEMO=true ALLOW_LOCAL_AI_FALLBACK=true",
        ".venv/bin/alembic -c alembic.ini upgrade head",
        // 演示案件固定为 1 号，再写入内置案例集；用例依赖这两批数据。
        `.venv/bin/python -c "from app.main import seed_demo_data; from scripts.seed_showcase import seed; seed_demo_data(); seed()"`,
        ".venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000",
      ].join(" && "),
      cwd: "../backend",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      // 用生产构建：开发服务器首次打开页面要现场编译，会超过断言的等待时间。
      command: "corepack pnpm build && corepack pnpm start --hostname 127.0.0.1 --port 3000",
      // 与用例里的后端地址保持同源，受保护文件的下载才会带访问口令。
      env: { NEXT_PUBLIC_API_BASE: "http://127.0.0.1:8000" },
      url: "http://127.0.0.1:3000",
      reuseExistingServer: true,
      timeout: 300_000,
    },
  ],
  use: {
    baseURL: externalBaseUrl || "http://127.0.0.1:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop-chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 1000 },
      },
    },
    {
      name: "mobile-chromium",
      use: {
        ...devices["iPhone 13"],
        browserName: "chromium",
      },
    },
  ],
});
