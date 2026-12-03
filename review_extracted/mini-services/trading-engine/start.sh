#!/usr/bin/env bash
# Easy Money Pro — backend starter (idempotent).
# Called by the root dev script so the trading engine comes up with the app,
# and safe to run manually:  bash mini-services/trading-engine/start.sh
set -u
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
PORT="${EMP_PORT:-3010}"

# already serving?
if curl -sf -m 2 "http://localhost:${PORT}/api/health" >/dev/null 2>&1; then
  echo "[emp] backend already running on :${PORT}"
  exit 0
fi

mkdir -p data
nohup "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" \
  >> data/backend.log 2>&1 &
echo $! > data/backend.pid
echo "[emp] backend starting on :${PORT} (pid $(cat data/backend.pid)) — log: mini-services/trading-engine/data/backend.log"
