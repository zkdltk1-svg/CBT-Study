@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (set "CBTPY=python") else (set "CBTPY=py -3")
%CBTPY% serve.py
pause
