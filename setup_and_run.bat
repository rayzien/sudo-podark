@echo off
setlocal EnableExtensions EnableDelayedExpansion
title DARK ZEUS - Auto Installer & Launcher
cd /d "%~dp0"

echo.
echo ============================================================
echo   DARK ZEUS (rayzien/darkZeus) - CMD Setup ^& Runner
echo ============================================================
echo.

set "PY_EXE="
set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_EXE=%VENV_PY%"
)

if not defined PY_EXE (
    for %%P in (
        "py -3"
        "python"
        "%LocalAppData%\Programs\Python\Python313\python.exe"
        "%LocalAppData%\Programs\Python\Python312\python.exe"
        "%LocalAppData%\Programs\Python\Python311\python.exe"
        "%LocalAppData%\Programs\Python\Python310\python.exe"
        "C:\Python312\python.exe"
        "C:\Python311\python.exe"
    ) do (
        if not defined PY_EXE (
            %%~P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
            if not errorlevel 1 set "PY_EXE=%%~P"
        )
    )
)

if not defined PY_EXE (
    echo [SETUP] Python 3.10+ not found on this PC. Installing Python 3.12 automatically...
    where winget >nul 2>&1
    if not errorlevel 1 (
        echo [SETUP] Installing Python 3.12 via winget...
        winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
    )
    if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
    )
)

if not defined PY_EXE (
    echo [SETUP] Downloading official Python 3.12.8 Windows installer...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%TEMP%\python-3.12.8-amd64.exe'"
    if exist "%TEMP%\python-3.12.8-amd64.exe" (
        echo [SETUP] Running silent Python installer ^(this takes about 30 seconds^)...
        "%TEMP%\python-3.12.8-amd64.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0
        del /f /q "%TEMP%\python-3.12.8-amd64.exe" >nul 2>&1
    )
    if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
    )
)

if not defined PY_EXE (
    echo [!] Could not locate or install Python 3 automatically.
    echo [!] Please install Python 3.12 from https://www.python.org/downloads/ and re-run setup_and_run.bat.
    pause
    exit /b 1
)

echo [OK] Using Python: %PY_EXE%

set "RUN_WIZARD=0"
if /i "%~1"=="--setup" set "RUN_WIZARD=1"
if /i "%~1"=="--reconfigure" set "RUN_WIZARD=1"
if not exist "%~dp0.env" if not exist "%~dp0config.txt" set "RUN_WIZARD=1"

if "%RUN_WIZARD%"=="0" (
    echo.
    choice /c YN /d N /t 8 /n /m "[SETUP] Existing configuration detected. Re-enter credentials or switch Supabase mode? [Y/N] (Auto-starting in 8s): "
    if errorlevel 2 (
        set "RUN_WIZARD=0"
    ) else (
        set "RUN_WIZARD=1"
    )
)

if "%RUN_WIZARD%"=="1" (
    call %PY_EXE% "%~dp0setup_wizard.py"
    if errorlevel 1 (
        echo [!] Setup wizard aborted.
        pause
        exit /b 1
    )
)

echo.
echo [BOOT] Starting DARK ZEUS ^(auto-installing dependencies into .venv if first run^)...
call %PY_EXE% "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo [!] DARK ZEUS exited with an error. Press any key to close...
    pause
)
endlocal
