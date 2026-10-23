#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/.local-vision"
for service in frontend backend; do
  file="$STATE/$service.pid"
  [[ -f "$file" ]] || continue
  pid="$(<"$file")"
  [[ "$pid" =~ ^[0-9]+$ ]] || continue
  working="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null || true)"
  if [[ "$working" == *"$ROOT/frontend"* || "$working" == *"$ROOT/backend"* ]]; then
    kill "$pid" 2>/dev/null || true
  fi
done
printf 'Local vision preview stopped; previous offline edition unchanged.\n'
