#!/usr/bin/env bash
# One-shot engine recovery for the sandbox (after a workspace recycle):
#   bash scripts/restore_engine.sh
# - installs Python deps only if missing
# - starts the trading engine (idempotent — no-op if already serving)
set -u
cd "$(dirname "$0")/.."

if curl -sf -m 3 http://localhost:3010/api/health >/dev/null 2>&1; then
  echo "[restore] engine already UP on :3010"
  exit 0
fi

echo "[restore] checking python deps..."
if ! python3 -c "import uvicorn, fastapi, sqlalchemy, httpx, websockets, pydantic_settings" >/dev/null 2>&1; then
  echo "[restore] installing requirements.txt (wiped by workspace recycle)..."
  pip3 install -q -r mini-services/trading-engine/requirements.txt
fi

bash mini-services/trading-engine/start.sh
sleep 6
curl -sf -m 8 http://localhost:3010/api/health | head -c 200 && echo && echo "[restore] engine healthy — refresh the app preview"
