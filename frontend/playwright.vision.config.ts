import { defineConfig, devices } from "@playwright/test";
import ffmpeg from "ffmpeg-static";
import base from "./playwright.config";

// 自己起后端时顺便把本机引擎和转码打开。
process.env.LEXFLOW_LOCAL_VISION ??= "true";
if (ffmpeg) process.env.LEXFLOW_FFMPEG ??= ffmpeg;

/** 要用本机模型和内置样例的三个文件：多跑两种浏览器；后端一次只检测一份，所以一条一条来。 */
export default defineConfig({
  ...base,
  testMatch: ["AI内容检测.spec.ts", "视频定位.spec.ts", "内置样例播放.spec.ts"],
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  projects: [
    ...base.projects!,
    { name: "desktop-webkit", use: { ...devices["Desktop Safari"] } },
    { name: "desktop-firefox", use: { ...devices["Desktop Firefox"] } },
  ],
});
