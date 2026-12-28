#!/usr/bin/env bash
# 把刚开机的模拟器换成中文。要重启系统框架，启动参数 -change-locale 会和开机后的设置撞在一起，所以等开机完成再换。
set -euo pipefail

# 刚开机时连接偶尔会断，多试几次。
for _ in $(seq 10); do
  if adb root && adb wait-for-device; then break; fi
  sleep 3
done
adb shell 'setprop persist.sys.locale zh-CN; setprop ctl.restart zygote; sleep 5'
