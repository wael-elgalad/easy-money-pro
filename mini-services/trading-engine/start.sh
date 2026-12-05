#!/usr/bin/env bash
# Easy Money Pro — backend starter (idempotent).
# Called by the root dev script so the trading engine comes up with the app,
# and safe to run manually:  bash mini-services/trading-engine/start.sh
set -u
cd "$(dirname "$0")"
PORT="${EMP_PORT:-3010}"

# already serving?
if curl -sf -m 2 "http://localhost:${PORT}/api/health" >/dev/null 2>&1; then
  echo "[emp] backend already running on :${PORT}"
  exit 0
fi

# find a usable python (python3 on Linux/macOS, `python` or `py -3` on Windows)
PY=""
for cand in "${PYTHON:-}" python3 python; do
  if [ -n "$cand" ] && command -v "$cand" >/dev/null 2>&1; then
    PY="$cand"; break
  fi
done
if [ -z "$PY" ]; then
  if command -v py >/dev/null 2>&1; then PY="py -3"; else
    echo "[emp] ERROR: python not found — install Python 3.12 then run:"
    echo "       pip install -r mini-services/trading-engine/requirements.txt"
    exit 1
  fi
fi

# engine dependencies present? if not, install them automatically from the
# in-repo requirements.txt (fresh machines / recycled sandboxes lose system
# site-packages — self-heal instead of failing the app's dev startup).
# Retry: right after a sandbox boot the network may not be up yet, so a
# single pip attempt can fail while a retried one succeeds.
if ! "$PY" -c "import uvicorn, fastapi, sqlalchemy" >/dev/null 2>&1; then
  echo "[emp] engine dependencies missing — installing requirements.txt automatically..."
  ok=""
  for attempt in 1 2 3; do
    if "$PY" -m pip install -q -r requirements.txt; then ok=1; break; fi
    echo "[emp] pip attempt $attempt failed — retrying in 5s (boot network may not be ready)..."
    sleep 5
  done
  if [ -z "$ok" ]; then
    echo "[emp] ERROR: automatic install failed after 3 attempts — run manually:"
    echo "       pip install -r mini-services/trading-engine/requirements.txt"
    exit 1
  fi
fi

mkdir -p data
nohup "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" \
  >> data/backend.log 2>&1 &
echo $! > data/backend.pid
echo "[emp] backend starting on :${PORT} (pid $(cat data/backend.pid)) — log: mini-services/trading-engine/data/backend.log"
