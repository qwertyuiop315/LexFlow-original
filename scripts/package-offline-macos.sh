#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-$(date +%Y%m%d)}"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "This offline package builder currently targets Apple Silicon macOS." >&2
  exit 1
fi
if [[ ! "$VERSION" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "Version may contain only letters, numbers, dots, underscores, and hyphens." >&2
  exit 1
fi

OUTPUT_DIR="$ROOT_DIR/dist"
PACKAGE_NAME="LexFlow-Complete-Offline-Demo-macOS-arm64-$VERSION"
STAGE_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/lexflow-offline.XXXXXX")"
PACKAGE_ROOT="$STAGE_ROOT/$PACKAGE_NAME"
ARCHIVE_PATH="$OUTPUT_DIR/$PACKAGE_NAME.zip"
CHECKSUM_PATH="$ARCHIVE_PATH.sha256"
PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
NODE_BIN="$(command -v node)"

cleanup() {
  rm -rf "$STAGE_ROOT"
}
trap cleanup EXIT

mkdir -p \
  "$OUTPUT_DIR" \
  "$PACKAGE_ROOT/runtime/backend" \
  "$PACKAGE_ROOT/runtime/frontend" \
  "$PACKAGE_ROOT/runtime/python" \
  "$PACKAGE_ROOT/runtime/python-packages" \
  "$PACKAGE_ROOT/runtime/data" \
  "$PACKAGE_ROOT/runtime/node" \
  "$PACKAGE_ROOT/演示材料"

PYTHON_BASE="$("$PYTHON_BIN" -c 'import sys; print(sys.base_prefix)')"
SITE_PACKAGES="$("$PYTHON_BIN" -c 'import site; print(site.getsitepackages()[0])')"

echo "Building standalone frontend..."
(
  cd "$ROOT_DIR/frontend"
  node scripts/remux-webm-media.mjs
  NEXT_PUBLIC_API_BASE=http://127.0.0.1:8765 CI=true ./node_modules/.bin/next build
)

echo "Copying embedded runtimes..."
rsync -a --exclude="__pycache__/" --exclude="*.pyc" "$PYTHON_BASE/" "$PACKAGE_ROOT/runtime/python/"
rsync -a --exclude="__pycache__/" --exclude="*.pyc" "$SITE_PACKAGES/" "$PACKAGE_ROOT/runtime/python-packages/"
cp "$NODE_BIN" "$PACKAGE_ROOT/runtime/node/node"
chmod +x "$PACKAGE_ROOT/runtime/node/node"

echo "Copying application runtime..."
rsync -a --exclude="__pycache__/" --exclude="*.pyc" "$ROOT_DIR/backend/app/" "$PACKAGE_ROOT/runtime/backend/app/"
# pnpm represents top-level runtime packages as directory symlinks. Materialize
# them so the ZIP remains executable even when extracted by tools that do not
# restore Unix symlinks.
rsync -aL "$ROOT_DIR/frontend/.next/standalone/" "$PACKAGE_ROOT/runtime/frontend/"
for dependency_root in "$ROOT_DIR/frontend/.next/standalone/node_modules/.pnpm/"*/node_modules; do
  rsync -aL "$dependency_root/" "$PACKAGE_ROOT/runtime/frontend/node_modules/"
done
mkdir -p "$PACKAGE_ROOT/runtime/frontend/.next/static"
rsync -a "$ROOT_DIR/frontend/.next/static/" "$PACKAGE_ROOT/runtime/frontend/.next/static/"
if [[ -d "$ROOT_DIR/frontend/public" ]]; then
  rsync -a "$ROOT_DIR/frontend/public/" "$PACKAGE_ROOT/runtime/frontend/public/"
fi

echo "Creating a clean offline database..."
TEMPLATE_DB="$PACKAGE_ROOT/runtime/data/lexflow-template.db"
DATABASE_URL="sqlite:///$TEMPLATE_DB" "$PYTHON_BIN" "$ROOT_DIR/backend/.venv/bin/alembic" \
  -c "$ROOT_DIR/backend/alembic.ini" upgrade head >/dev/null
DATABASE_URL="sqlite:///$TEMPLATE_DB" \
LEXFLOW_ENV=development \
PYTHONPATH="$ROOT_DIR/backend" \
"$PYTHON_BIN" - <<'PY'
from app.database import SessionLocal
from app.services.demo_data import seed_demo_data
from scripts.seed_showcase import seed_showcase_dataset

with SessionLocal() as db:
    seed_showcase_dataset(db, reset=True)

seed_demo_data()
PY

cat > "$PACKAGE_ROOT/启动 LexFlow.command" <<'SCRIPT'
#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="$ROOT_DIR/.lexflow-data"
RUNTIME_DIR="$ROOT_DIR/runtime"
FRONTEND_PORT=8764
BACKEND_PORT=8765
FRONTEND_URL="http://127.0.0.1:$FRONTEND_PORT"
BACKEND_URL="http://127.0.0.1:$BACKEND_PORT"

mkdir -p "$STATE_DIR/logs" "$STATE_DIR/uploads" "$STATE_DIR/home"
if [[ ! -f "$STATE_DIR/lexflow.db" ]]; then
  cp "$RUNTIME_DIR/data/lexflow-template.db" "$STATE_DIR/lexflow.db"
fi

is_healthy() {
  /usr/bin/curl -fsS "$BACKEND_URL/health" >/dev/null 2>&1 &&
    /usr/bin/curl -fsS "$FRONTEND_URL/" >/dev/null 2>&1
}

if is_healthy; then
  echo "LexFlow 已在运行：$FRONTEND_URL"
  /usr/bin/open "$FRONTEND_URL"
  exit 0
fi

for port in "$FRONTEND_PORT" "$BACKEND_PORT"; do
  if /usr/sbin/lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "端口 $port 已被其他程序占用。请先关闭占用程序后重新双击启动。"
    read -k 1 "?按任意键关闭..."
    exit 1
  fi
done

PYTHON="$RUNTIME_DIR/python/bin/python3.12"
NODE="$RUNTIME_DIR/node/node"

export HOME="$STATE_DIR/home"
export PYTHONHOME="$RUNTIME_DIR/python"
export PYTHONPATH="$RUNTIME_DIR/python-packages:$RUNTIME_DIR/backend"
export PYTHONUNBUFFERED=1
export DATABASE_URL="sqlite:///$STATE_DIR/lexflow.db"
export LEXFLOW_ENV=development
export LEXFLOW_SEED_DEMO=false
export ALLOW_LOCAL_AI_FALLBACK=true
export LEGAL_RESEARCH_PROVIDER=fake
export CASE_RETRIEVAL_PROVIDER=fake
export CASE_RETRIEVAL_ALLOW_FAKE=true
export STORAGE_PROVIDER=local
export UPLOAD_DIR="$STATE_DIR/uploads"
export CORS_ORIGINS="$FRONTEND_URL,http://localhost:$FRONTEND_PORT"
export NO_PROXY="127.0.0.1,localhost"
export no_proxy="127.0.0.1,localhost"

cd "$RUNTIME_DIR/backend"
nohup "$PYTHON" -m uvicorn app.main:app \
  --host 127.0.0.1 \
  --port "$BACKEND_PORT" \
  >"$STATE_DIR/logs/backend.log" 2>&1 &
BACKEND_PID=$!
echo "$BACKEND_PID" > "$STATE_DIR/backend.pid"

backend_ready=false
for _ in {1..60}; do
  if /usr/bin/curl -fsS "$BACKEND_URL/health" >/dev/null 2>&1; then
    backend_ready=true
    break
  fi
  sleep 0.25
done
if [[ "$backend_ready" != "true" ]]; then
  kill "$BACKEND_PID" >/dev/null 2>&1 || true
  echo "后端启动失败。日志位置：$STATE_DIR/logs/backend.log"
  tail -n 30 "$STATE_DIR/logs/backend.log" || true
  read -k 1 "?按任意键关闭..."
  exit 1
fi

cd "$RUNTIME_DIR/frontend"
HOSTNAME=127.0.0.1 PORT="$FRONTEND_PORT" NODE_ENV=production \
  nohup "$NODE" server.js >"$STATE_DIR/logs/frontend.log" 2>&1 &
FRONTEND_PID=$!
echo "$FRONTEND_PID" > "$STATE_DIR/frontend.pid"

frontend_ready=false
for _ in {1..80}; do
  if /usr/bin/curl -fsS "$FRONTEND_URL/" >/dev/null 2>&1; then
    frontend_ready=true
    break
  fi
  sleep 0.25
done
if [[ "$frontend_ready" != "true" ]]; then
  kill "$FRONTEND_PID" "$BACKEND_PID" >/dev/null 2>&1 || true
  echo "前端启动失败。日志位置：$STATE_DIR/logs/frontend.log"
  tail -n 30 "$STATE_DIR/logs/frontend.log" || true
  read -k 1 "?按任意键关闭..."
  exit 1
fi

echo ""
echo "LexFlow 已启动：$FRONTEND_URL"
echo "案件数据保存在：$STATE_DIR/lexflow.db"
echo "停止时请双击“停止 LexFlow.command”。"
/usr/bin/open "$FRONTEND_URL"
sleep 1
SCRIPT

cat > "$PACKAGE_ROOT/停止 LexFlow.command" <<'SCRIPT'
#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="$ROOT_DIR/.lexflow-data"

stop_pid_file() {
  local file="$1"
  if [[ ! -f "$file" ]]; then
    return
  fi
  local pid
  pid="$(cat "$file" 2>/dev/null || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" >/dev/null 2>&1; then
    kill "$pid" >/dev/null 2>&1 || true
    for _ in {1..20}; do
      kill -0 "$pid" >/dev/null 2>&1 || break
      sleep 0.1
    done
    kill -9 "$pid" >/dev/null 2>&1 || true
  fi
  rm -f "$file"
}

stop_pid_file "$STATE_DIR/frontend.pid"
stop_pid_file "$STATE_DIR/backend.pid"
echo "LexFlow 已停止。案件数据仍保留在 .lexflow-data。"
sleep 1
SCRIPT

cat > "$PACKAGE_ROOT/检查 LexFlow.command" <<'SCRIPT'
#!/bin/zsh
set -u

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="$ROOT_DIR/.lexflow-data"
FRONTEND_URL="http://127.0.0.1:8764"
BACKEND_URL="http://127.0.0.1:8765"
FAILED=0

check_url() {
  local label="$1"
  local url="$2"
  if /usr/bin/curl -fsS --max-time 5 "$url" >/dev/null 2>&1; then
    echo "✓ $label"
  else
    echo "✗ $label"
    FAILED=1
  fi
}

echo "LexFlow 离线环境自检"
echo "===================="
check_url "后端健康检查" "$BACKEND_URL/health"
check_url "案件工作台" "$FRONTEND_URL/"
check_url "AI 法律案例地图" "$FRONTEND_URL/ai-case-map"
check_url "AI 内容与侵权核验" "$FRONTEND_URL/copyright/video-verification"

if [[ -f "$STATE_DIR/lexflow.db" ]]; then
  echo "✓ 本地案件数据库"
else
  echo "✗ 本地案件数据库"
  FAILED=1
fi

if [[ "$FAILED" -eq 0 ]]; then
  echo ""
  echo "全部检查通过。"
else
  echo ""
  echo "检查未通过。请先双击“启动 LexFlow.command”，并查看："
  echo "$STATE_DIR/logs"
fi
read -k 1 "?按任意键关闭..."
SCRIPT

cat > "$PACKAGE_ROOT/重置演示数据.command" <<'SCRIPT'
#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="$ROOT_DIR/.lexflow-data"
RUNTIME_DIR="$ROOT_DIR/runtime"

echo "此操作会删除本机演示期间新增的案件、材料和操作记录，恢复到内置案例集。"
read "answer?输入 RESET 并回车以继续："
if [[ "$answer" != "RESET" ]]; then
  echo "已取消。"
  sleep 1
  exit 0
fi

"$ROOT_DIR/停止 LexFlow.command" >/dev/null 2>&1 || true
rm -rf "$STATE_DIR"
mkdir -p "$STATE_DIR"
cp "$RUNTIME_DIR/data/lexflow-template.db" "$STATE_DIR/lexflow.db"
echo "演示数据已重置。请重新双击“启动 LexFlow.command”。"
sleep 2
SCRIPT

cat > "$PACKAGE_ROOT/使用说明.txt" <<'TEXT'
LexFlow 完整离线路演版
======================

适用系统：Apple Silicon Mac（M1/M2/M3/M4），macOS 13 或更高版本。
无需安装 Node.js、Python、数据库或浏览器插件。

首次启动：
1. 解压整个 ZIP。
2. 右键“启动 LexFlow.command”，选择“打开”。
3. 若系统再次询问，点击“打开”。
4. 后续可直接双击启动。
5. 浏览器会自动打开 http://127.0.0.1:8764

推荐演示顺序：
1. 案件工作台：首页展示 13 个案件工作区。
2. AI 法律案例地图：中国、美国、欧洲独立区域视图。
3. AI 内容与侵权核验：视频短剧、换脸仿声、音乐音频、新闻网文。
4. 法律研究：法规依据、类案立场和材料安全。
5. 法律记忆：查看已沉淀的 AI 专题办案方法。

核心入口：
- 案件工作台：http://127.0.0.1:8764/
- AI 法律案例地图：http://127.0.0.1:8764/ai-case-map
- AI 内容核验：http://127.0.0.1:8764/copyright/video-verification
- 法律研究：http://127.0.0.1:8764/research
- 法律记忆：http://127.0.0.1:8764/memory

停止：
- 双击“停止 LexFlow.command”。

自检：
- 启动后双击“检查 LexFlow.command”。

恢复初始案例：
- 双击“重置演示数据.command”，按提示输入 RESET。
- 此操作会删除演示期间新增的案件和材料。

演示材料：
- “演示材料”文件夹包含 10 页中文 PowerPoint、整套预览图、讲解提纲和素材说明。

数据：
- 首次启动会从内置模板创建 .lexflow-data/lexflow.db。
- 后续新增案件、材料和操作记录保留在 .lexflow-data。
- 删除 .lexflow-data 或运行重置脚本会恢复到初始案例集。

离线能力：
- 案件、地图、媒体样本、文本样本、法规资料和类案资料均已固化在包内。
- 未配置在线模型时，案件 AI 工作流使用明确标记的本地后备能力。
- 外部仓库链接只用于来源说明；断网不影响本地样本播放和比对。
- 包内不含任何线上 API Key 或 Token。

安全：
- 应用只监听本机 127.0.0.1，不向局域网公开端口。
- 材料保存在当前解压目录下，不会自动上传。

常见问题：
- 无法双击启动：右键启动脚本并选择“打开”。
- 端口被占用：先关闭占用 8764 或 8765 端口的程序。
- 页面未打开：双击“检查 LexFlow.command”，查看 .lexflow-data/logs。
- 不要只移动 runtime 子目录；请保持解压后的完整文件夹结构。

完整性校验：
- “文件校验清单.sha256”记录运行文件与演示材料的 SHA-256。
- ZIP 外侧同时提供整个压缩包的 SHA-256 文件。
TEXT

cat > "$PACKAGE_ROOT/演示材料/路演讲解提纲.txt" <<'TEXT'
LexFlow 路演讲解提纲（建议 8–10 分钟）
=======================================

1. 项目定位
LexFlow 面向律师、法务与内容版权团队，把案件办理、法律研究和 AI 内容取证纳入同一条可复核工作链。

2. 案件工作台
从案件材料进入事实、争点、法律依据、类案、分析意见、意见书和法律记忆。当前离线包内置 13 个工作区，其中 8 个为 AI 相关案件。

3. AI 法律案例地图
展示中国、美国、欧洲独立视图，共 61 个司法与监管坐标。重点说明行政区划定位、案例要点与本地更新记录。

4. AI 内容与侵权核验
视频短剧：切换短剧传播、版权变形、AI 编辑痕迹和平台传播链。
换脸仿声：展示 IDForge 基准案例及身份、语音、唇形信号。
音乐音频：展示 MusicSourceClassifier 与 ASVspoof 专业样本。
新闻网文：上传或粘贴双文本，查看段落映射、语义与结构指标。

5. 技术可信度
强调本地处理、SHA-256、来源与许可、版本链、双视频同步播放，以及“只呈现客观技术结果，不替代法律判断”。

6. 收束
邀请听众带一宗真实案件，在 30 分钟内完成材料导入、工作流运行和结果复核。
TEXT

cat > "$PACKAGE_ROOT/演示材料/功能与入口清单.txt" <<'TEXT'
LexFlow 离线功能与入口
======================

案件工作台
- 13 个案件工作区
- 材料、事实、争点、法律研究、类案、分析、报告、法律记忆
- AI 生成图片、换脸仿声、短剧传播、生成音乐、新闻洗稿、网文换皮、训练数据等案件

AI 法律案例地图
- 中国、美国、欧洲独立页面
- 61 个司法与监管坐标
- 行政区划、争点关系、案例详情和本地更新记录

AI 内容与侵权核验
- 视频 / 短剧：CHUG、videohash、STALL 专业案例
- 换脸 / 仿声：IDForge、HiDF 等基准样本
- 音乐 / 音频：MusicSourceClassifier、ASVspoof
- 新闻 / 网文：改写、洗稿、情节同构、AIGC 信号
- 本地文件上传、SHA-256、播放器、双文本粘贴与段落映射

法律研究与记忆
- 法规依据、类案立场、材料安全
- AI 专题办案方法沉淀

演示入口
- http://127.0.0.1:8764/
- http://127.0.0.1:8764/ai-case-map
- http://127.0.0.1:8764/copyright/video-verification
- http://127.0.0.1:8764/research
- http://127.0.0.1:8764/memory
TEXT

cat > "$PACKAGE_ROOT/演示材料/素材来源与离线边界.txt" <<'TEXT'
素材来源与离线边界
==================

主要专业样本来源：
- CHUG：CC BY-NC-SA 4.0
- HiDF：CC BY-NC 4.0
- IDForge：公开研究样本，按仓库条款使用
- STALL：CC BY-NC 4.0 官方 demo_dataset
- videohash：MIT 仓库测试素材
- Deepfake-Detector：MIT 仓库
- MusicSourceClassifier：MIT
- Paraphraser-Detector：MIT
- ASVspoof 研究样本：按数据集条款用于研究演示

包内保存：
- 浏览器可播放副本
- 来源说明
- SHA-256
- 许可或仓库标识

离线边界：
- 仓库外链在断网时不可打开，但本地样本与核验功能可正常使用。
- 在线 LLM、北大法宝等外部服务未随包分发凭据。
- 离线模式采用本地后备和内置资料，并在界面中保留执行方式标识。
TEXT

if [[ -d "$ROOT_DIR/deliverables/lexflow-project-deck" ]]; then
  rsync -a \
    --exclude="~$*" \
    --exclude=".DS_Store" \
    "$ROOT_DIR/deliverables/lexflow-project-deck/" \
    "$PACKAGE_ROOT/演示材料/中文PPT与预览/"
fi

cat > "$PACKAGE_ROOT/版本信息.txt" <<TEXT
LexFlow 完整离线路演版
版本：$VERSION
构建时间：$(date '+%Y-%m-%d %H:%M:%S %z')
平台：macOS arm64
前端：Next.js 15 standalone
后端：FastAPI + SQLite
本地地址：http://127.0.0.1:8764
TEXT

cp "$PACKAGE_ROOT/启动 LexFlow.command" "$PACKAGE_ROOT/双击开始路演.command"

chmod +x \
  "$PACKAGE_ROOT/启动 LexFlow.command" \
  "$PACKAGE_ROOT/双击开始路演.command" \
  "$PACKAGE_ROOT/停止 LexFlow.command" \
  "$PACKAGE_ROOT/检查 LexFlow.command" \
  "$PACKAGE_ROOT/重置演示数据.command"

echo "Writing package manifest..."
(
  cd "$PACKAGE_ROOT"
  find runtime 演示材料 -type f -print0 \
    | LC_ALL=C sort -z \
    | xargs -0 shasum -a 256 > 文件校验清单.sha256
)

if rg -n --hidden \
  "(BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{20,}|PKULAW_MCP_TOKEN=.+)" \
  "$PACKAGE_ROOT/runtime/backend" \
  "$PACKAGE_ROOT/启动 LexFlow.command" \
  "$PACKAGE_ROOT/停止 LexFlow.command" \
  "$PACKAGE_ROOT/检查 LexFlow.command" \
  "$PACKAGE_ROOT/重置演示数据.command" \
  "$PACKAGE_ROOT/使用说明.txt" >/dev/null; then
  echo "Offline packaging stopped: a possible embedded credential was found." >&2
  exit 1
fi

rm -f "$ARCHIVE_PATH" "$CHECKSUM_PATH"
xattr -cr "$PACKAGE_ROOT" >/dev/null 2>&1 || true
STAGE_ROOT="$STAGE_ROOT" PACKAGE_NAME="$PACKAGE_NAME" ARCHIVE_PATH="$ARCHIVE_PATH" \
"$PYTHON_BIN" - <<'PY'
import os
import zipfile
from pathlib import Path

stage_root = Path(os.environ["STAGE_ROOT"])
package_name = os.environ["PACKAGE_NAME"]
package_root = stage_root / package_name
archive_path = Path(os.environ["ARCHIVE_PATH"])

with zipfile.ZipFile(
    archive_path,
    "w",
    compression=zipfile.ZIP_DEFLATED,
    compresslevel=6,
    allowZip64=True,
) as archive:
    for path in sorted(package_root.rglob("*")):
        relative = Path(package_name) / path.relative_to(package_root)
        if path.is_dir():
            info = zipfile.ZipInfo(f"{relative.as_posix()}/")
            info.external_attr = (path.stat().st_mode & 0xFFFF) << 16
            archive.writestr(info, b"")
        else:
            archive.write(path, relative.as_posix())
PY
(
  cd "$OUTPUT_DIR"
  shasum -a 256 "$(basename "$ARCHIVE_PATH")" > "$(basename "$CHECKSUM_PATH")"
)

echo "$ARCHIVE_PATH"
echo "$CHECKSUM_PATH"
