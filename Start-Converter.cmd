@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 where py >nul 2>nul
 if errorlevel 1 (python -m venv .venv) else (py -3 -m venv .venv)
)
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -c "import PIL,pypdfium2" 2>nul
if errorlevel 1 (
 ".venv\Scripts\python.exe" -m pip install -r requirements.txt
 if errorlevel 1 goto fail
)
if "%~1"=="" if exist ".venv\Scripts\pythonw.exe" (
 start "" ".venv\Scripts\pythonw.exe" launch_converter.py --windowed
 exit /b
)
".venv\Scripts\python.exe" launch_converter.py %*
if not errorlevel 1 exit /b 0
:fail
echo Converter failed. See docs\CONVERTER.md and TRANSFER-GUIDE.txt.
pause
exit /b 1
