#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/.local-vision"
FRONT_PORT="${LEXFLOW_FRONTEND_PORT:-8784}"
BACK_PORT="${LEXFLOW_BACKEND_PORT:-8785}"
# 平时只给本机用。手机要扫码接入时设成 0.0.0.0，做法见 docs/workbench.md 的「让手机连得上」。
BACK_HOST="${LEXFLOW_BACKEND_HOST:-127.0.0.1}"
mkdir -p "$STATE/logs"

if curl -fsS "http://127.0.0.1:$BACK_PORT/vision/status" >/dev/null 2>&1 &&
   curl -fsS "http://127.0.0.1:$FRONT_PORT/vision" >/dev/null 2>&1; then
  open "http://127.0.0.1:$FRONT_PORT/aigc"
  exit 0
fi
for port in "$FRONT_PORT" "$BACK_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    printf 'Port %s is in use; existing service was not stopped.\n' "$port"
    exit 1
  fi
done
if [[ ! -f "$STATE/lexflow.db" ]]; then
  cp "$ROOT/backend/lexflow-template.db" "$STATE/lexflow.db"
fi
export DATABASE_URL="sqlite:///$STATE/lexflow.db"
export LEXFLOW_ENV=development LEXFLOW_LOCAL_VISION=true LEXFLOW_SEED_DEMO=false
export ALLOW_LOCAL_AI_FALLBACK=true LEGAL_RESEARCH_PROVIDER=fake
export CASE_RETRIEVAL_PROVIDER=fake CASE_RETRIEVAL_ALLOW_FAKE=true
export STORAGE_PROVIDER=local UPLOAD_DIR="$STATE/uploads"
export CORS_ORIGINS="http://127.0.0.1:$FRONT_PORT,http://localhost:$FRONT_PORT"
export LEXFLOW_FFMPEG="$ROOT/frontend/node_modules/ffmpeg-static/ffmpeg"
export NO_PROXY=127.0.0.1,localhost
export NEXT_PUBLIC_API_BASE="/api"
export LEXFLOW_BACKEND_PROXY="http://127.0.0.1:$BACK_PORT"
export NEXT_TELEMETRY_DISABLED=1
cd "$ROOT/backend"
.venv/bin/python -m alembic upgrade head
nohup .venv/bin/python -m uvicorn app.main:app --host "$BACK_HOST" --port "$BACK_PORT" \
  >"$STATE/logs/backend.log" 2>&1 </dev/null &
BACK_PID=$!
printf '%s\n' "$BACK_PID" > "$STATE/backend.pid"
cd "$ROOT/frontend"
MODE="${LEXFLOW_FRONTEND_MODE:-dev}"
nohup node node_modules/next/dist/bin/next "$MODE" --hostname 127.0.0.1 --port "$FRONT_PORT" \
  >"$STATE/logs/frontend.log" 2>&1 </dev/null &
FRONT_PID=$!
printf '%s\n' "$FRONT_PID" > "$STATE/frontend.pid"
for attempt in {1..90}; do
  if curl --max-time 2 -fsS "http://127.0.0.1:$BACK_PORT/health" >/dev/null 2>&1 &&
     curl --max-time 2 -fsS "http://127.0.0.1:$FRONT_PORT/vision" >/dev/null 2>&1; then
    printf 'LexFlow: http://127.0.0.1:%s/aigc\n' "$FRONT_PORT"
    open "http://127.0.0.1:$FRONT_PORT/aigc"
    exit 0
  fi
  if ! kill -0 "$BACK_PID" 2>/dev/null || ! kill -0 "$FRONT_PID" 2>/dev/null; then
    break
  fi
  sleep 1
done
kill "$BACK_PID" "$FRONT_PID" 2>/dev/null || true
printf 'Startup failed; inspect %s/logs\n' "$STATE"
exit 1
