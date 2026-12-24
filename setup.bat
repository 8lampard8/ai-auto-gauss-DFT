@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "USE_CN=0"
set "NO_PAUSE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--cn" set "USE_CN=1"
    if /I "%%~A"=="--no-pause" set "NO_PAUSE=1"
)

echo ============================================================
echo   ai-auto-gauss-DFT  Auto Environment Setup (Windows)
echo ============================================================
echo.

REM --- 1. Find a real Python >= 3.10 (skip Windows Store dummy stub) ---
set "PY_CMD="
for %%C in ("python" "py -3" "python3") do (
    if not defined PY_CMD (
        %%~C -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY_CMD=%%~C"
    )
)
if not defined PY_CMD (
    echo [ERROR] Python 3.10+ not found in PATH.
    echo         Option A: Run in PowerShell/CMD:  winget install Python.Python.3.12
    echo         Option B: Download from https://www.python.org/downloads/
    echo                   ^(Check "Add Python to PATH" during installation.^)
    goto :fail
)
for /f "delims=" %%V in ('%PY_CMD% -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"') do set "PY_VER=%%V"
echo [OK] Python %PY_VER% detected [%PY_CMD%]

REM --- 2. Check Node.js >= 18 & npm ---
node -e "process.exit(parseInt(process.versions.node.split('.')[0], 10) >= 18 ? 0 : 1)" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js 18+ not found or too old.
    echo         Option A: Run in PowerShell/CMD:  winget install OpenJS.NodeJS.LTS
    echo         Option B: Download LTS from https://nodejs.org/
    goto :fail
)
where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] npm not found in PATH. Please reinstall Node.js LTS.
    goto :fail
)
for /f "delims=" %%V in ('node -v') do set "NODE_VER=%%V"
echo [OK] Node.js %NODE_VER% detected

REM --- 3. Create Python virtual environment ---
echo.
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment .venv ...
    %PY_CMD% -m venv "%~dp0.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        goto :fail
    )
) else (
    echo [1/3] Existing .venv found, reusing it.
)

set "VENV_PY=%~dp0.venv\Scripts\python.exe"

REM --- 4. Install Python backend dependencies ---
echo.
echo [2/3] Installing Python backend dependencies from backend\requirements.txt ...
set "PIP_MIRROR="
if "%USE_CN%"=="1" (
    set "PIP_MIRROR=-i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn"
    echo       Using Tsinghua PyPI mirror...
)
"%VENV_PY%" -m pip install --disable-pip-version-check -r "%~dp0backend\requirements.txt" %PIP_MIRROR%
if errorlevel 1 (
    if "%USE_CN%"=="0" (
        echo [WARN] Default PyPI install failed, retrying with Tsinghua mirror...
        "%VENV_PY%" -m pip install --disable-pip-version-check -r "%~dp0backend\requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
        if errorlevel 1 goto :fail
    ) else (
        goto :fail
    )
)

REM --- 5. Install Node.js frontend dependencies ---
echo.
echo [3/3] Installing frontend dependencies inside frontend\ ...
set "NPM_MIRROR="
if "%USE_CN%"=="1" (
    set "NPM_MIRROR=--registry=https://registry.npmmirror.com"
    echo       Using npmmirror registry...
)
pushd "%~dp0frontend"
call npm install %NPM_MIRROR%
set "NPM_RC=!ERRORLEVEL!"
if not "!NPM_RC!"=="0" (
    if "%USE_CN%"=="0" (
        echo [WARN] Default npm install failed, retrying with npmmirror...
        call npm install --registry=https://registry.npmmirror.com
        set "NPM_RC=!ERRORLEVEL!"
    )
)
popd
if not "!NPM_RC!"=="0" goto :fail

REM --- 6. Self-check core imports ---
echo.
echo [Check] Verifying backend core packages...
"%VENV_PY%" -c "import fastapi, uvicorn, pydantic, rdkit, numpy, paramiko, httpx, PIL, lxml; print('[OK] All backend dependencies imported successfully.')"
if errorlevel 1 (
    echo [ERROR] Dependency verification failed.
    goto :fail
)

echo.
echo ============================================================
echo   Setup complete. Double-click start.bat to launch the app.
echo ============================================================
if "%NO_PAUSE%"=="0" (
    echo.
    set /p "RUN_NOW=Launch ai-auto-gauss-DFT now? [Y/n]: "
    if /I not "!RUN_NOW!"=="n" (
        call "%~dp0start.bat"
    )
)
exit /b 0

:fail
echo.
echo [FAILED] Setup did not complete. Please fix the error above and re-run setup.bat.
echo          Tip: For faster downloads in China, run:  setup.bat --cn
if "%NO_PAUSE%"=="0" pause
exit /b 1
