#!/usr/bin/env bash
# One-click launch for Linux / macOS / WSL2.
# Automatically installs missing dependencies via setup.sh and selects free ports.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x ".venv/bin/python" || ! -d "frontend/node_modules" ]]; then
  echo "[dev] Dependencies missing — running setup.sh automatically..."
  bash ./setup.sh "$@"
fi

BACKEND_PORT="${BACKEND_PORT:-$(.venv/bin/python backend/app/_port.py free 8000 8010)}"
FRONTEND_PORT="${FRONTEND_PORT:-$(.venv/bin/python backend/app/_port.py free 5173 5185)}"

echo "============================================================"
echo "  ai-auto-gauss-DFT"
echo "  Backend : http://127.0.0.1:${BACKEND_PORT}  (docs at /docs)"
echo "  Frontend: http://localhost:${FRONTEND_PORT}"
echo "============================================================"

(
  cd backend
  exec ../.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port "${BACKEND_PORT}"
) &
BACK=$!

(
  cd frontend
  export VITE_API_TARGET="http://127.0.0.1:${BACKEND_PORT}"
  exec npm run dev -- --port "${FRONTEND_PORT}" --strictPort
) &
FRONT=$!

trap 'kill $BACK $FRONT 2>/dev/null || true' EXIT INT TERM
wait
