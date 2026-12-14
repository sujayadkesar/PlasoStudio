@echo off
rem Starts Plaso Studio without a console window. Run setup.ps1 once first.
setlocal
set "ROOT=%~dp0"
if not exist "%ROOT%.venv\Scripts\pythonw.exe" (
    echo Plaso Studio is not set up yet.
    echo Run:  powershell -ExecutionPolicy Bypass -File "%ROOT%setup.ps1"
    pause
    exit /b 1
)
start "" "%ROOT%.venv\Scripts\pythonw.exe" "%ROOT%plaso_studio.py" %*
