@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B recovery\manager.py
) else (
  py -3 -B recovery\manager.py
)
if errorlevel 1 pause
