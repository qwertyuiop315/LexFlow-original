import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e", testMatch: ["aigc-analysis.spec.ts", "aigc-revision.spec.ts"], workers: 1, retries: 0, timeout: 90_000,
  expect: { timeout: 20_000 }, outputDir: "../artifacts/aigc-revision/e2e",
  reporter: [["list"], ["json", { outputFile: "../artifacts/aigc-revision/e2e-results.json" }]],
  use: { baseURL: "http://127.0.0.1:8784", screenshot: "only-on-failure" },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 1000 } } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "mobile", use: { ...devices["iPhone 13"], browserName: "chromium" } },
  ],
});
