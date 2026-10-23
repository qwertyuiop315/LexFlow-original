#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export LEXFLOW_FRONTEND_MODE=start
bash "$ROOT/scripts/start-local-vision.sh"
