@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>nul
if errorlevel 1 (
 python -m venv .venv
) else (
 py -3 -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto fail
:install
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-v2-optional.txt
if errorlevel 1 goto fail
if not exist "private\input" mkdir "private\input"
if not exist "private\work" mkdir "private\work"
echo Setup complete. Run Start-Converter.cmd or Start-CBT.cmd.
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 with Tcl/Tk and check your internet connection.
echo See TRANSFER-GUIDE.txt. Existing study data has not been reset.
pause
exit /b 1
