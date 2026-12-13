@echo off
setlocal
cd /d "%~dp0"
py -3 -B manager.py
if errorlevel 1 pause
