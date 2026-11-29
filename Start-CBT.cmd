@echo off
setlocal
cd /d "%~dp0"
set "CBTPY="
if exist ".venv\Scripts\python.exe" (
 set "CBTPY=.venv\Scripts\python.exe"
) else (
 py -3 -c "import sys" >nul 2>nul
 if not errorlevel 1 (
  set "CBTPY=py -3"
 ) else (
  python --version >nul 2>nul
  if not errorlevel 1 set "CBTPY=python"
 )
)
if not defined CBTPY (
 echo Python 3.11+ not found. Install Python or create .venv first.
 pause
 exit /b 1
)
%CBTPY% serve.py
pause
