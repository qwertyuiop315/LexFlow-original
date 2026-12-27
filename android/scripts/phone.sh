# 几个脚本共用的：等手机准备好、装应用。用 source 引入。

# 刚开机或刚换过系统语言时，系统服务会断一阵，这时安装和启动都会失败。连着三次都在，才算准备好。
ready() {
  local steady=0
  adb wait-for-device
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

# 安装包按处理器分开打，装这台手机用的那个。
cpu() {
  adb shell getprop ro.product.cpu.abi | tr -d '\r'
}
