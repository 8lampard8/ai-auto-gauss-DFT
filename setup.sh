#!/usr/bin/env bash
# One-click environment & dependency setup for Linux / macOS / WSL2.
# Usage:
#   bash setup.sh        # default registries
#   bash setup.sh --cn   # use Tsinghua PyPI + npmmirror (faster in China)
set -euo pipefail
cd "$(dirname "$0")"

USE_CN=0
for arg in "$@"; do
  if [[ "$arg" == "--cn" ]]; then
    USE_CN=1
  fi
done

echo "============================================================"
echo "  ai-auto-gauss-DFT  Auto Environment Setup (Linux/macOS)"
echo "============================================================"

# 1. Check Python >= 3.10
if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 not found. Please install Python 3.10+ (3.11-3.13 recommended)."
  exit 1
fi
PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "[ERROR] Python ${PY_VER} is too old. Python 3.10+ is required."
  exit 1
}
echo "[OK] Python ${PY_VER} detected"

# 2. Check Node.js >= 18 & npm
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "[ERROR] Node.js 18+ and npm are required. Install from https://nodejs.org/ or via nvm."
  exit 1
fi
NODE_VER="$(node -v)"
node -e 'process.exit(parseInt(process.versions.node.split(".")[0], 10) >= 18 ? 0 : 1)' || {
  echo "[ERROR] Node.js ${NODE_VER} is too old. Node.js 18+ is required."
  exit 1
}
echo "[OK] Node.js ${NODE_VER} detected"

# 3. Create .venv
if [[ ! -x ".venv/bin/python" ]]; then
  echo "[1/3] Creating Python virtual environment (.venv)..."
  if ! python3 -m venv .venv; then
    echo "[ERROR] python3 -m venv failed. On Debian/Ubuntu run: sudo apt install python3-venv"
    exit 1
  fi
else
  echo "[1/3] Existing .venv found, reusing it."
fi

# 4. Install Python backend dependencies
echo "[2/3] Installing Python backend dependencies (backend/requirements.txt)..."
PIP_ARGS=(--disable-pip-version-check)
if [[ "$USE_CN" -eq 1 ]]; then
  PIP_ARGS+=(-i https://pypi.tuna.tsinghua.edu.cn/simple)
  echo "      Using Tsinghua PyPI mirror..."
fi
if ! .venv/bin/python -m pip install -r backend/requirements.txt "${PIP_ARGS[@]}"; then
  if [[ "$USE_CN" -eq 0 ]]; then
    echo "[WARN] Default PyPI install failed, retrying with Tsinghua mirror..."
    .venv/bin/python -m pip install --disable-pip-version-check -r backend/requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  else
    exit 1
  fi
fi

# 5. Install frontend dependencies
echo "[3/3] Installing frontend dependencies inside frontend/..."
NPM_ARGS=()
if [[ "$USE_CN" -eq 1 ]]; then
  NPM_ARGS=(--registry=https://registry.npmmirror.com)
  echo "      Using npmmirror registry..."
fi
if ! (cd frontend && npm install "${NPM_ARGS[@]}"); then
  if [[ "$USE_CN" -eq 0 ]]; then
    echo "[WARN] Default npm install failed, retrying with npmmirror..."
    (cd frontend && npm install --registry=https://registry.npmmirror.com)
  else
    exit 1
  fi
fi

# 6. Verify imports
echo "[Check] Verifying core backend imports..."
.venv/bin/python -c 'import fastapi, uvicorn, pydantic, rdkit, numpy, paramiko, httpx, PIL, lxml; print("[OK] All backend dependencies imported successfully.")'

chmod +x dev.sh 2>/dev/null || true
echo ""
echo "============================================================"
echo "  Setup complete. Run ./dev.sh to start the application."
echo "============================================================"
