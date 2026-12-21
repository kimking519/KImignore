@echo off
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
set "PORT=8765"
set "PYTHON=%ROOT%backend\.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo [ERROR] Python venv not found: %PYTHON%
    pause
    exit /b 1
)

set "KILLED=0"
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    if not "%%a"=="0" (
        echo [Single-Instance] Stopping previous process PID=%%a ...
        taskkill /F /T /PID %%a >nul 2>&1
        set "KILLED=1"
    )
)
if "!KILLED!"=="1" (
    timeout /t 1 /nobreak >nul
)

echo ==================================================
echo   KimIgnore Web Mode starting at http://127.0.0.1:%PORT%
echo   Press Ctrl+C to stop
echo ==================================================
start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:%PORT%"
cd /d "%ROOT%backend"
"%PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
pause
