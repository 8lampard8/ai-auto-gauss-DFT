@echo off
setlocal
cd /d "%~dp0"

REM --- 1. Auto-configure environment on first run (works on any fresh PC) ---
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [Init] Python virtual environment not found. Running setup.bat first...
    call "%~dp0setup.bat" --no-pause
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
if not exist "%~dp0frontend\node_modules" (
    echo [Init] Frontend dependencies not found. Running setup.bat first...
    call "%~dp0setup.bat" --no-pause
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
set "PORT_HELPER=%~dp0backend\app\_port.py"

REM --- 2. Auto-select available backend (8000-8010) and frontend (5173-5185) ports ---
set "BACKEND_PORT=8000"
for /f "usebackq delims=" %%P in (`.venv\Scripts\python.exe backend\app\_port.py free 8000 8010`) do set "BACKEND_PORT=%%P"

set "FRONTEND_PORT=5173"
for /f "usebackq delims=" %%P in (`.venv\Scripts\python.exe backend\app\_port.py free 5173 5185`) do set "FRONTEND_PORT=%%P"

set "DRY_RUN=0"
if /I "%~1"=="--dry-run" set "DRY_RUN=1"

echo ============================================================
echo   Starting ai-auto-gauss-DFT ...
echo   Backend : http://127.0.0.1:%BACKEND_PORT%
echo   Frontend: http://localhost:%FRONTEND_PORT%
echo ============================================================

if "%DRY_RUN%"=="1" exit /b 0

start "ai-auto-gauss-DFT Backend" /D "%~dp0backend" cmd /k "..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port %BACKEND_PORT% --reload"

start "ai-auto-gauss-DFT Frontend" /D "%~dp0frontend" cmd /k "set VITE_API_TARGET=http://127.0.0.1:%BACKEND_PORT% && npm run dev -- --port %FRONTEND_PORT% --strictPort"

REM --- 3. Wait until Vite is ready (up to 15s), then open browser ---
"%VENV_PY%" "%PORT_HELPER%" wait %FRONTEND_PORT% 15
start "" "http://localhost:%FRONTEND_PORT%/"
