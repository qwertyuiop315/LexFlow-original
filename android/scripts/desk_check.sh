#!/usr/bin/env bash
# 手机应用和工作台真的对着走一遍：扫码、核对四位数、传原文件、复核、意见回到手机、两边都删掉。
# 用法：先打好调试包和测试包，连着一台手机或模拟器，再 bash scripts/desk_check.sh
# 后端和网页由浏览器测试自己启动；来源分析服务要先起好，不然图片没法复核。会先卸载手机上的 LexFlow，里面的内容会清空。
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
apk="$here/app/build/outputs/apk"
source "$here/scripts/phone.sh"

ready
adb uninstall com.lexflow.pocket >/dev/null 2>&1 || true
adb uninstall com.lexflow.pocket.test >/dev/null 2>&1 || true
install "$apk/debug/app-$(cpu)-debug.apk"
install "$apk/androidTest/debug/app-debug-androidTest.apk"
# 模拟器里的 10.0.2.2 就是这台电脑。真手机要换成电脑在局域网里的地址。
export LEXFLOW_PHONE_SERVER="${LEXFLOW_PHONE_SERVER:-http://10.0.2.2:8000}"
cd "$here/../frontend"
pnpm test:e2e phone-handoff.spec.ts --project=desktop-chromium --trace off
