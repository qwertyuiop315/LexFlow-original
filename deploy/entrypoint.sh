#!/usr/bin/env bash
set -euo pipefail
python /app/scripts/verify-local-models.py
test -w /data/uploads || { echo 'Upload volume is not writable by UID 10001.' >&2; exit 1; }
cd /app/backend
python -m alembic upgrade head
# Next.js forwards same-origin API requests over loopback. Keep the model
# endpoints' loopback guard; never expose the backend port to the host.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers &
backend_pid=$!
frontend_pid=''
cleanup() {
  kill "$backend_pid" ${frontend_pid:+"$frontend_pid"} 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' TERM INT
for attempt in {1..90}; do
  kill -0 "$backend_pid" 2>/dev/null || exit 1
  if python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" >/dev/null 2>&1; then break; fi
  if [ "$attempt" = 90 ]; then echo 'Backend did not become healthy.' >&2; exit 1; fi
  sleep 1
done
cd /app/frontend
node server.js &
frontend_pid=$!
set +e
wait -n "$backend_pid" "$frontend_pid"
result=$?
set -e
# A stopped child must restart the container, even when it exited successfully.
if [ "$result" = 0 ]; then exit 1; fi
exit "$result"
