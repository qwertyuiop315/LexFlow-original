#!/usr/bin/env bash
# 在连着的手机或模拟器上跑一遍：核心逻辑、完整流程、用时，再录一段流程视频。
# 用法：先 ./gradlew :app:assembleRelease :app:assembleDebug :app:assembleDebugAndroidTest，再 bash scripts/phone_check.sh 结果目录
# 会先卸载手机上的 LexFlow，里面的内容会清空。
set -uo pipefail

out=$(mkdir -p "$1" && cd "$1" && pwd)
apk="$(cd "$(dirname "$0")/.." && pwd)/app/build/outputs/apk"
app=com.lexflow.pocket
runner="$app.test/$app.PhoneRunner"
reports=/sdcard/Android/media/$app/report
failed=0

# 刚开机或刚换过系统语言时，系统服务会断一阵，这时安装和启动都会失败。连着三次都在，才算准备好。
ready() {
  local steady=0
  for _ in $(seq 60); do
    if [ "$(adb shell 'getprop sys.boot_completed; for s in package activity window input; do service check $s; done' | tr -d '\r' | grep -c '^1$\|: found$')" = 5 ]; then steady=$((steady + 1)); else steady=0; fi
    [ "$steady" = 3 ] && return
    sleep 5
  done
  echo '系统一直没有准备好'
  exit 1
}

install() {
  adb install -r --no-streaming "$1" || exit 1
}

adb wait-for-device
ready
adb uninstall "$app" >/dev/null 2>&1
adb uninstall "$app.test" >/dev/null 2>&1

# 正式包：冷启动十次取中位数，量内存。锁屏挡着时界面不会画出来，先解开。
cpu=$(adb shell getprop ro.product.cpu.abi | tr -d '\r')
install "$apk/release/app-$cpu-release.apk"
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
for _ in $(seq 10); do
  adb shell am force-stop "$app"
  adb shell am start -W -n "$app/.MainActivity" | tr -d '\r' | awk '/TotalTime/{print $2}'
  sleep 1
done | sort -n > "$out/cold-start.txt"
adb shell dumpsys meminfo "$app" | tr -d '\r' > "$out/meminfo.txt"
adb uninstall "$app"

# 测试包：全部测试跑一遍，再放慢录一遍完整流程。
install "$apk/debug/app-$cpu-debug.apk"
install "$apk/androidTest/debug/app-debug-androidTest.apk"
adb shell mkdir -p "$reports"
adb shell am instrument -w -e additionalTestOutputDir "$reports" "$runner" | tr -d '\r' | tee "$out/tests.txt"
grep -q '^OK (' "$out/tests.txt" || failed=1

adb shell screenrecord --bit-rate 8000000 --time-limit 180 /sdcard/flow.mp4 &
recording=$!
adb shell am instrument -w -e class "$app.FlowOnPhoneTest" -e pause 1200 -e additionalTestOutputDir "$reports" "$runner" | tr -d '\r' > "$out/flow.txt"
adb shell pkill -INT screenrecord
wait "$recording"
grep -q '^OK (' "$out/flow.txt" || { failed=1; cat "$out/flow.txt"; adb logcat -d -t 3000 AndroidRuntime:E ActivityManager:I ActivityTaskManager:I '*:S' | grep -v 'Start proc.*gms\|Killing' | tail -60; }
adb pull /sdcard/flow.mp4 "$out/flow.mp4" >/dev/null
adb pull "$reports/." "$out" >/dev/null

{
  echo "### $(adb shell getprop ro.product.model | tr -d '\r')，安卓 $(adb shell getprop ro.build.version.release | tr -d '\r')"
  echo
  echo "- 测试：$(grep -E '^(OK|FAILURES|Tests run)' "$out/tests.txt" | tail -1)"
  echo "- 冷启动中位数：$(sed -n '5p' "$out/cold-start.txt") 毫秒"
  echo "- 刚打开时占用内存：$(awk '/^ *TOTAL +[0-9]/{print $2; exit}' "$out/meminfo.txt") KB"
  echo "- 从送检到了结的联网流量（系统统计）：$(cat "$out/flow-traffic.txt")"
  echo '- 性能自检：'
  echo
  echo '```json'
  cat "$out/self-check.json"
  echo
  echo '```'
} > "$out/summary.md"
cat "$out/summary.md"
exit "$failed"
