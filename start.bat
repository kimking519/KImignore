@echo off
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
set "PORT=8765"
set "PYTHONW=%ROOT%backend\.venv\Scripts\pythonw.exe"
set "PYTHON=%ROOT%backend\.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo [ERROR] Python venv not found: %PYTHON%
    pause
    exit /b 1
)

rem Single-instance: stop any existing process listening on PORT
set "KILLED=0"
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    if not "%%a"=="0" (
        taskkill /F /T /PID %%a >nul 2>&1
        set "KILLED=1"
    )
)
if "!KILLED!"=="1" (
    timeout /t 1 /nobreak >nul
)

rem Launch KimIgnore Desktop Shell (System Tray + Alt+Space Quick Capture) with no console window
if exist "%PYTHONW%" (
    start "" "%PYTHONW%" "%ROOT%desktop\launcher.py"
) else (
    start "" "%PYTHON%" "%ROOT%desktop\launcher.py"
)
exit /b 0
