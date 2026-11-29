@echo off
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (
  echo Run scripts\install-windows.cmd first.
  exit /b 1
)
.venv\Scripts\python.exe -m daykeep --host 127.0.0.1 --port 8096
