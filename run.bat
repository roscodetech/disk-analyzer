@echo off
setlocal
cd /d "%~dp0"

where pythonw >nul 2>&1
if %ERRORLEVEL% EQU 0 (
  start "" pythonw analyzer.py
  exit /b 0
)

where py >nul 2>&1
if %ERRORLEVEL% EQU 0 (
  start "" py -3 -w analyzer.py
  exit /b 0
)

echo Python not found. Run install.bat first.
pause
exit /b 1
