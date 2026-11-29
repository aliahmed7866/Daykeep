@echo off
cd /d "%~dp0\.."
py -3 -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
echo Installed. Run scripts\start-windows.cmd, then open http://127.0.0.1:8096
