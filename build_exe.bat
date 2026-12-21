@echo off
setlocal
set "ROOT=%~dp0"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "PYTHON=%ROOT%backend\.venv\Scripts\python.exe"
set "ICO=%ROOT%desktop\kimignore.ico"

if not exist "%CSC%" (
    echo [ERROR] .NET Framework csc.exe not found: %CSC%
    pause
    exit /b 1
)

rem Regenerate the K icon (.ico) from launcher.py drawing code
"%PYTHON%" -c "import sys; sys.path.insert(0, r'%ROOT%desktop'); import launcher; launcher._ensure_app_ico()"
if not exist "%ICO%" (
    echo [ERROR] Icon not generated: %ICO%
    pause
    exit /b 1
)

"%CSC%" /nologo /target:winexe /optimize+ /out:"%ROOT%KimIgnore.exe" /win32icon:"%ICO%" /reference:System.Windows.Forms.dll "%ROOT%tools\launcher_stub\KimIgnoreLauncher.cs"
if errorlevel 1 (
    echo [ERROR] Build failed.
    pause
    exit /b 1
)

echo [OK] Built: %ROOT%KimIgnore.exe
exit /b 0
