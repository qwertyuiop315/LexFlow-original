#!/usr/bin/env bash
# 编译读标识的程序 AICheck，装到 .local-tools/ai-origin。没有它，来源分析服务起得来，但看不了图片、视频和录音。
# Linux 和 WSL 用。编译要有 Git、Rust 1.86 以上、C 编译器、make 和 Perl，还要联网；运行时要有 Python 3、libseccomp.so.2 和 timeout。
set -euo pipefail

dest="$(cd "$(dirname "$0")/../.." && pwd)/.local-tools/ai-origin"
source=$(mktemp -d)
trap 'rm -rf "$source"' EXIT

git clone --quiet https://github.com/MatrixA/aicheck.git "$source"
cd "$source"
git checkout --quiet --detach 407b055f69c688fbbfc71f8834e24fd0fa55b8b4
CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_PROFILE_RELEASE_STRIP=true cargo build --locked --release
mkdir -p "$dest"
cp target/release/aic "$dest/aic"
# 服务每次用之前都核对指纹，程序被换过就不用。
sha256sum "$dest/aic" | cut -c1-64 > "$dest/aic.sha256"
echo "装好了：$dest/aic"
